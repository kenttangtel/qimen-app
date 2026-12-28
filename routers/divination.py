from datetime import date, datetime, timedelta
import logging
import re
import pytz
import traceback
import secrets
import string
import asyncio
from collections import defaultdict

from fastapi import APIRouter, HTTPException, Depends, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
import config
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from lunar_python import Solar

from config import DEEPSEEK_API_KEY
from models.db import engine, get_db, SessionLocal, User, History, Session
from routers.auth import get_current_user
from models.schemas import (
    AuthRequest,
    CalculationRequest,
    CalculationResponse,
    LogicState,
    PalaceData,
    QimenInfo,
)
from services.qimen import Const, QuantityEvaluator, QimenEngine, RuleEngine

try:
    from openai import AsyncOpenAI
except ImportError:
    AsyncOpenAI = None

router = APIRouter()
security = HTTPBearer()
client = AsyncOpenAI(api_key=DEEPSEEK_API_KEY, base_url="https://api.deepseek.com") if AsyncOpenAI and DEEPSEEK_API_KEY else None

# logger for debugging in live environment
logger = logging.getLogger(__name__)
if not logger.handlers:
    logging.basicConfig(level=logging.INFO)

# 🛡️ 全域記憶體限流閘：防止惡意腳本頻繁發起推演
user_request_timestamps = defaultdict(list)

def is_rate_limited(user_id: int, limit: int = 5, window_minutes: int = 1) -> bool:
    """
    滑動窗口限流演算法：限制單一用戶在指定分鐘內只能請求指定次數
    """
    now = datetime.now()
    cutoff = now - timedelta(minutes=window_minutes)
    
    # 清除超過視窗時間的舊紀錄
    user_request_timestamps[user_id] = [t for t in user_request_timestamps[user_id] if t > cutoff]
    
    if len(user_request_timestamps[user_id]) >= limit:
        return True # 被限流
        
    user_request_timestamps[user_id].append(now)
    return False # 放行


def _is_supabase_configured() -> bool:
    return bool(config.SUPABASE_URL and config.SUPABASE_SERVICE_ROLE_KEY)


def _apply_supabase_patch(user_id, update_payload):
    """Best-effort mirror to Supabase (same behaviour as routers.payment)."""
    if not _is_supabase_configured():
        return
    try:
        from supabase import create_client
        client = create_client(config.SUPABASE_URL, config.SUPABASE_SERVICE_ROLE_KEY)
        client.from_("users").update(update_payload).eq("id", user_id).execute()
    except Exception as exc:  # pragma: no cover - best effort
        logger.error("Supabase patch failed for %s: %s", user_id, exc)


