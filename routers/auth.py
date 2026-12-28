from datetime import datetime, timedelta
import secrets
import string
import smtplib
import traceback
import os
from email.mime.text import MIMEText
from email.header import Header

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
import bcrypt
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from models.db import get_db, User, Referral
from models.schemas import AuthRequest, TokenResponse, UserResponse, ReferralInfoResponse
import config

router = APIRouter()
security = HTTPBearer()

ALGORITHM = config.JWT_ALGORITHM

# 推薦獎勵設定
REFERRAL_CREDITS = 3          # 每成功邀請 1 人，邀請人 +3 點
REFERRAL_INVITEE_CREDITS = 0  # 被邀請人獎勵（目前 0：新戶固定送 5 點）
REFERRAL_LIMIT = 10           # 每位邀請人最多 10 位
REFERRAL_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_referral_code(length: int = 6) -> str:
    """隨機產生推薦碼（排除易混淆的 0/O/1/I）。"""
    for _ in range(20):
        code = "".join(secrets.choice(REFERRAL_CODE_ALPHABET) for _ in range(length))
        if not _referral_code_in_use(code):
            return code
    # fallback：加長一點降低碰撞
    return secrets.token_hex(4).upper()


def _referral_code_in_use(code: str) -> bool:
    from models.db import SessionLocal
    db2 = SessionLocal()
    try:
        return db2.query(User).filter(User.referral_code == code).first() is not None
    finally:
        db2.close()


def ensure_referral_code(user: User, db) -> str:
    """取得（或惰性補發）用戶的推薦碼。"""
    code = getattr(user, "referral_code", None)
    if code:
        return code
    code = generate_referral_code()
    user.referral_code = code
    return code


def count_referrals(inviter_id: str, db) -> int:
    return db.query(Referral).filter(Referral.inviter_id == inviter_id).count()


def _normalize_ref(ref: str | None) -> str:
    return (ref or "").strip().upper()


# 🌟 全域記憶體金鑰保險箱！
# 用來繞過資料庫缺少 reset_code 欄位的死穴，直接安全存放在伺服器記憶體中
RESET_CODES = {}  # 結構：{ "user_id": {"code": "123456", "expires": datetime} }

# 防止濫用：同一帳號在視窗內只能索取有限次驗證碼
RESET_REQUEST_LOG = {}  # 結構：{ "user_id": [datetime, ...] }
RESET_REQUEST_LIMIT = 3
RESET_REQUEST_WINDOW_MINUTES = 15


def _send_gmail_smtp(sender: str, app_password: str, recipient: str, message) -> tuple[bool, str | None]:
    """Try Gmail submission over 587 STARTTLS, then 465 SSL. Returns (ok, error)."""
    password = app_password.strip().replace(" ", "")
    errors: list[str] = []

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as server:
            server.starttls()
            server.login(sender, password)
            server.sendmail(sender, [recipient], message.as_string())
        return True, None
    except Exception as exc:
        errors.append(f"587 STARTTLS: {exc}")

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as server:
            server.login(sender, password)
            server.sendmail(sender, [recipient], message.as_string())
        return True, None
    except Exception as exc:
        errors.append(f"465 SSL: {exc}")

    return False, "；".join(errors)


def _reset_request_allowed(user_id: str) -> bool:
    now = datetime.utcnow()
    cutoff = now - timedelta(minutes=RESET_REQUEST_WINDOW_MINUTES)
    history = [t for t in RESET_REQUEST_LOG.get(user_id, []) if t > cutoff]
    if len(history) >= RESET_REQUEST_LIMIT:
        RESET_REQUEST_LOG[user_id] = history
        return False
    history.append(now)
    RESET_REQUEST_LOG[user_id] = history
    return True


def get_secret_key() -> str:
    if not config.SECRET_KEY:
        raise RuntimeError("SECRET_KEY is required in environment variables for JWT authentication")
    return config.SECRET_KEY


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=config.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, get_secret_key(), algorithm=ALGORITHM)


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security), db=Depends(get_db)):
    token = credentials.credentials
    try:
        payload = jwt.decode(token, get_secret_key(), algorithms=[ALGORITHM])
        user_id = payload.get("sub")
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=401, detail="Unauthorized")
        return user
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")


