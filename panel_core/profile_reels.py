"""Reels 短影音前 3 秒鉤子面向（reels_hook）設定檔與 30 句口語錨定句庫。

評估情境：使用者在滑 IG Reels / TikTok 時，前 3 秒聽到開場白的真實第一反應。
三大維度（每維度 1–5 分 × 2 句 = 30 句，1 分代表最想立刻滑走、5 分代表一定停下來看完）：
- stop_curiosity（停頓好奇心）
- pain_resonance（痛點共鳴度）
- swipe_defense（防禦／滑走衝動）

純邏輯層：不碰網路、不載入模型。
"""

from .elicit import _length_hint
from .profiles import AnchorTuple, Profile, register_profile

REELS_VALIDATED = False  # INV-3：未經真實樣本端到端實測驗證前，強制為 False

_REELS_TRAIT_BLOCK = {
    "精打細算": "很珍惜時間，不愛看沒重點的廢話短片",
    "怕麻煩": "沒耐心看冗長鋪陳，三秒沒講重點就滑掉",
    "重品牌": "滑短影音只看追蹤或講話有份量的創作者",
    "怕被騙": "對刻意製造焦慮、吹噓或業配感重的影片特別反感",
    "愛比價": "看短影音都會在心裡比較這支講得跟別人有什麼不一樣",
    "衝動型": "只要開頭一句戳到好奇心就會忍不住停下來看完",
    "研究癖": "遇到講乾貨、反常識或真實細節的影片會停下來看完整支",
}

GROUPS = [
    {
        "name": "stop_curiosity",
        "dimension": "停頓好奇心",
        "sentences": {
            1: [
                "開頭無聊透頂又都是廢話，一點吸引力都沒有，果斷滑走。",
                "太無趣又沒重點，浪費時間根本不想看，直接劃掉。",
            ],
            2: [
                "開頭有點平淡無趣，缺少新鮮感，大概聽兩句就會滑過去。",
                "節奏偏慢又有點老套，吸引力不太夠，多半不會留著看。",
            ],
            3: [
                "就普普通通的開頭吧，平平淡淡沒什麼亮點，看心情隨便滑過。",
                "算很常見的一般開場，中規中矩不特別，路過時隨便掃一眼。",
            ],
            4: [
                "這句開頭蠻有意思的，有點勾起我的好奇心，會停下來看一下。",
                "開頭講得挺吸引人的，想知道後面會講什麼，先多留幾秒。",
            ],
            5: [
                "這開頭太精彩太吸引人了！超好奇後面怎麼講，一定要停下來看完！",
                "一句話就抓住我的注意力，超級好奇答案，絕對看到最後！",
            ],
        },
    },
    {
        "name": "pain_resonance",
        "dimension": "痛點共鳴度",
        "sentences": {
            1: [
                "這跟我毫無關係，內容空洞又極度無感，直接滑走。",
                "對我來說毫無意義，完全不在意這種事，浪費時間直接劃掉。",
            ],
            2: [
                "跟我目前的煩惱有點距離，講得偏表面，不太有共鳴。",
                "只有稍微沾到邊而已，感受很薄弱，不太想繼續看。",
            ],
            3: [
                "內容跟我偶爾有點關聯，感受平平淡淡，算是一般常見話題。",
                "說不上特別有共鳴，就普通日常生活會聽到的話題而已。",
            ],
            4: [
                "他講的煩惱我最近剛好遇到，蠻有共鳴的，會想停下來聽聽看。",
                "這句話挺貼近我平常碰到的問題，有被講中的感覺，想繼續了解。",
            ],
            5: [
                "完全說中我心裡在想的事，感同身受又很有共鳴，會想全部聽完。",
                "講到我心裡去了！這正是我需要的內容，超有共鳴一定要看完。",
            ],
        },
    },
    {
        "name": "swipe_defense",
        "dimension": "防禦／滑走衝動",
        "sentences": {
            1: [
                "一看就是假掰的業配廣告，推銷感太重超反感，直接滑走。",
                "太刻意又像詐騙推銷，滿滿套路讓人超討厭，果斷封鎖滑掉。",
            ],
            2: [
                "語氣有點刻意像在打廣告，心裡稍微戒備，不太想繼續看。",
                "聽起來有點推銷感不太自然，感覺要賣東西，應該會滑掉。",
            ],
            3: [
                "就是很正常的網紅講話方式，態度平平淡淡，先隨便看兩眼。",
                "語氣算中等一般，沒什麼情緒起伏，抱持觀望態度滑過去。",
            ],
            4: [
                "講話蠻真誠實在的，給人感覺自然親切，願意放心多聽幾秒。",
                "聽起來像是真心分享經驗，態度還算誠懇，可以繼續看下去。",
            ],
            5: [
                "態度誠懇又實在，給人滿滿信任感，我很樂意整支看完。",
                "講得太誠懇太真實了，讓人深信不疑又舒服，一定要聽到最後！",
            ],
        },
    },
]


