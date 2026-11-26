"""Elicitation。

修復致命錯誤 2：方向必須是「先讓人寫話 → 再拿話比錨定句」，
絕不可「先算 intent 再從台詞庫抽」——那會造成 59% 擠在同一格。

核心不碰 LLM 不碰模型：
- mode="prompts"：只產 prompt 字串，LLM 呼叫是 adapter 的事
- pmf_from_vectors：輸入台詞向量與錨定句向量（embedding 由 adapter 注入），輸出 5 維 PMF
"""

import math

from .anchors import all_anchor_texts

PROMPT_TEMPLATE = (
    "你是{age}歲、住{region}的{gender}性{name}，職業是{job}，個性{trait}。"
    "你平常{trait_block}。\n\n"
    "你在滑手機，看到這則廣告文案：\n「{copy}」\n\n"
    "憑第一直覺，用你自己的話說一句話——就像真的在留言或跟朋友講那樣，"
    "不要客氣也不要美化。只要一句話。"
)

TRAIT_BLOCK = {
    "精打細算": "花錢前一定比價三次",
    "怕麻煩": "最討厭搞复杂的流程",
    "重品牌": "只買認識的牌子",
    "怕被騙": "對陌生賣家一律先懷疑",
    "愛比價": "同一個東西會開三個分頁比價",
    "衝動型": "看到喜歡就手滑",
    "研究癖": "買東西前會爬文兩小時",
}


def build_prompt(persona: dict, copy_text: str) -> str:
    return PROMPT_TEMPLATE.format(
        trait_block=TRAIT_BLOCK.get(persona["trait"], "買東西很謹慎"),
        copy=copy_text,
        **{k: persona[k] for k in ("age", "region", "gender", "name", "job", "trait")},
    )


def pmf_from_vectors(utter_vec, anchor_vecs, temperature: float = 0.15):
    """台詞向量 vs 各錨定句向量 → 5 維 PMF。

    anchor_vecs: [(group_name, score, sentence, vector)]，score ∈ {1..5}
    相似度 → softmax(溫度越低越極端) → 對每個分數位求和，歸一成 5 維機率。
    """
    sims = {}
    for group, score_val, _sent, vec in anchor_vecs:
        sims.setdefault(score_val, []).append(_cos(utter_vec, vec))
    # 每個分數位取組內平均相似度
    level_sim = {k: sum(v) / len(v) for k, v in sims.items()}
    exps = {k: math.exp(s / temperature) for k, s in level_sim.items()}
    z = sum(exps.values())
    return [exps[k] / z for k in range(1, 6)]


def _cos(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)