@router.post("/api/v1/auth/register", response_model=TokenResponse)
async def register(request: AuthRequest, db=Depends(get_db)):
    try:
        ref_code = _normalize_ref(request.ref)
        inviter = None
        if ref_code:
            inviter = db.query(User).filter(User.referral_code == ref_code).first()

        user = User(
            id=secrets.token_hex(8),
            username=request.username,
            password_hash=hash_password(request.password),
            email=request.email,
            credits=5 + (REFERRAL_INVITEE_CREDITS if inviter else 0),
            membership_type="free",
            referral_code=generate_referral_code(),
        )
        db.add(user)
        db.flush()  # 先拿到 user.id，才能寫推薦記錄

        if inviter and inviter.id != user.id and count_referrals(inviter.id, db) < REFERRAL_LIMIT:
            db.add(Referral(
                id=secrets.token_hex(8),
                inviter_id=inviter.id,
                invitee_id=user.id,
                inviter_credits=REFERRAL_CREDITS,
                invitee_credits=REFERRAL_INVITEE_CREDITS,
            ))
            inviter.credits = (inviter.credits or 0) + REFERRAL_CREDITS

        db.commit()
        token = create_access_token({"sub": user.id})
        return TokenResponse(access_token=token)
    except IntegrityError:
        traceback.print_exc()
        db.rollback()
        raise HTTPException(status_code=400, detail="Username or email already exists")
    except Exception as exc:
        traceback.print_exc()
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to register user")


@router.post("/api/v1/auth/login", response_model=TokenResponse)
async def login(request: AuthRequest, db=Depends(get_db)):
    try:
        user = db.query(User).filter(User.username == request.username).first()
        if not user or not verify_password(request.password, user.password_hash):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
        token = create_access_token({"sub": user.id})
        return TokenResponse(access_token=token)
    except HTTPException:
        raise
    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="Unable to login")


@router.get("/api/v1/auth/me", response_model=UserResponse)
def read_current_user(user: User = Depends(get_current_user)):
    # 🌟 建立高雅的身分對照表
    MEMBERSHIP_DISPLAY_MAP = {
        "free": "緣起會員",
        "monthly": "月費尊享會員",
        "lifetime": "終身至尊會員"
    }
    
    display_name = MEMBERSHIP_DISPLAY_MAP.get(user.membership_type, "緣起會員")

    referral_code = getattr(user, "referral_code", None)
    if not referral_code:
        referral_code = generate_referral_code()

    return UserResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        credits=user.credits,
        membership_type=user.membership_type,
        membership_display=display_name,  # 🌟 實實地將稱號送往前端
        subscription_status=user.subscription_status,
        gender=user.gender,
        bazi_birth_time=user.bazi_birth_time,
        is_vip=user.membership_type in {"monthly", "lifetime"},
        last_daily_fortune_at=user.last_daily_fortune_at.isoformat() if user.last_daily_fortune_at else None,
        last_weekly_shipan_at=user.last_weekly_shipan_at.isoformat() if user.last_weekly_shipan_at else None,
        referral_code=referral_code,
        referral_count=0,
        referral_limit=REFERRAL_LIMIT,
    )


