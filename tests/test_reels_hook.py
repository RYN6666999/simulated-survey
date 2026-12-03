"""Reels 短影音前 3 秒鉤子面向（reels_hook）極端句單調性與契約回歸測試。

使用真實 MiniLM-L12-v2 embedding 驗證：
1. Profile 註冊與 INV-3（REELS_VALIDATED == False）與提示詞契約
2. 極端正評台詞 Top2Box > 0.7
3. 極端負評台詞 Bottom2Box > 0.7
4. 各維度 1～5 分（Leave-One-Out 與跨級台詞）平均期望分數呈嚴格單調遞增
5. panel.create(..., profile="reels_hook") 端到端整合（含 panels_validated == False）
"""

import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

import panel_core.profile_reels as PR  # noqa: E402, F401 — 觸發模組層 register_profile
from adapters.embedding import get_embed_fn  # noqa: E402
from panel_core import elicit, panel as P, ssr  # noqa: E402
from panel_core.profiles import get_profile, list_profiles  # noqa: E402


def _expected_score(pmf: list[float]) -> float:
    return sum((idx + 1) * prob for idx, prob in enumerate(pmf))


def test_profile_contract():
    prof = get_profile("reels_hook")
    assert prof.name == "reels_hook"
    assert prof.label == "短影音前3秒鉤子"
    assert prof.mode == "single"
    assert prof.validated is False and PR.REELS_VALIDATED is False, "INV-3: 未實測前必須為 False"
    assert any(item["name"] == "reels_hook" and item["validated"] is False for item in list_profiles())

    anchors = prof.anchors()
    assert len(anchors) == 30, f"應為 30 句錨定句，實得 {len(anchors)}"
    groups = {}
    for g, score_val, sent in anchors:
        assert isinstance(sent, str) and len(sent) >= 12
        groups.setdefault(g, {}).setdefault(score_val, []).append(sent)
    assert set(groups) == {"stop_curiosity", "pain_resonance", "swipe_defense"}
    for g, by_score in groups.items():
        assert set(by_score) == {1, 2, 3, 4, 5}, f"{g} 缺少分數"
        for s_val, sents in by_score.items():
            assert len(sents) == 2, f"{g} {s_val}分應為 2 句"

    persona = {
        "pid": 0,
        "name": "受訪者000",
        "age": 28,
        "gender": "女",
        "region": "北部",
        "job": "上班族",
        "trait": "怕麻煩",
        "verbosity": 0.7,
        "topic": "上班族肩膀痠痛伸展",
        "audience": "久坐上班族",
    }
    p_txt = elicit.build_prompt(
        persona, "每天坐辦公室超過8小時的人注意了", context="晚上滑手機", profile="reels_hook", extra="ignored"
    )
    assert "IG Reels / TikTok" in p_txt and "前 3 秒" in p_txt
    assert "每天坐辦公室超過8小時的人注意了" in p_txt and "晚上滑手機" in p_txt

    fu_txt = elicit.build_followup_prompt(
        persona, "每天坐辦公室超過8小時的人注意了", "廢話太多直接滑走", context="晚上滑手機", profile="reels_hook", k=1
    )
    assert "IG Reels / TikTok" in fu_txt and "前 3 秒" in fu_txt and "廢話太多直接滑走" in fu_txt
    print("CONTRACT ok: reels_hook 註冊、30句結構、INV-3 與提示詞模板全部通過")


