"""工作程序輕量漏斗（workflow_funnel）面向設定檔。

提供：
1. 30 句台灣口語錨定句（3 維度 × 1–5 分 × 2 句）與 all_anchor_texts()
2. 分步攜帶累積情緒的提問模板 build_step_prompt() 與追問模板 build_followup_prompt()
3. 載入時自動向 panel_core.profiles 註冊 "workflow_funnel" Profile（mode="funnel", validated=False）

純邏輯層：不碰網路、不載入模型。
"""

from . import elicit
from .profiles import AnchorTuple, Profile, register_profile

# INV-3：未經真實工作程序樣本端到端實測驗證前，強制為 False
WORKFLOW_VALIDATED = False
VALIDATED = WORKFLOW_VALIDATED

GROUPS = [
    {
        "name": "friction",
        "dimension": "操作阻力/麻煩感",
        "sentences": {
            1: [
                "步驟超級麻煩又一直跳錯，搞得一肚子火，我直接關掉視窗放棄了。",
                "繁瑣到極點有夠浪費時間，卡在這裡動彈不得，乾脆關掉頁面走人。",
            ],
            2: [
                "要切出去找別的證件跟資料才能填，步驟偏繁瑣，弄起來覺得蠻累的。",
                "操作節奏有點卡又拖時間，填起來覺得有點煩躁，想先放著晚點再弄。",
            ],
            3: [
                "就普普通通啦，說不上特別好用，但也還過得去。",
                "跟平常遇到的一樣中規中矩，不好不壞，沒什麼特別感想。",
            ],
            4: [
                "動線設計挺順手的，介面精簡好操作，照著引導點幾下就順利處理好了。",
                "操作起來蠻輕鬆流暢的，省下不少力氣，很快就完成這一步。",
            ],
            5: [
                "超級順暢又好按，點兩下就秒速填完過關，介面順手到讓人心情大好。",
                "流程乾淨俐落又省時，每一步都輕鬆流暢秒速搞定，做起來超級爽快。",
            ],
        },
    },
    {
        "name": "clarity",
        "dimension": "理解清晰度",
        "sentences": {
            1: [
                "整頁寫得亂七八糟完全看不懂，搞不清楚要按哪裡，我直接放棄關掉。",
                "完全看無在寫什麼，看半天還是霧煞煞，氣到直接關掉不弄了。",
            ],
            2: [
                "字面意思有點模糊，看完了還是不太確定該選哪一個，還要自己摸索。",
                "排版跟提示有點混亂，得花力氣猜系統的意思，讓人擔心會按錯。",
            ],
            3: [
                "字面寫法就一般般，不好不壞，跟常見的網頁差不多。",
                "整體呈現平平淡淡的，沒什麼亮點但也沒什麼大問題。",
            ],
            4: [
                "說明寫得很白話好懂，一看就知道這步在做什麼，重點標得很明確。",
                "每個選項的意思都講得很清楚，馬上就能抓到重點並知道怎麼選擇。",
            ],
            5: [
                "一眼就完全秒懂，圖文指引超級直覺好懂，第一次用也能立刻精準上手。",
                "每句提示都清晰透徹又直白好懂，一看就徹底明白接下來該點哪顆按鈕。",
            ],
        },
    },
    {
        "name": "continuation",
        "dimension": "繼續往下做意願",
        "sentences": {
            1: [
                "做到這裡徹底失去耐心，我直接關掉網頁退出，絕對不會再往下走了。",
                "搞得太煩了當場放棄不辦了，後面步驟再怎麼樣我都不想繼續看。",
            ],
            2: [
                "雖然還沒關掉但已經有點想退出了，感覺有點累，先暫停放到明天再說。",
                "耐心快消耗完了，如果下一個畫面還是這麼拖，我就準備直接跳出離開。",
            ],
            3: [
                "心態就平平的，沒有特別想停但也說不上多期待，看情況再說。",
                "抱持平常心接著處理吧，就一般正常進度，沒什麼波瀾。",
            ],
            4: [
                "這一步過得很順利，我想接著點下一頁，繼續把剩下的流程處理完。",
                "目前進度讓人滿意，照這個節奏應該很快能搞定，我願意繼續往下走。",
            ],
            5: [
                "實在太流暢太好用了，我現在就想立刻按送出，一路直接把整個流程全部完成。",
                "好感度滿分又超順手，我馬上點選下一步並願意立刻一路做到最後完成。",
            ],
        },
    },
]


def all_anchor_texts() -> list[AnchorTuple]:
    """回傳 30 句錨定句：[(dimension, score, sentence), ...]。"""
    out: list[AnchorTuple] = []
    for g in GROUPS:
        for score_val, sents in g["sentences"].items():
            for s in sents:
                out.append((g["name"], score_val, s))
    return out