@router.get("/api/v1/auth/referral", response_model=ReferralInfoResponse)
def read_referral_info(user: User = Depends(get_current_user), db=Depends(get_db)):
    """取得目前使用者的推薦碼、已邀請人數、名額上限與記錄。"""
    code = getattr(user, "referral_code", None)
    if not code:
        code = generate_referral_code()
        user.referral_code = code
        db.commit()

    rows = (
        db.query(Referral)
        .filter(Referral.inviter_id == user.id)
        .order_by(Referral.created_at.desc())
        .all()
    )
    return ReferralInfoResponse(
        referral_code=code,
        referral_count=len(rows),
        referral_limit=REFERRAL_LIMIT,
        referral_credits_per_invite=REFERRAL_CREDITS,
        referrals=[
            {
                "id": r.id,
                "invitee_id": r.invitee_id,
                "credits": r.inviter_credits,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    )


# ==========================================
# 🔐 忘記密碼與密碼重置核心完全體模組
# ==========================================

class ForgotPasswordRequest(BaseModel):
    account: str = ""
    email: str = ""
    username: str = ""
    password: str = ""


class ResetPasswordRequest(BaseModel):
    account: str
    code: str
    new_password: str


@router.post("/api/v1/auth/forgot-password")
async def forgot_password(request: ForgotPasswordRequest, db=Depends(get_db)):
    import os
    import urllib.request
    import urllib.error
    import json
    
    search_target = request.account or request.email or request.username
    if not search_target:
        raise HTTPException(status_code=400, detail="請輸入帳號或電子信箱")

    user = db.query(User).filter((User.email == search_target) | (User.username == search_target)).first()
    if not user or not user.email:
        raise HTTPException(status_code=404, detail="找不到該用戶或該帳號未綁定信箱")

    if not _reset_request_allowed(user.id):
        raise HTTPException(
            status_code=429,
            detail=f"索取驗證碼過於頻繁，請於 {RESET_REQUEST_WINDOW_MINUTES} 分鐘後再試",
        )

    # 1. 生成 6 位數驗證碼
    code = "".join(secrets.choice(string.digits) for _ in range(6))

    brevo_api_key = config.BREVO_API_KEY
    resend_api_key = config.RESEND_API_KEY
    gmail_app_password = config.GMAIL_APP_PASSWORD

    if not brevo_api_key and not resend_api_key and not gmail_app_password:
        raise HTTPException(status_code=503, detail="伺服器未設定寄信憑證，暫時無法發送驗證碼")

    print(f"⚡ [奇門發信] 準備發送驗證碼至: {user.email}")

    mail_body = f"""
    <h3>【奇門大師】密碼重置驗證碼</h3>
    <p>您好，系統收到您重置密碼的請求。</p>
    <p>您的 6 位數驗證碼為：<b style='font-size: 24px; color: #a8841c; letter-spacing: 4px;'>{code}</b></p>
    <p>請於 15 分鐘內在網頁畫面上輸入此驗證碼。若非本人操作，請忽略此郵件。</p>
    """
    subject = "【奇門大師】安全驗證碼"
    last_error = None

    def _remember_error(prefix: str, message: str) -> None:
        nonlocal last_error
        text = f"{prefix}: {message}"
        last_error = f"{last_error}；{text}" if last_error else text

    # ---- 方案 1：Brevo HTTPS API（Render 可用，優先）----
    if brevo_api_key:
        try:
            sender = (config.SENDER_EMAIL or "game92815867@gmail.com").strip()
            payload = {
                "sender": {
                    "name": config.BREVO_SENDER_NAME or "奇門大師",
                    "email": sender,
                },
                "to": [{"email": user.email}],
                "subject": subject,
                "htmlContent": mail_body,
            }
            req = urllib.request.Request(
                "https://api.brevo.com/v3/smtp/email",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "accept": "application/json",
                    "api-key": brevo_api_key.strip(),
                    "content-type": "application/json",
                },
                method="POST",
            )
            print(f"⚡ [奇門發信] 使用 Brevo HTTPS API，寄件者: {sender}")
            with urllib.request.urlopen(req, timeout=15) as response:
                res_body = response.read().decode("utf-8")
                print(f"⚡ [奇門發信] 🎉 Brevo 響應成功: {res_body}")
            RESET_CODES[user.id] = {"code": code, "expires": datetime.utcnow() + timedelta(minutes=15)}
            return {"status": "success", "message": "驗證碼已成功送達您的信箱"}
        except urllib.error.HTTPError as http_err:
            error_reply = http_err.read().decode("utf-8")
            _remember_error("Brevo 拒絕", error_reply)
            print(f"❌ [奇門發信] Brevo 拒絕: {error_reply}")
        except Exception as e:
            traceback.print_exc()
            _remember_error("Brevo 發信失敗", str(e))

    # ---- 方案 2：Gmail SMTP（本機備援；Render 會封鎖 SMTP，故跳過）----
    if gmail_app_password and not os.environ.get("RENDER"):
        try:
            sender = (config.SENDER_EMAIL or "game92815867@gmail.com").strip()
            msg = MIMEText(mail_body, "html", "utf-8")
            msg["Subject"] = Header(subject, "utf-8")
            msg["From"] = sender
            msg["To"] = user.email
            print(f"⚡ [奇門發信] 使用 Gmail SMTP，寄件者: {sender}")
            sent, smtp_error = _send_gmail_smtp(sender, gmail_app_password, user.email, msg)
            if sent:
                print("⚡ [奇門發信] 🎉 Gmail SMTP 寄送成功")
                RESET_CODES[user.id] = {"code": code, "expires": datetime.utcnow() + timedelta(minutes=15)}
                return {"status": "success", "message": "驗證碼已成功送達您的信箱"}
            _remember_error("Gmail SMTP 失敗", smtp_error or "未知錯誤")
        except Exception as e:
            traceback.print_exc()
            _remember_error("Gmail SMTP 失敗", str(e))

    # ---- 方案 3：Resend HTTP API（備援；免費帳號僅能寄給帳號擁有者）----
    if resend_api_key:
        try:
            payload = {
                "from": config.RESEND_FROM_EMAIL,
                "to": [user.email],
                "subject": subject,
                "html": mail_body
            }
            headers = {
                "Authorization": f"Bearer {resend_api_key.strip()}",
                "Content-Type": "application/json",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            }
            req = urllib.request.Request(
                "https://api.resend.com/emails",
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST"
            )
            print("⚡ [奇門發信] 使用 Resend HTTP API 備援...")
            with urllib.request.urlopen(req, timeout=15) as response:
                res_body = response.read().decode("utf-8")
                print(f"⚡ [奇門發信] 🎉 Resend 響應成功: {res_body}")
            RESET_CODES[user.id] = {"code": code, "expires": datetime.utcnow() + timedelta(minutes=15)}
            return {"status": "success", "message": "驗證碼已成功送達您的信箱"}
        except urllib.error.HTTPError as http_err:
            error_reply = http_err.read().decode("utf-8")
            print(f"❌ [奇門發信] Resend 拒絕: {error_reply}")
            _remember_error("Resend 拒絕", error_reply)
        except Exception as e:
            traceback.print_exc()
            _remember_error("Resend 發信失敗", str(e))

    raise HTTPException(status_code=500, detail=last_error or "寄信失敗，請稍後再試")

@router.post("/api/v1/auth/reset-password")
async def reset_password(request: ResetPasswordRequest, db=Depends(get_db)):
    try:
        print(f"⚡ [奇門修改密碼] 收到修改密碼請求，目標帳號/信箱: {request.account}")
        
        user = db.query(User).filter((User.email == request.account) | (User.username == request.account)).first()
        if not user:
            raise HTTPException(status_code=404, detail="找不到該用戶")
        
        # 1. 🌟 修正點：從記憶體保險箱裡撈出這個用戶剛才生成的金鑰
        cached_data = RESET_CODES.get(user.id)
        if not cached_data:
            raise HTTPException(status_code=400, detail="請先獲取驗證碼，或驗證碼已失效")
            
        if cached_data["code"].strip() != request.code.strip():
            raise HTTPException(status_code=400, detail="安全驗證碼不正確")
            
        # 2. 檢查記憶體時間是否過期
        if cached_data["expires"] < datetime.utcnow():
            raise HTTPException(status_code=400, detail="驗證碼已超過 15 分鐘時效，請重新獲取")
            
        # 3. 驗證完全過關，進行新密碼雜湊與寫入
        print("⚡ [奇門修改密碼] 驗證碼完美對位！正在進行新密碼雜湊改運...")
        user.password_hash = hash_password(request.new_password)
        db.commit()
        
        # 4. 成功後清空該用戶的記憶體金鑰，防止一碼多用
        RESET_CODES.pop(user.id, None)
        
        print("⚡ [奇門修改密碼] 🎉 密碼修改成功，新磁場已同步完成！")
        return {"status": "success", "message": "密碼修改成功！新磁場已同步，請重新登入。"}
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print("❌ [奇門修改密碼] 後端執行期間發生未知崩潰！")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"後端內部錯誤: {str(e)}")

