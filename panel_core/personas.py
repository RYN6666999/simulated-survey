"""100 人人檔生成。決定論：同一受眾設定 → 同一批人。"""

from .rng import rng_for

PANEL_SIZE = 100

_REGIONS = ["北部", "中部", "南部"]
_JOBS = [
    "零售店老闆", "餐飲店主", "網拍賣家", "家庭主婦/主夫", "上班族",
    "業務員", "手工業者", "直播主", "會計/行政", "司機",
]
_TRAITS = ["精打細算", "怕麻煩", "重品牌", "怕被騙", "愛比價", "衝動型", "研究癖"]


def _one(pid: int, topic: str, audience: str):
    r = rng_for("personas", topic, audience, str(pid))
    gender = "女" if r.random() < 0.55 else "男"
    return {
        "pid": pid,
        "name": f"受訪者{pid:03d}",
        "age": r.randint(25, 55),
        "gender": gender,
        "region": r.choice(_REGIONS),
        "job": r.choice(_JOBS),
        "trait": r.choice(_TRAITS),
        "verbosity": round(r.uniform(0.4, 1.0), 2),  # 台詞長度傾向，供 elicit 用
    }


def build_panel(topic: str, audience: str, size: int = PANEL_SIZE):
    """產生 size 個人檔。同一 (topic, audience) 永遠同一批人。"""
    return [_one(i, topic, audience) for i in range(size)]
