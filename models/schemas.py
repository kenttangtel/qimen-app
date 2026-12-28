from typing import Dict, List, Optional

from pydantic import BaseModel


class LogicState(BaseModel):
    is_in_tomb: bool = False
    is_punished: bool = False
    is_empty: bool = False
    is_horse: bool = False
    is_door_forced: bool = False
    description: str = ""


class PalaceData(BaseModel):
    palace_id: str
    hidden_stem: str
    heaven_stem: str
    heaven_stem_tags: str
    heaven_stem_state: str
    earth_stem: str
    earth_stem_tags: str
    earth_stem_state: str
    door: str
    star: str
    deity: str
    pattern: str
    star_strength: str = ""
    door_strength: str = ""
    host_guest: str = ""
    logic_states: LogicState


class QimenInfo(BaseModel):
    solar_term: str
    dun_type: str
    yuan: str
    ju_num: int
    hour_xun: str
    zhi_fu: str
    zhi_shi: str
    description: str
    ri_kong: str = ""


class CalculationResponse(BaseModel):
    solar_time: str
    lunar_time: str
    bazi: Dict[str, str]
    qimen_info: QimenInfo
    qimen_matrix: List[PalaceData]
    solution: str = ""


class CalculationRequest(BaseModel):
    time: str
    lat: float = 22.3
    lon: float = 114.1
    gender: str = "男"
    category: str = "綜合運勢"
    question: str = ""
    status: str = ""
    token: str = ""
    main_title: str = ""
    lang: str = "zh-Hant"  # 介面語言：zh-Hant（繁體）/ zh-Hans（简体）


class AuthRequest(BaseModel):
    username: str
    password: str
    email: Optional[str] = None
    ref: Optional[str] = None  # 推薦碼（邀請人 code），選填


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: str
    username: str
    email: Optional[str] = None
    credits: int = 0
    membership_type: str = "free"
    membership_display: str = "緣起會員"  # 🌟 加在這裡！預設顯示為緣起會員
    subscription_status: str = "inactive"
    gender: Optional[str] = None
    bazi_birth_time: Optional[str] = None
    is_vip: bool = False
    # 🌟 新增：將時間戳欄位暴露給前端，方便網頁做冷卻時間或額度顯示
    last_daily_fortune_at: Optional[str] = None
    last_weekly_shipan_at: Optional[str] = None
    # 🌟 推薦碼：邀請人的專屬碼、已成功邀請人數、上限
    referral_code: Optional[str] = None
    referral_count: int = 0
    referral_limit: int = 10


class ReferralInfoResponse(BaseModel):
    referral_code: str
    referral_count: int = 0
    referral_limit: int = 10
    referral_credits_per_invite: int = 3
    referrals: List[dict] = []


class HistoryCreate(BaseModel):
    category: str
    record_time: str
    report_text: str
    is_pinned: bool = False


class HistoryResponse(BaseModel):
    id: str
    category: str
    record_time: str
    report_text: str
    created_at: str
    is_pinned: bool