def all_anchor_texts() -> list[AnchorTuple]:
    """回傳 [(group, score, sentence)]，共 30 句短影音前 3 秒錨定句。"""
    out: list[AnchorTuple] = []
    for g in GROUPS:
        for score_val, sents in g["sentences"].items():
            for s in sents:
                out.append((g["name"], score_val, s))
    return out


def _persona_fields(persona: dict) -> dict:
    return {
        "age": persona.get("age", 30),
        "region": persona.get("region", "台灣"),
        "gender": persona.get("gender", "女"),
        "name": persona.get("name", "受訪者"),
        "job": persona.get("job", "上班族"),
        "audience": persona.get("audience") or "一般滑手機族群",
        "trait": persona.get("trait", "怕麻煩"),
        "topic": persona.get("topic") or "短影音主題",
        "verbosity": persona.get("verbosity", 0.7),
    }


def build_prompt(
    persona: dict,
    copy_text: str,
    context: str = "",
    **kwargs,
) -> str:
    """產出「滑 IG Reels / TikTok 前 3 秒聽到開場白」的第一直覺提問模板。"""
    p = _persona_fields(persona)
    ctx_block = f"你的當下情境／背景：{context.strip()}\n" if context and context.strip() else ""
    trait_desc = _REELS_TRAIT_BLOCK.get(p["trait"], "三秒內沒被吸引就會直接滑走")
    return (
        f"你是{p['age']}歲、住{p['region']}的{p['gender']}性{p['name']}，"
        f"職業是{p['job']}（屬於「{p['audience']}」族群），個性{p['trait']}。"
        f"你平常滑短影音時，{trait_desc}。\n\n"
        f"{ctx_block}"
        f"你現在正在滑 IG Reels / TikTok，刷到一則關於「{p['topic']}」的短影音，"
        f"前 3 秒一進場就聽到這句開場白：\n「{copy_text}」\n\n"
        f"憑第一直覺，你會停下來看還是直接滑走？{_length_hint(p['verbosity'])}"
        "就像真的在滑手機時心裡冒出的 OS 或跟朋友吐槽那樣，不要客氣也不要幫創作者美化。只要講這一句話。"
    )


def build_followup_prompt(
    persona: dict,
    copy_text: str,
    utterance: str,
    context: str = "",
    **kwargs,
) -> str:
    """對想滑走的負評受訪者進行單輪追問：找出前 3 秒勸退點與改寫方向。"""
    p = _persona_fields(persona)
    ctx_block = f"（當下情境：{context.strip()}）\n" if context and context.strip() else ""
    return (
        f"你是剛剛在滑 IG Reels / TikTok 的{p['age']}歲{p['job']}{p['name']}（個性{p['trait']}）。\n"
        f"{ctx_block}"
        f"你滑到這支「{p['topic']}」短影音時，前 3 秒聽到開場白：\n「{copy_text}」\n"
        f"你當下的第一反應是：「{utterance}」\n\n"
        "現在創作者想聽你的真實意見：這句開頭為什麼讓你前 3 秒就想滑走（覺得像業配、太廢話，還是沒講到你的痛點）？"
        "如果只准改寫這一句開場白，怎麼講你才會願意停下來繼續看？請用一句台灣口語直接講重點。"
    )


register_profile(
    Profile(
        name="reels_hook",
        label="短影音前3秒鉤子",
        mode="single",
        validated=REELS_VALIDATED,
        anchors=all_anchor_texts,
        build_prompt=build_prompt,
        build_followup_prompt=build_followup_prompt,
    )
)
