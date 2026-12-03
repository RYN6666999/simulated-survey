"""Elicitation。

修復致命錯誤 2：方向必須是「先讓人寫話 → 再拿話比錨定句」，
絕不可「先算 intent 再從台詞庫抽」——那會造成 59% 擠在同一格。

核心不碰 LLM 不碰模型：
- mode="prompts"：只產 prompt 字串，LLM 呼叫是 adapter 的事
- pmf_from_vectors：輸入台詞向量與錨定句向量（embedding 由 adapter 注入），輸出 5 維 PMF
"""

import math

PROMPT_TEMPLATE = (
    "你是{age}歲、住{region}的{gender}性{name}，職業是{job}（屬於「{audience}」族群），個性{trait}。"
    "你平常{trait_block}。\n\n"
    "你在滑手機滑過動態，看到一則關於「{topic}」的廣告文案：\n「{copy}」\n\n"
    "憑第一直覺，{length_hint}"
    "就像真的在心裡碎念或跟朋友講那樣，不要客氣也不要幫廠商美化。只要講這一句話。"
)

TRAIT_BLOCK = {
    "精打細算": "花錢前一定比價三次",
    "怕麻煩": "最討厭搞複雜的流程",
    "重品牌": "只買認識的牌子",
    "怕被騙": "對陌生賣家一律先懷疑",
    "愛比價": "同一個東西會開三個分頁比價",
    "衝動型": "看到喜歡就手滑",
    "研究癖": "買東西前會爬文兩小時",
}


def _length_hint(verbosity: float) -> str:
    if verbosity < 0.55:
        return "用簡短直接的一句話（約 10–18 字）說出反應，"
    if verbosity > 0.80:
        return "用自然完整的一句話（約 25–40 字）把為什麼有感或無感講出來，"
    return "用你自己的話講一句口語反應（約 15–30 字），"


def build_prompt(
    persona: dict,
    copy_text: str,
    context: str = "",
    profile: str = "offer",
    **kwargs,
) -> str:
    if profile != "offer":
        from .profiles import get_profile

        return get_profile(profile).build_prompt(
            persona, copy_text, context=context, **kwargs
        )
    ctx_block = f"你已知的背景資訊：{context.strip()}\n" if context and context.strip() else ""
    return (
        f"你是{persona['age']}歲、住{persona['region']}的{persona['gender']}性{persona['name']}，"
        f"職業是{persona['job']}（屬於「{persona.get('audience') or '一般消費者'}」族群），個性{persona['trait']}。"
        f"你平常{TRAIT_BLOCK.get(persona['trait'], '買東西很謹慎')}。\n\n"
        f"{ctx_block}"
        f"你在滑手機滑過動態，看到一則關於「{persona.get('topic') or '一般商品/服務'}」的廣告文案：\n「{copy_text}」\n\n"
        f"憑第一直覺，{_length_hint(persona.get('verbosity', 0.7))}"
        "就像真的在心裡碎念或跟朋友講那樣，不要客氣也不要幫廠商美化。只要講這一句話。"
    )


def build_followup_prompt(
    persona: dict,
    copy_text: str,
    utterance: str,
    context: str = "",
    profile: str = "offer",
    **kwargs,
) -> str:
    """對負評受訪者進行單輪質性追問：問清楚缺什麼證明或改哪句才願意點。"""
    if profile != "offer":
        from .profiles import get_profile

        return get_profile(profile).build_followup_prompt(
            persona, copy_text, utterance, context=context, **kwargs
        )
    ctx_block = f"（已知背景：{context.strip()}）\n" if context and context.strip() else ""
    return (
        f"你是剛剛滑手機的{persona['age']}歲{persona['job']}{persona['name']}（個性{persona['trait']}）。\n"
        f"{ctx_block}"
        f"你看到這則「{persona.get('topic') or '商品/服務'}」廣告文案：\n「{copy_text}」\n"
        f"你剛剛的第一反應是：「{utterance}」\n\n"
        "現在廠商想聽你的真實建議：如果這則廣告只能補上一個具體證明，或改掉你最介意的一句話，"
        "怎麼改你才會願意點進去看看？請用一句台灣口語直接講重點。"
    )


def pmf_from_vectors(utter_vec, anchor_vecs, eps: float = 0.005):
    """台詞向量 vs 各錨定句向量 → 5 維 PMF（對齊 Maier et al. 2025 SSR 扣基底法）。

    anchor_vecs: [(group_name, score, sentence, vector)]，score ∈ {1..5}
    1. 先在每個維度組 g 內算 1..5 分的平均 cosine 相似度 γ_{g,r}
    2. 扣除該組自身的最低相似度 γ_{g,min}，消除句子向量的背景底噪，
       同時讓台詞完全沒提到的無關維度（Δ_g ≈ 0）自動靜音、不稀釋訊號
    3. 跨組加總超出量並加上微小穩定項 eps，歸一化成 5 維機率分布
    """
    by_group = {}
    for group, score_val, _sent, vec in anchor_vecs:
        by_group.setdefault(group, {}).setdefault(score_val, []).append(_cos(utter_vec, vec))

    excess = {r: 0.0 for r in range(1, 6)}
    for _group, score_map in by_group.items():
        g_level = {r: sum(vs) / len(vs) for r, vs in score_map.items()}
        g_min = min(g_level.values())
        for r in range(1, 6):
            if r in g_level:
                excess[r] += g_level[r] - g_min

    raw = {r: excess[r] + eps for r in range(1, 6)}
    z = sum(raw.values())
    return [raw[r] / z for r in range(1, 6)]


def _cos(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)