@router.delete("/api/v1/auth/delete-account")
async def delete_account(
    current_user: User = Depends(get_current_user), 
    db=Depends(get_db)
):
    """
    🧹 Apple 審核強制要求：一鍵物理抹除帳號及所有關聯數據 (ORM 安全升級版)
    """
    try:
        # 🌟 1. 動態導入關聯模型，直接讓 SQLAlchemy 自動辨識正確的資料表名稱
        from models.db import History, Session
        
        user_id = current_user.id
        print(f"⚠️ [安全警報] 收到用戶帳號刪除請求！ID: {user_id}, Email: {current_user.email}")

        # 🌟 2. 透過 ORM 級聯清理關聯數據，完美避開 Raw SQL 單複數命名錯誤的死穴！
        db.query(History).filter(History.user_id == user_id).delete(synchronize_session=False)
        db.query(Session).filter(Session.user_id == user_id).delete(synchronize_session=False)

        # 3. 刪除用戶本體
        db.delete(current_user)
        
        # 4. 提交事務，寫入資料庫
        db.commit()
        
        print(f"🧹 [安全警報] 用戶 ID: {user_id} 及其所有關聯數據已成功從資料庫物理抹除！")
        return {"status": "success", "message": "您的帳號及所有推演數據已完全抹除，感謝您的使用。"}

    except Exception as e:
        db.rollback()
        import traceback
        print("❌ [帳號註銷] 發生內部崩潰，錯誤詳情：")
        traceback.print_exc()
        raise HTTPException(
            status_code=500, 
            detail=f"抹除帳號失敗，請聯絡客服處理。詳細原因: {str(e)}"
        )