def test_minilm_monotonicity_and_extremes():
    embed = get_embed_fn()
    prof = get_profile("reels_hook")
    anchor_vecs = [(g, s, t, embed(t)) for g, s, t in prof.anchors()]

    # 1. 極端正評台詞：Top2Box > 0.7
    pos_utterances = [
        "太精彩太有共鳴了！超好奇後面怎麼講，真心分享超喜歡一定要看完！",
        "這句話直接講到我心坎裡，好吸引人又超真誠，我一定要看到最後！",
        "第一秒就抓住我的注意力，超有感又很有說服力，一定停下來看完整支！",
    ]
    for u in pos_utterances:
        pmf = elicit.pmf_from_vectors(embed(u), anchor_vecs)
        t2b = ssr.top2box(pmf)
        b2b = ssr.bottom2box(pmf)
        assert t2b > 0.7, f"極端正評 Top2Box 應 > 0.7，實得 {t2b:.4f} ({u})"
        print(f"POS ok: Top2Box={t2b:.4f} Bottom2Box={b2b:.4f} E={_expected_score(pmf):.3f} | {u}")

    # 2. 極端負評台詞：Bottom2Box > 0.7
    neg_utterances = [
        "又來了假掰業配廢話，無聊透頂又跟我毫無關係，直接滑走封鎖！",
        "推銷感超重很反感，內容空洞無趣又老套，看半秒就直接滑掉！",
        "不知道在講什麼廢話，太像詐騙廣告又無聊，直接劃掉浪費時間！",
    ]
    for u in neg_utterances:
        pmf = elicit.pmf_from_vectors(embed(u), anchor_vecs)
        b2b = ssr.bottom2box(pmf)
        t2b = ssr.top2box(pmf)
        assert b2b > 0.7, f"極端負評 Bottom2Box 應 > 0.7，實得 {b2b:.4f} ({u})"
        print(f"NEG ok: Bottom2Box={b2b:.4f} Top2Box={t2b:.4f} E={_expected_score(pmf):.3f} | {u}")

    # 3. 各維度 1～5 分 Leave-One-Out 單調遞增（排除自身向量，驗證真正語意階梯）
    for group in PR.GROUPS:
        gname = group["name"]
        level_means = {}
        for r in range(1, 6):
            scores = []
            for sent in group["sentences"][r]:
                loo_anchors = [a for a in anchor_vecs if a[2] != sent]
                pmf = elicit.pmf_from_vectors(embed(sent), loo_anchors)
                scores.append(_expected_score(pmf))
            level_means[r] = sum(scores) / len(scores)
        for r in range(1, 5):
            assert level_means[r] < level_means[r + 1], (
                f"{gname} 維度 1–5 分未嚴格單調遞增: {level_means}"
            )
        print(
            f"DIM_MONO ok [{gname}]: "
            + " < ".join(f"{r}分({level_means[r]:.3f})" for r in range(1, 6))
        )

    # 4. 跨級未見台詞 1→5 分單調遞增
    graded_unseen = {
        1: "無聊透頂又滿滿假掰業配味，跟我毫無關係，直接滑走封鎖！",
        2: "開頭平淡無趣又有點刻意推銷，沒什麼共鳴，大概看兩句就滑掉。",
        3: "就一般正常的短片開頭，不好不壞算平淡，看心情隨便看看。",
        4: "這句開頭蠻有意思也貼近我平常碰到的問題，態度挺真誠的，會多看幾秒。",
        5: "太精彩太有共鳴了！講到我心坎裡又超真誠，超好奇一定要看完！",
    }
    graded_means = {}
    for r in range(1, 6):
        pmf = elicit.pmf_from_vectors(embed(graded_unseen[r]), anchor_vecs)
        graded_means[r] = _expected_score(pmf)
    for r in range(1, 5):
        assert graded_means[r] < graded_means[r + 1], (
            f"未見分級台詞 1–5 分未嚴格單調遞增: {graded_means}"
        )
    print(
        "GRADED_UNSEEN_MONO ok: "
        + " < ".join(f"{r}分({graded_means[r]:.3f})" for r in range(1, 6))
    )

    # 5. panel 端到端整合測試（小面板 6 人，使用真實 MiniLM）
    proj = P.create(
        "時間管理短影音",
        "台北市上班族",
        ["滑走廢話版開場", "直擊痛點強鉤子版"],
        panel_size=6,
        context="深夜滑 Reels",
        profile="reels_hook",
    )
    prompts = P.build_prompts(proj)
    assert len(prompts) == 12
    assert all("IG Reels / TikTok" in item["prompt"] for item in prompts)
    P.ingest(
        proj,
        "A",
        ["又來了假掰業配廢話，無聊透頂又跟我毫無關係，直接滑走封鎖！"] * 6,
    )
    P.ingest(
        proj,
        "B",
        ["太精彩太有共鳴了！超好奇後面怎麼講，真心分享超喜歡一定要看完！"] * 6,
    )
    res = P.score(proj, embed)
    assert res["panels_validated"] is False
    assert res["ranking"][0]["variant_id"] == "B"
    assert res["ranking"][0]["top2box"] > 0.7
    assert res["ranking"][1]["bottom2box"] > 0.7
    fu = P.build_followup_prompts(proj, res, "A", limit=2)
    assert len(fu) == 2 and "IG Reels / TikTok" in fu[0]["prompt"]
    print(
        f"E2E_PANEL ok: winner={res['ranking'][0]['variant_id']}, "
        f"B_T2B={res['ranking'][0]['top2box']}, A_B2B={res['ranking'][1]['bottom2box']}, "
        f"panels_validated={res['panels_validated']}"
    )


if __name__ == "__main__":
    test_profile_contract()
    test_minilm_monotonicity_and_extremes()
    print("ALL PASS")
