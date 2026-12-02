"""100 人人檔生成。決定論：同一受眾設定 → 同一批人，並依受眾語意輕量條件化。"""

import re

from .rng import rng_for

PANEL_SIZE = 100

_REGIONS = ["北部", "中部", "南部"]
_JOBS = [
    "零售店老闆", "餐飲店主", "網拍賣家", "家庭主婦/主夫", "上班族",
    "業務員", "手工業者", "直播主", "會計/行政", "司機",
]
_TRAITS = ["精打細算", "怕麻煩", "重品牌", "怕被騙", "愛比價", "衝動型", "研究癖"]


def _infer_constraints(audience: str) -> dict:
    a = audience or ""
    # 性別線索
    has_f = any(k in a for k in ("女", "媽", "姊", "姐", "閨蜜", "主婦"))
    has_m = any(k in a for k in ("男", "爸", "哥", "大叔"))
    gender = "女" if (has_f and not has_m) else ("男" if (has_m and not has_f) else None)

    # 地區線索
    if any(k in a for k in ("台北", "新北", "桃園", "基隆", "新竹", "宜蘭", "北部", "雙北")):
        region = "北部"
    elif any(k in a for k in ("台中", "彰化", "南投", "苗栗", "雲林", "中部")):
        region = "中部"
    elif any(k in a for k in ("高雄", "台南", "嘉義", "屏東", "南部")):
        region = "南部"
    else:
        region = None

    # 年齡線索
    m_range = re.search(r"(\d{2})\s*[-~～至到]\s*(\d{2})", a)
    m_single = re.search(r"(\d{2})\s*歲", a)
    if m_range:
        lo, hi = int(m_range.group(1)), int(m_range.group(2))
        age_range = (min(lo, hi), max(lo, hi))
    elif m_single:
        mid = int(m_single.group(1))
        age_range = (max(18, mid - 2), mid + 2)
    elif any(k in a for k in ("大學", "學生")):
        age_range = (18, 23)
    elif "新鮮人" in a:
        age_range = (22, 26)
    elif any(k in a for k in ("小資", "年輕")):
        age_range = (23, 33)
    elif any(k in a for k in ("退休", "銀髮", "長輩", "熟齡")):
        age_range = (58, 72)
    else:
        age_range = (25, 55)

    # 職業線索
    if any(k in a for k in ("大學", "學生")):
        jobs = ["大學生"]
    elif "上班族" in a:
        jobs = ["上班族", "會計/行政", "業務員"]
    elif any(k in a for k in ("老闆", "創業", "店主", "頭家", "企業")):
        jobs = ["零售店老闆", "餐飲店主", "網拍賣家"]
    elif any(k in a for k in ("媽", "爸", "家長", "親子", "家庭", "主婦")):
        jobs = ["家庭主婦/主夫", "上班族", "會計/行政"]
    else:
        jobs = _JOBS

    return {"gender": gender, "region": region, "age_range": age_range, "jobs": jobs}


def _one(pid: int, topic: str, audience: str, spec: dict):
    r = rng_for("personas", topic, audience, str(pid))
    gender = spec["gender"] or ("女" if r.random() < 0.55 else "男")
    lo, hi = spec["age_range"]
    return {
        "pid": pid,
        "name": f"受訪者{pid:03d}",
        "age": r.randint(lo, hi),
        "gender": gender,
        "region": spec["region"] or r.choice(_REGIONS),
        "job": r.choice(spec["jobs"]),
        "trait": r.choice(_TRAITS),
        "verbosity": round(r.uniform(0.4, 1.0), 2),
        "topic": topic,
        "audience": audience,
    }


def build_panel(topic: str, audience: str, size: int = PANEL_SIZE):
    """產生 size 個人檔。同一 (topic, audience) 永遠同一批人，並符合受眾條件。"""
    spec = _infer_constraints(audience)
    return [_one(i, topic, audience, spec) for i in range(size)]
