"""報告輸出 — 遵守文案憲法（mem/2026-11-26/synthetic-panel-pitch-grilling）。

憲法重點：
- 數字換人話：「100 個人裡 X 個人…」
- 專有名詞（SSR/PMF/Top2Box）永不出現在使用者面前
- 台詞是「準」的來源，不准刪
- 後台健康指標不進報告
- AI 建議只出現為「假設，未經面板驗證」；綠燈只由面板給
"""

PANEL_SIZE = 100


def human_votes(top2box: float) -> str:
    """0.46 → 「100 個人裡 46 個人選它」。"""
    return f"100 個人裡 {round(top2box * PANEL_SIZE)} 個人選它"


def render(result: dict) -> dict:
    """score() 的輸出 → 使用者看的報告（純展示層轉換，不做計分）。"""
    ranking = result["ranking"]
    if not ranking:
        raise ValueError("尚未有評分結果，無法產出報告")
    winner = ranking[0]
    second = ranking[1] if len(ranking) > 1 else None

    lines = []
    lines.append(f"第 {winner['variant_id']} 條會贏。")
    lines.append(f"（{human_votes(winner['top2box'])}）")
    if second:
        gap = round(winner["top2box"] - second["top2box"], 4)
        m_ci = result.get("margin_ci")
        too_close = (not m_ci["significant"] or gap < 0.02) if m_ci else (gap < 0.05)
        if too_close:
            lines.append("兩條差距很小，先別選，跑改版再測一次。")
        else:
            lines.append("差距夠大，不用再猜了。")

    report = {
        "winner": winner["variant_id"],
        "headline": lines,
        "killer_quotes": [],
        "advice_blocked": True,  # 憲法：藥方付費打碼
    }

    for entry in result["per_variant"]:
        if entry["variant_id"] == winner["variant_id"]:
            continue
        negatives = [q for q in entry.get("quotes", []) if q.get("is_negative")]
        pick = negatives[:3] if negatives else entry.get("quotes", [])[:2]
        report["killer_quotes"].append({
            "variant_id": entry["variant_id"],
            "verdict": f"其他條怎麼死的——聽聽 100 個人怎麼說：",
            "quotes": [q["text"] for q in pick],
        })

    for v in report["killer_quotes"]:
        v["verdict"] = f"第 {v['variant_id']} 條怎麼死的——"
    return report


def advice_placeholder(advice_text: str) -> dict:
    """AI 產生的改法必須包這層再出門——憲法第 3 條紅線。"""
    return {
        "text": advice_text,
        "status": "假設，未經面板驗證。再測一次才准亮綠燈。",
        "green_light": False,
    }