def _week_start(now: datetime) -> datetime:
    """Start of the current calendar week (Monday 00:00)."""
    return (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


def _weekly_shipan_free_available(user, now: datetime) -> bool:
    """每週 1 次事盤免費：固定日曆週（週一 00:00 重置）。

    只要上次免費使用不在「本週」內，就還有本週的免費額度。
    """
    last = getattr(user, "last_weekly_shipan_at", None)
    if last is None:
        return True
    if isinstance(last, str):
        try:
            last = datetime.fromisoformat(last.replace(" ", "T"))
        except Exception:
            return True
    if isinstance(last, datetime) and last.tzinfo is not None:
        last = last.replace(tzinfo=None)
    if not isinstance(last, datetime):
        return True
    return last < _week_start(now)


def verify_and_deduct_credits(user, category: str, db):
    """
    🌟 奇門大師核心商業權限驗證閘門 (已修正時區相減衝突版)
    """
    current_time = datetime.now()
    today_date = current_time.date()
    today_str = date.today().isoformat()
    month_str = date.today().strftime("%Y-%m")
    
    user_id = getattr(user, "id", None) if hasattr(user, "id") else get_user_field(user, "id")
    membership = getattr(user, "membership_type", "free") if hasattr(user, "membership_type") else get_user_field(user, "membership_type", "free")
    is_vip = membership in ("monthly", "lifetime")
    user_credits = getattr(user, "credits", 0) if hasattr(user, "credits") else get_user_field(user, "credits", 0)

    # -------------------------------------------------------------------------
    # 核心邏輯 A1：個人專屬深度推演 -> 僅限 VIP
    # -------------------------------------------------------------------------
    if category in ["綜合運勢", "個人運程"]:
        if not is_vip:
            raise HTTPException(
                status_code=403, 
                detail="❌ 免費會員無法使用『個人專屬深度推演』！請先升級為尊享月費會員或永久會員。"
            )
        
        user_last_daily = getattr(user, "last_daily_fortune_at", None) if hasattr(user, "last_daily_fortune_at") else get_user_field(user, "last_daily_fortune_at")
        if user_last_daily:
            if isinstance(user_last_daily, str):
                try:
                    user_last_daily = datetime.fromisoformat(user_last_daily.replace(" ", "T"))
                except Exception:
                    pass
            # 🛡️ 抹去時區資訊，防止時區相減衝突
            if isinstance(user_last_daily, datetime) and user_last_daily.tzinfo is not None:
                user_last_daily = user_last_daily.replace(tzinfo=None)

            if hasattr(user_last_daily, "date") and user_last_daily.date() == today_date:
                raise HTTPException(
                    status_code=403, 
                    detail="⏳ 您今日的免費個人運程報告額度已用完，請明天再試！"
                )
        
        user.last_daily_fortune_at = current_time
        db.commit()
        return True

    # -------------------------------------------------------------------------
    # 核心邏輯 A2：專屬每日運程 (可用點數扣除，VIP 每日首發免費)
    # -------------------------------------------------------------------------
    elif "專屬每日運程" in category or "運程" in category or "運勢" in category:
        is_free = False
        if is_vip:
            result = db.execute(
                text("SELECT count(*) AS cnt FROM history WHERE user_id=:user_id AND category LIKE :category AND created_at LIKE :created_at"),
                {
                    "user_id": user_id,
                    "category": "%專屬每日運程%",
                    "created_at": today_str + "%"
                }
            )
            if result.mappings().first()["cnt"] == 0:
                is_free = True

        if not is_free:
            if user_credits < 1:
                raise HTTPException(
                    status_code=402, 
                    detail="🪙 您的基礎能量點數不足！無法進行每日運程推演，請前往個人中心補充點數包。"
                )
            user.credits -= 1
            db.commit()
        return True

    # -------------------------------------------------------------------------
    # 核心邏輯 B：事盤推演
    # 月費 / 永久會員：固定日曆週（週一 00:00 重置）每週 1 次免費；其餘扣 1 點
    # -------------------------------------------------------------------------
    elif "事盤" in category:
        if is_vip:
            if _weekly_shipan_free_available(user, current_time):
                user.last_weekly_shipan_at = current_time
                if _is_supabase_configured():
                    _apply_supabase_patch(user.id, {"last_weekly_shipan_at": current_time.isoformat()})
                db.commit()
                return True
        
        if user_credits < 1:
            raise HTTPException(
                status_code=402, 
                detail="🪙 您的基礎能量點數不足！無法進行事盤推演，請前往個人中心補充點數包。"
            )
        
        user.credits -= 1
        db.commit()
        return True

    # -------------------------------------------------------------------------
    # 核心邏輯 C：命盤推演
    # -------------------------------------------------------------------------
    elif "命盤" in category:
        is_free = False
        if is_vip:
            result = db.execute(
                text("SELECT count(*) AS cnt FROM history WHERE user_id=:user_id AND category LIKE :category AND created_at LIKE :created_at"),
                {
                    "user_id": user_id,
                    "category": "%「命盤」%",
                    "created_at": month_str + "%"
                }
            )
            if result.mappings().first()["cnt"] == 0:
                is_free = True

        if not is_free:
            if user_credits < 1:
                raise HTTPException(
                    status_code=402, 
                    detail="🪙 您的基礎能量點數不足！無法進行命盤推演，請前往個人中心補充點數包。"
                )
            user.credits -= 1
            db.commit()
        return True
        
    return True


def clean_stream_content(text: str) -> str:
    """Replace model-branding terms with the desired persona wording.

    The Chinese terms are safe as plain substring replacements. The ASCII terms
    (AI, GPT, OpenAI, DeepSeek) MUST use word boundaries and be case-sensitive:
    a bare case-insensitive "AI" turned "air flow" into "本大師r flow" and
    "email" into "em本大師l".
    """
    chinese_patterns = [
        (r"語言模型", "推演系統"),
        (r"语言模型", "推演系统"),
        (r"人工智慧", "數理邏輯"),
        (r"人工智能", "数理逻辑"),
        (r"模型", "演算法"),
    ]
    ascii_patterns = [
        (r"\bAI\b", "本大師"),
        (r"\bDeepSeek\b", "玄學大腦"),
        (r"\bOpenAI\b", "天體資料庫"),
        (r"\bGPT\b", "星盤程式"),
    ]
    for p, r in chinese_patterns:
        text = re.sub(p, r, text)
    for p, r in ascii_patterns:
        text = re.sub(p, r, text)
    return text


def get_user_field(user, key, default=None):
    """Return attribute or mapping value for `user` supporting ORM instance or dict."""
    if user is None:
        return default
    if isinstance(user, dict):
        return user.get(key, default)
    return getattr(user, key, default)


def normalize_time_to_hk(request_time: str) -> tuple[str, datetime]:
    safe_time = request_time[:16].replace("T", " ")
    try:
        dt = datetime.strptime(safe_time, "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail="time must follow format YYYY-MM-DD HH:MM",
        ) from exc
    hk_tz = pytz.timezone("Asia/Hong_Kong")
    if dt.tzinfo is None:
        dt = hk_tz.localize(dt)
    else:
        dt = dt.astimezone(hk_tz)
    return safe_time, dt


def get_user_by_token(token: str | None) -> User | None:
    if not token:
        return None
    try:
        payload = jwt.decode(token, config.SECRET_KEY, algorithms=[config.JWT_ALGORITHM])
        user_id = payload.get("sub")
        if user_id:
            with engine.connect() as conn:
                res = conn.execute(text("SELECT id, credits, membership_type FROM users WHERE id=:uid"), {"uid": user_id})
                row = res.mappings().first()
                if row:
                    row = dict(row)
                    row["is_vip"] = row.get("membership_type") in ("monthly", "lifetime")
                    return row
    except JWTError:
        pass

    db = SessionLocal()
    try:
        session_record = db.query(Session).filter(Session.token == token).first()
        if not session_record:
            return None
        user = db.query(User).filter(User.id == session_record.user_id).first()
        if not user:
            return None
        return {"id": user.id, "credits": user.credits, "membership_type": user.membership_type, "is_vip": user.membership_type in ("monthly", "lifetime")}
    finally:
        db.close()


def build_matrix_response(request_time: str, user: User | None = None) -> CalculationResponse:
    safe_time, dt = normalize_time_to_hk(request_time)
    try:
        logger.debug(f"build_matrix_response: safe_time={safe_time}, dt={dt.isoformat()}")
    except Exception:
        pass
    solar = Solar.fromYmdHms(dt.year, dt.month, dt.day, dt.hour, dt.minute, 0)
    lunar = solar.getLunar()
    bazi = lunar.getEightChar()
    d_s, d_b, h_s, h_b = (
        bazi.getDayGan(),
        bazi.getDayZhi(),
        bazi.getTimeGan(),
        bazi.getTimeZhi(),
    )
    hour_xk = RuleEngine.calculate_xun_kong(h_s, h_b)
    ri_xk = RuleEngine.calculate_xun_kong(d_s, d_b)
    horse_map = {
        "申": "艮宮", "子": "艮宮", "辰": "艮宮",
        "寅": "坤宮", "午": "坤宮", "戌": "坤宮",
        "亥": "巽宮", "卯": "巽宮", "未": "巽宮",
        "巳": "乾宮", "酉": "乾宮", "丑": "乾宮",
    }
    wu_bu_yu_map = {
        "甲": "庚", "乙": "辛", "丙": "壬", "丁": "癸", "戊": "甲",
        "己": "乙", "庚": "丙", "辛": "丁", "壬": "戊", "癸": "己",
    }
    term = lunar.getPrevJieQi(True).getName()
    qj = QimenEngine.calculate_ju(term, d_s, d_b)
    ep = QimenEngine.calculate_earth_pan(qj["dun_type"], qj["ju_num"])
    xi = QimenEngine.calculate_xun(h_s, h_b)
    zi = QimenEngine.calculate_zhi_fu_zhi_shi(ep, xi["hidden_stem"])
    hp = QimenEngine.calculate_heaven_pan(ep, h_s, xi["hidden_stem"], zi["palace"])
    dp = QimenEngine.calculate_doors(
        qj["dun_type"],
        zi["door"],
        zi["palace"],
        xi["jia_name"][1],
        h_b,
    )
    current_zhi_fu_palace = next(
        (p for p, s in hp["stars"].items() if s == zi["star"]),
        "坤宮",
    )
    deities = QimenEngine.calculate_deities(qj["dun_type"], current_zhi_fu_palace)
    hs = QimenEngine.calculate_hidden_stems(
        qj["dun_type"],
        xi["hidden_stem"] if h_s == "甲" else h_s,
        next((p for p, d in dp.items() if d == zi["door"]), "中宮"),
    )
    q_matrix = []
    for p_n in [
        "坎宮", "坤宮", "震宮", "巽宮", "中宮", "乾宮", "兌宮", "艮宮", "離宮",
    ]:
        h_t = hp["stems"].get(p_n, "")
        e_t = ep.get(p_n, "")
        door = dp.get(p_n, "")
        star = hp["stars"].get(p_n, "")
        deity = deities.get(p_n, "")
        pattern = RuleEngine.get_pattern(h_t, e_t, star, door, deity, zi["door"], p_n)
        st = RuleEngine.get_stem_tags(h_t + e_t, p_n)
        logic_state = LogicState(
            is_in_tomb="(墓)" in st,
            is_punished="(刑)" in st,
            is_empty=any(b in hour_xk for b in Const.PALACE_BRANCHES.get(p_n, [])),
            is_horse=(p_n == horse_map.get(h_b, "")),
            is_door_forced=(RuleEngine.get_door_strength(door, p_n) == "迫"),
        )
        q_matrix.append(
            PalaceData(
                palace_id=p_n,
                hidden_stem=hs.get(p_n, ""),
                heaven_stem=h_t,
                heaven_stem_tags=RuleEngine.get_stem_tags(h_t, p_n),
                heaven_stem_state=RuleEngine.calculate_12_states(h_t, p_n),
                earth_stem=e_t,
                earth_stem_tags=RuleEngine.get_stem_tags(e_t, p_n),
                earth_stem_state=RuleEngine.calculate_12_states(e_t, p_n),
                door=door,
                star=star,
                deity=deity,
                pattern=pattern,
                star_strength=RuleEngine.get_star_strength(star, term),
                door_strength=RuleEngine.get_door_strength(door, p_n),
                host_guest=RuleEngine.get_interaction(Const.WX_MAP.get(star, "土"), Const.WX_MAP.get(p_n, "土")),
                logic_states=logic_state,
            )
        )
    report = CalculationResponse(
        solar_time=safe_time,
        lunar_time=f"{lunar.getYearInChinese()}年{lunar.getMonthInChinese()}月{lunar.getDayInChinese()}日",
        bazi={
            "year": bazi.getYear(),
            "month": bazi.getMonth(),
            "day": bazi.getDay(),
            "hour": bazi.getTime(),
            "day_empty": hour_xk,
            "is_wby": "True" if wu_bu_yu_map.get(d_s) == h_s else "False",
        },
        qimen_info=QimenInfo(
            solar_term=term,
            dun_type=qj["dun_type"],
            yuan=qj["yuan"],
            ju_num=qj["ju_num"],
            hour_xun=xi["full_name"],
            zhi_fu=zi["star"],
            zhi_shi=zi["door"],
            description=qj["description"],
            ri_kong=ri_xk,
        ),
        qimen_matrix=q_matrix,
        solution="",
    )

    user_membership = getattr(user, "membership_type", None) if user is not None else None
    if not user_membership and isinstance(user, dict):
        user_membership = user.get("membership_type")

    if user and user_membership in ("monthly", "lifetime"):
        report.qimen_info.description += "\n【專屬加值】系統已融合本命八字，加強準度。"
    if user and user_membership in ("monthly", "lifetime"):
        report.solution = "完整解決方案與能量策略已啟動。"
    else:
        report.solution = "鎖定內容：請升級會員解鎖專屬解決方案"
    return report


@router.post("/api/v1/divination/calculate", response_model=CalculationResponse)
async def calculate_route(request: CalculationRequest) -> CalculationResponse:
    return await calculate_matrix(request)


async def calculate_matrix(request: CalculationRequest) -> CalculationResponse:
    user = get_user_by_token(request.token)
    user_membership = getattr(user, "membership_type", None) if user is not None else None
    if not user_membership and isinstance(user, dict):
        user_membership = user.get("membership_type")
    if user and user_membership not in ("monthly", "lifetime"):
        user = None
    return build_matrix_response(request.time, user)


@router.post("/api/v1/divination/interpret")
async def interpret_matrix(
    request: CalculationRequest, 
    user: User = Depends(get_current_user),
    db=Depends(get_db)
):
    try:
        if not client:
            return StreamingResponse(
                iter(["**❌ 天體磁場連線異常，大師稍後重新起卦**"]),
                media_type="text/event-stream",
                status_code=503,
            )
        
        if not user:
            raise HTTPException(status_code=401, detail="Unauthorized")
            
        user_id = getattr(user, "id", None) if hasattr(user, "id") else get_user_field(user, "id")
        user_membership = getattr(user, "membership_type", "free") if hasattr(user, "membership_type") else get_user_field(user, "membership_type", "free")
        is_vip = user_membership in ("monthly", "lifetime")

        # 🛡️ 限制每位用戶每分鐘最多只能發起 5 次深度解盤
        if is_rate_limited(user_id, limit=5, window_minutes=1):
            raise HTTPException(
                status_code=429, 
                detail="🔮 您求測得太頻繁了，天體磁場需要時間沉澱。請隔 1 分鐘後再試。"
            )

        # 🌟 驗證與扣點
        verify_and_deduct_credits(user, request.category, db)

        # 🌟 歷史紀錄交叉分析
        seeker_info_prompt = ""
        is_destiny = "「命盤」" in request.category
        is_simplified = (request.lang or "").lower().replace("_", "-") in ("zh-hans", "zh-cn", "zh-sg", "zh-hans-cn")

        if is_vip and not is_destiny:
            seeker_match = re.search(r"\(求測人：(.*?)\)", request.question)
            if seeker_match:
                seeker_name = seeker_match.group(1)
                with engine.connect() as conn:
                    result = conn.execute(
                        text("SELECT record_time FROM history WHERE user_id=:user_id AND category=:category ORDER BY created_at DESC LIMIT 1"),
                        {
                            "user_id": user_id,
                            "category": f"「命盤」{seeker_name}",
                        },
                    )
                    seeker_record = result.mappings().first()
                    if seeker_record:
                        try:
                            _, s_dt = normalize_time_to_hk(seeker_record["record_time"])
                            s_solar = Solar.fromYmdHms(s_dt.year, s_dt.month, s_dt.day, s_dt.hour, s_dt.minute, 0)
                            s_bazi = s_solar.getLunar().getEightChar()
                            bz_str = (
                                f"{s_bazi.getYearGan()}{s_bazi.getYearZhi()}年 {s_bazi.getMonthGan()}{s_bazi.getMonthZhi()}月"
                                f" {s_bazi.getDayGan()}{s_bazi.getDayZhi()}日 {s_bazi.getTimeGan()}{s_bazi.getTimeZhi()}時"
                            )
                            seeker_info_prompt = (
                                f"\n\n【💎 VIP 專屬交叉分析】\n求測人「{seeker_name}」本命八字：{bz_str}。"
                                "請務必將此奇門局象與本命人的八字進行交叉共振分析，給出專屬指引！"
                            )
                        except Exception:
                            pass

        try:
            matrix_data = build_matrix_response(request.time)
        except HTTPException as exc:
            return StreamingResponse(
                iter([f"**❌ {exc.detail}**"]),
                media_type="text/event-stream",
                status_code=exc.status_code,
            )
        except Exception as exc:
            logger.exception("build_matrix_response failed: %s", exc)
            return StreamingResponse(
                iter(["**❌ 盤象產生失敗**"]),
                media_type="text/event-stream",
                status_code=400,
            )
            
        if not getattr(matrix_data, "bazi", None):
            logger.error("build_matrix_response returned no bazi data")
            return StreamingResponse(iter(["**❌ 盤象產生失敗**"]), media_type="text/event-stream", status_code=500)
            
        try:
            bazi_eval = QuantityEvaluator.evaluate(matrix_data.bazi)
        except Exception as exc:
            logger.exception("QuantityEvaluator failed: %s", exc)
            return StreamingResponse(iter(["**❌ 盤象量化失敗**"]), media_type="text/event-stream", status_code=500)

        eval_text = f"""
\n【⚖️ 核心數據：五行量化能量分析 (大師必讀)】
- 日主旺衰基準：{bazi_eval['day_master_strength']}
- 五行細分得分：{bazi_eval['scores']}
- 喜用五行（必須生旺）：{', '.join(bazi_eval['xi_yong'])}
- 忌諱五行（絕對避開）：{', '.join(bazi_eval['ji_shen'])}
- 決策指令：若奇門方位/顏色與忌諱五行衝突，必須使用『通關轉譯法』。
"""

        palace_details = "".join(
            [
                f"[{p.palace_id}] 天:{p.heaven_stem}/{p.earth_stem}, 星:{p.star}, 門:{p.door}, 神:{p.deity}, 格:{p.pattern}\n"
                for p in matrix_data.qimen_matrix
            ]
        )

        day_stem = matrix_data.bazi["day"][0]
        hour_stem = matrix_data.bazi["hour"][0]
        bazi_str = (
            f"{matrix_data.bazi['year']} {matrix_data.bazi['month']} {matrix_data.bazi['day']} {matrix_data.bazi['hour']}"
        )

        try:
            dt = datetime.strptime(request.time[:16].replace("T", " "), "%Y-%m-%d %H:%M")
            age = date.today().year - dt.year
        except Exception:
            age = "未知"

        identity_prompt = (
            f"\n【代體識別】求測人(日干)為「{day_stem}」，事體(時干)為「{hour_stem}」。請精確定位。"
        )

        if is_destiny:
            destiny_context = f"""
\n【⚠️ 核心鐵律：終身命卦架構與年齡適配】
1. 視角隔離：此為【終身格局】推演。請從「本命身分」出發，解讀求測人一生的人格特質、天賦能量與家庭根基。
2. 年齡適配：求測人目前 {age} 歲，身分現況為「{request.status}」。解讀必須符合此年齡段的社會邏輯。
   - 若為「未成年/學生」：將『財運』轉化為『學業資源』，絕不可談論職場競爭或婚姻成敗！
   - 若為「退休長者」：請著重養生、家庭和睦與晚年生活。
   - 若為「老闆/就業」：請著重事業發展與實質財富。

【🔥 終極密令：雙系統玄學融合校準 (Bazi-Qimen Calibration Protocol)】
1. 確立主從關係：子平八字為【體】（主、核心底色），奇門遁甲為【用】（從、時空工具）。
2. 規則：奇門遁甲所生成的「幸運五行」與「顏色」，必須在八字的「喜用神」框架內進行過濾，絕對不允許輸出與八字喜用神相衝、相剋的五行/顏色。
3. 動態校準演算法：
   - Step 1：獲取八字底色（確認求測人八字喜用神，如：喜水木、忌土金）。
   - Step 2：解讀奇門局部（找出當前盤中帶吉門吉星的奇門五行）。
   - Step 3：交叉過濾。若奇門五行是八字忌神，【必須強行校準】。必須尋找奇門盤中「既符合吉方，又能生旺八字喜用」的次強五行。
4. 顏色轉譯規則（通關法）：若奇門利「金」（白）但八字忌金喜水。不可輸出白色，應輸出黑色/藍色（水），取「金生水」之意轉化能量。
"""

            prompt = f"""
你是奇門遁甲頂級大師。推演類別：【{request.category}】。{identity_prompt}{destiny_context}{eval_text}
求測人八字：{bazi_str}
起盤數據：局勢：{matrix_data.qimen_info.description}，旬首：{matrix_data.qimen_info.hour_xun}，詳情：
{palace_details}

請嚴格依照以下「8大板塊」架構輸出（使用 Markdown）。每一個分析段落（一至六），必須嚴格分為「### 🧭 盤象解析」與「### 💡 大師解讀」上下兩個部分：

## 🎯 斷語金句
> （直斷一生格局，20字內。例如：大吉，烈火煉金，必成大器。）

## 一、性格特徵（外表與內在）
### 🧭 盤象解析
### 💡 大師解讀

## 二、家庭背景（早年與六親）
### 🧭 盤象解析
### 💡 大師解讀

## 三、人際關係（貴人與小人）
### 🧭 盤象解析
### 💡 大師解讀

## 四、愛情及婚姻（感情特質與建議）
### 🧭 盤象解析
### 💡 大師解讀

## 五、財運與生意（事業格局與求財方針）
### 🧭 盤象解析
### 💡 大師解讀

## 六、大運和流年（目前10年大運總評）
### 🧭 盤象解析
### 💡 大師解讀

## 七、未來五年運勢推演表
| 年份 | 干支 | 運勢基調 | 詳細解析與建議 |
|---|---|---|---|
| (推演第1年) | | | |
| (推演第2年) | | | |
| (推演第3年) | | | |
| (推演第4年) | | | |
| (推演第5年) | | | |

## 八、雙系統專屬開運指南
"""
        else:
            event_context = """
\n【⚡ 強制命令：時家事體與斷卦層次隔離令】
1. 嚴格隔離：此為【時家奇門】當下時空推演。嚴禁在此處用單一時辰的奇門盤去推論用戶一生的早年家境、父母管教、子女孝順、晚年壽命等六親長線大運！否則將判定為嚴重偏離主題！
2. 聚焦當下：解讀重心必須 100% 聚焦於【當下求測之具體事體】。請深入且聚焦於：
   - 求財：看「生門/戊落宮與旺衰」
   - 事業：看「開門落宮、天盤天干奇儀、阻礙與機會」
   - 壓力與現狀：看「日干落宮、臨何星門神，以及目前承受何種環境局限」
3. 糾正宮位星門生剋與現代化解讀：
   - 務必遵循客觀生剋邏輯！例如天芮星落巽宮，巽木剋芮土，此為「星受宮剋(星受剋)」，代表原本繁雜的困擾受到環境制度、文化或紀律的實質制約與壓制。
   - 傷門落坤宮，傷木剋坤土，此為「門剋宮(宮受剋，即門迫)」，代表行動或衝突會對環境體制造成實質破壞，並產生直接摩擦。
   - 嚴禁直接生搬硬套古代農耕社會的封建「六親公式()」或刑罰恐嚇！必須結合九星旺衰與八門克應，給出符合「現代商務、職場、個人心理與生活抉擇」的邏輯轉譯和正面實戰建議。
"""
            yongshen_prompt = (
                f"\n【用神定位法則】此次推演類別為【{request.category}】。"
                "請大師務必嚴格依據類別選取「專屬用神」（例如：求財看生門/戊，事業看開門，運勢看日干與時干生剋），並以此作為解盤核心！"
            )

            prompt = f"""
你是奇門遁甲國師。推演類別：【{request.category}】，背景：【{request.question}】{identity_prompt}{event_context}{yongshen_prompt}
起盤數據：局勢：{matrix_data.qimen_info.description}，旬首：{matrix_data.qimen_info.hour_xun}，詳情：
{palace_details}

請嚴格依照以下架構輸出（使用 Markdown）。每一個分析段落（一至四），必須嚴格分為「### 🧭 盤象解析」與「### 💡 大師解讀」上下兩個部分：

## 🎯 斷語金句
> （直斷當下吉凶，20字內。例如：大吉，財星高照，宜大膽進取。）

## 一、局勢解讀
### 🧭 盤象解析
### 💡 大師解讀

## 二、核心關鍵
### 🧭 盤象解析
### 💡 大師解讀

## 三、未來演化
### 🧭 盤象解析
### 💡 大師解讀

## 四、建議化解
### 🧭 盤象解析
### 💡 大師解讀
"""

        token_queue = asyncio.Queue()

        system_prompt = (
            "你是香港頂級奇門遁甲大師，語氣莊重專業、客觀權威。請務必全程使用「香港繁體中文的書面語」進行解答（符合香港人的閱讀習慣，避免內地網絡用語，但保持高級命理顯問的質感）。絕對禁止透露機器人或技術身份。"
            if not is_simplified
            else "你是頂級奇門遁甲大師，語氣莊重專業、客觀權威。請務必全程使用「簡體中文書面語」進行解答（符合內地讀者的閱讀習慣，用詞自然規範，但保持高級命理玄學的質感）。所有輸出（包括標題、表格與段落名稱）一律使用簡體中文，不得混用繁體字。絕對禁止透露機器人或技術身份。"
        )

        async def generate():
            async def fetch_deepseek_stream():
                try:
                    stream = await client.chat.completions.create(
                        model="deepseek-chat",
                        messages=[
                            {
                                "role": "system",
                                "content": system_prompt,
                            },
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0.7,
                        stream=True,
                    )
                    
                    async for chunk in stream:
                        content = None
                        try:
                            content = chunk.choices[0].delta.content
                        except Exception:
                            continue
                        if content:
                            await token_queue.put(clean_stream_content(content))
                    await token_queue.put(None)
                except Exception as exc:
                    logger.exception("DeepSeek Stream Generation Failed: %s", exc)
                    await token_queue.put(exc)

            asyncio.create_task(fetch_deepseek_stream())

            while True:
                try:
                    chunk = await asyncio.wait_for(token_queue.get(), timeout=2.5)
                    
                    if chunk is None:
                        break
                        
                    if isinstance(chunk, Exception):
                        # 🌟 徹底杜絕 AI 字眼，改以玄學語彙回覆
                        yield "**❌ 天體磁場共振暫時紊亂，大師稍後重新起卦**"
                        break
                        
                    yield chunk
                    
                except asyncio.TimeoutError:
                    yield "<!-- keepalive -->"

        return StreamingResponse(generate(), media_type="text/event-stream")
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("interpret_matrix unexpected error: %s", exc)
        return StreamingResponse(
            iter(["**❌ 天體連線感應異常，請稍後重新起卦**"]),
            media_type="text/event-stream",
            status_code=500,
        )