def _persona_intro(persona: dict) -> str:
    age = persona.get("age", 30)
    region = persona.get("region", "北部")
    gender = persona.get("gender", "女")
    name = persona.get("name", "受訪者")
    job = persona.get("job", "上班族")
    audience = persona.get("audience") or "一般使用者"
    trait = persona.get("trait", "怕麻煩")
    trait_habit = elicit.TRAIT_BLOCK.get(trait, "做事講求效率")
    return (
        f"你是{age}歲、住{region}的{gender}性{name}，"
        f"職業是{job}（屬於「{audience}」族群），個性{trait}。"
        f"你平常{trait_habit}。"
    )


def _format_prior_history(prior_history: list[dict] | None) -> str:
    if not prior_history:
        return "這是整個程序的第一步，你還沒操作過前面的步驟。\n\n"
    lines = ["你剛剛走完前面幾步的感受與反應如下："]
    for idx, item in enumerate(prior_history, 1):
        step_num = item.get("step", idx)
        prev_text = item.get("step_text", "")
        utterance = item.get("utterance", "")
        lines.append(f"- 第 {step_num} 步「{prev_text}」→ 你當時的反應：「{utterance}」")
    lines.append("請帶著你剛剛走完前面幾步累積下來的耐心、疲勞感或好感度，繼續面對這一步。\n")
    return "\n".join(lines) + "\n"


def build_step_prompt(
    persona: dict,
    step_text: str,
    step_index: int,
    total_steps: int,
    prior_history: list[dict] | None = None,
    context: str = "",
    **kwargs,
) -> str:
    """建置工作程序漏斗的分步提問 Prompt。

    step_index 為 1-based（1..total_steps）；prior_history 只應包含同一位受訪者
    在同一方案前幾步的紀錄 [{'step': 1, 'step_text': ..., 'utterance': ...}, ...]。
    """
    if total_steps < 1 or not (1 <= step_index <= total_steps):
        raise ValueError(
            f"step_index={step_index} 超出有效範圍（必須為 1..{total_steps}）"
        )
    topic = persona.get("topic") or "工作程序"
    ctx_block = (
        f"你已知的背景資訊：{context.strip()}\n"
        if context and context.strip()
        else ""
    )
    history_block = _format_prior_history(prior_history)
    length_hint = elicit._length_hint(persona.get("verbosity", 0.7))
    return (
        f"{_persona_intro(persona)}\n\n"
        f"{ctx_block}"
        f"你正在實際操作「{topic}」的流程（共 {total_steps} 步，現在進行到第 {step_index} / {total_steps} 步）。\n\n"
        f"{history_block}"
        f"現在畫面來到第 {step_index} 步：\n「{step_text}」\n\n"
        f"憑第一直覺，{length_hint}"
        "就像真的操作到這一步時在心裡碎念或跟旁邊朋友講那樣，誠實講出你覺得順不順手、看不看得懂、"
        "以及還想不想繼續往下做或直接關掉放棄。不要客氣也不要美化，只要講這一句話。"
    )


def build_prompt(
    persona: dict,
    step_text: str,
    context: str = "",
    step_index: int = 1,
    total_steps: int = 1,
    prior_history: list[dict] | None = None,
    **kwargs,
) -> str:
    """Profile 介面相容入口，委派給 build_step_prompt。"""
    return build_step_prompt(
        persona,
        step_text,
        step_index=step_index,
        total_steps=total_steps,
        prior_history=prior_history,
        context=context,
        **kwargs,
    )


def build_followup_prompt(
    persona: dict,
    step_text: str,
    utterance: str,
    context: str = "",
    step_index: int | None = None,
    total_steps: int | None = None,
    prior_history: list[dict] | None = None,
    **kwargs,
) -> str:
    """對在某步驟卡關或放棄的受訪者進行單輪追問，問清楚怎麼改才願意繼續。"""
    topic = persona.get("topic") or "工作程序"
    ctx_block = (
        f"（已知背景：{context.strip()}）\n"
        if context and context.strip()
        else ""
    )
    step_label = (
        f"第 {step_index} / {total_steps} 步"
        if step_index is not None and total_steps is not None
        else (f"第 {step_index} 步" if step_index is not None else "這一步")
    )
    history_block = _format_prior_history(prior_history) if prior_history else ""
    return (
        f"你是剛剛正在操作「{topic}」的{persona.get('age', 30)}歲"
        f"{persona.get('job', '上班族')}{persona.get('name', '受訪者')}"
        f"（個性{persona.get('trait', '怕麻煩')}）。\n"
        f"{ctx_block}"
        f"{history_block}"
        f"你在{step_label}遇到這個要求：\n「{step_text}」\n"
        f"你當時的第一反應是：「{utterance}」\n\n"
        "現在設計團隊想聽你的真實建議：這一步只要改掉哪一個最讓你煩或看不懂的地方，"
        "或少做哪個動作，你才願意繼續往下走完？請用一句台灣口語直接講重點。"
    )


WORKFLOW_PROFILE = register_profile(
    Profile(
        name="workflow_funnel",
        label="工作程序輕量漏斗",
        mode="funnel",
        validated=WORKFLOW_VALIDATED,
        anchors=all_anchor_texts,
        build_prompt=build_prompt,
        build_followup_prompt=build_followup_prompt,
    )
)
