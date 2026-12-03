"""工作程序輕量漏斗（workflow_funnel）完整驗證測試（含真實 MiniLM-L12-v2）。

驗證項目：
1. Profile 註冊、INV-1 / INV-3（WORKFLOW_VALIDATED=False）、30 句錨定句結構與提示詞模板。
2. 真實 MiniLM-L12-v2 極端正評（Top2Box > 0.7）、極端負評（Bottom2Box > 0.7）與單調性測試。
3. 漏斗建立驗證（2–6 步）、INV-4 同 pid 同 variant 歷史隔離（不跨人、不跨方案）。
4. Early Drop-off：第 2 步棄單的 pid 第 3 步不再收到 Prompt，第 2 步流失人數、全程留存率、killer_quotes 與相對排名正確。
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from adapters.embedding import get_embed_fn
from panel_core import elicit, funnel as F, profile_workflow as PW, ssr
from panel_core.profiles import get_profile, list_profiles


def _expected_score(pmf: list[float]) -> float:
    return sum((i + 1) * pmf[i] for i in range(5))


def test_profile_and_prompts():
    prof = get_profile("workflow_funnel")
    assert prof.name == "workflow_funnel"
    assert prof.mode == "funnel"
    assert prof.validated is False
    assert PW.WORKFLOW_VALIDATED is False
    assert any(p["name"] == "workflow_funnel" and p["mode"] == "funnel" and p["validated"] is False for p in list_profiles())

    anchors = PW.all_anchor_texts()
    assert len(anchors) == 30, f"預期 30 句錨定句，收到 {len(anchors)}"
    assert prof.anchors() == anchors

    by_dim_score = {}
    for dim, score, sent in anchors:
        assert isinstance(sent, str) and len(sent) >= 15
        by_dim_score.setdefault(dim, {}).setdefault(score, []).append(sent)
    assert set(by_dim_score) == {"friction", "clarity", "continuation"}
    for dim, score_map in by_dim_score.items():
        assert set(score_map) == {1, 2, 3, 4, 5}, f"{dim} 分數不完整"
        for sc, sents in score_map.items():
            assert len(sents) == 2, f"{dim} 分數 {sc} 不是 2 句"

    persona = {
        "pid": 0,
        "name": "受訪者000",
        "age": 31,
        "gender": "女",
        "region": "北部",
        "job": "上班族",
        "trait": "怕麻煩",
        "verbosity": 0.7,
        "topic": "線上信用卡辦卡",
        "audience": "上班族",
    }
    history = [{"step": 1, "step_text": "輸入基本資料", "utterance": "欄位有點多但還行"}]
    prompt = PW.build_step_prompt(
        persona,
        "上傳身分證正反面",
        step_index=2,
        total_steps=3,
        prior_history=history,
        context="手機網頁版操作",
    )
    assert "第 2 / 3 步" in prompt
    assert "輸入基本資料" in prompt
    assert "欄位有點多但還行" in prompt
    assert "上傳身分證正反面" in prompt
    assert "手機網頁版操作" in prompt

    # 驗證透過 elicit.build_prompt / build_followup_prompt 委派相容
    delegated = elicit.build_prompt(
        persona,
        "上傳身分證正反面",
        context="手機網頁版操作",
        profile="workflow_funnel",
        step_index=2,
        total_steps=3,
        prior_history=history,
    )
    assert delegated == prompt

    fu = elicit.build_followup_prompt(
        persona,
        "上傳身分證正反面",
        "重拍三次一直失敗超煩",
        context="手機網頁版操作",
        profile="workflow_funnel",
        step_index=2,
        total_steps=3,
    )
    assert "重拍三次一直失敗超煩" in fu
    assert "上傳身分證正反面" in fu
    print("TEST1 Profile 註冊、30 句結構與分步提示詞 ok")


def test_anchor_extremes_and_monotonicity(embed_fn):
    anchor_vecs = [(g, s, t, embed_fn(t)) for g, s, t in PW.all_anchor_texts()]

    # 1. 各維度 1-5 分錨定句自身：單調遞增 + 1 分 B2B > 0.7 + 5 分 T2B > 0.7
    for g in PW.GROUPS:
        means = []
        for score_val in range(1, 6):
            pmfs = [elicit.pmf_from_vectors(embed_fn(s), anchor_vecs) for s in g["sentences"][score_val]]
            for p in pmfs:
                assert len(p) == 5 and abs(sum(p) - 1.0) < 1e-6
            means.append(sum(_expected_score(p) for p in pmfs) / len(pmfs))
            if score_val == 1:
                avg_b2b = sum(ssr.bottom2box(p) for p in pmfs) / len(pmfs)
                assert avg_b2b > 0.7, f"{g['name']} 1分 B2B={avg_b2b:.4f} <= 0.7"
            if score_val == 5:
                avg_t2b = sum(ssr.top2box(p) for p in pmfs) / len(pmfs)
                assert avg_t2b > 0.7, f"{g['name']} 5分 T2B={avg_t2b:.4f} <= 0.7"
        assert all(means[i] < means[i + 1] for i in range(4)), (
            f"{g['name']} 非單調遞增: {[round(x, 4) for x in means]}"
        )
        print(f"  anchor_monotonicity {g['name']}: {[round(x, 3) for x in means]}")

    # 2. 未見過（out-of-sample）極端正評 / 極端負評 / 分級句測試
    pos_cases = [
        "這介面超好懂又順手，我點兩下就填完了，馬上按送出繼續下一步！",
        "超順暢的體驗，指示很直白又省事，我現在就想直接把它全部弄完。",
        "每個步驟都寫得清清楚楚，操作超順滑，我願意馬上接著做完！",
    ]
    neg_cases = [
        "叫我重拍三次身分證還一直失敗，超煩的我直接把視窗關掉不辦了！",
        "到底在寫什麼鬼東西完全看不懂，搞得一肚子火，直接放棄退出。",
        "要填二十幾個欄位有夠麻煩又卡住，浪費時間，我不幹了關掉！",
    ]
    for text in pos_cases:
        pmf = elicit.pmf_from_vectors(embed_fn(text), anchor_vecs)
        t2b = ssr.top2box(pmf)
        assert t2b > 0.7, f"極端正評 T2B={t2b:.4f} <= 0.7 ({text})"
    for text in neg_cases:
        pmf = elicit.pmf_from_vectors(embed_fn(text), anchor_vecs)
        b2b = ssr.bottom2box(pmf)
        assert b2b > 0.7, f"極端負評 B2B={b2b:.4f} <= 0.7 ({text})"

    # 3. 1 -> 3 -> 5 分級未見過台詞單調性
    graded = [
        "寫得亂七八糟又超卡，我直接關掉網頁不做了。",
        "就普通填表步驟，照著看一看按下一頁，沒什麼特別的感覺。",
        "超順暢又直覺，我看一眼就填完並馬上繼續完成全部流程。",
    ]
    graded_e = [_expected_score(elicit.pmf_from_vectors(embed_fn(t), anchor_vecs)) for t in graded]
    assert graded_e[0] < graded_e[1] < graded_e[2], f"未見台詞非單調: {graded_e}"
    print(f"TEST2 MiniLM-L12-v2 極端句與單調性 ok (graded E={[round(x, 3) for x in graded_e]})")


def test_create_funnel_validation():
    # 支援 list[list[str]] 與 dict[str, list[str]]
    p_list = F.create_funnel("報稅", "上班族", [["步1", "步2", "步3"], ["甲1", "甲2", "甲3"]], panel_size=5)
    assert list(p_list["variants"]) == ["A", "B"]

    for bad_steps in ([["只有一步"]], [["1", "2", "3", "4", "5", "6", "7"]]):
        try:
            F.create_funnel("報稅", "上班族", bad_steps, panel_size=5)
            raise AssertionError("應擋下非 2–6 步方案")
        except ValueError:
            pass

    try:
        F.create_funnel("報稅", "上班族", [["步1", "步2"]], panel_size=5, profile="offer")
        raise AssertionError("應拒絕 single profile 用於漏斗")
    except ValueError:
        pass
    print("TEST3 create_funnel 步驟數與 profile 驗證 ok")


def test_history_isolation_and_early_dropoff(embed_fn):
    proj = F.create_funnel(
        topic="手機門號線上續約",
        audience="台灣上班族",
        variants_steps={
            "A": ["選資費方案", "簡訊驗證碼", "一鍵確認送出"],
            "B": ["選資費方案", "填寫20欄紙本PDF並拍照上傳", "等待人工審核"],
        },
        panel_size=6,
        context="通勤滑手機辦理",
    )

    # ---- Step 0：所有人皆無歷史紀錄 ----
    prompts_a0 = F.build_step_prompts(proj, "A", 0)
    prompts_b0 = F.build_step_prompts(proj, "B", 0)
    assert [p["pid"] for p in prompts_a0] == [0, 1, 2, 3, 4, 5]
    assert [p["pid"] for p in prompts_b0] == [0, 1, 2, 3, 4, 5]
    assert all(p["prior_history"] == [] for p in prompts_a0)

    smooth = "這一步超順暢又清楚，點兩下就填好了，馬上繼續下一步！"
    quit_utt = "要搞這麼複雜又看不懂，超煩的我直接關掉網頁放棄不辦了！"

    # Step 0：A 方案全員順暢（0 流失）；B 方案 pid 0 棄單（1 流失）
    utt_a0 = {pid: f"TAG_A_P{pid}_S0：{smooth}" for pid in range(6)}
    utt_b0 = {
        pid: (f"TAG_B_P{pid}_S0：{quit_utt}" if pid == 0 else f"TAG_B_P{pid}_S0：{smooth}")
        for pid in range(6)
    }
    res_a0 = F.ingest_and_score_step(proj, "A", 0, utt_a0, embed_fn)
    res_b0 = F.ingest_and_score_step(proj, "B", 0, utt_b0, embed_fn)
    assert res_a0["dropped_count"] == 0 and res_a0["active_count"] == 6
    assert res_b0["dropped_count"] == 1 and res_b0["active_count"] == 5
    assert proj["funnel_state"]["B"]["0"]["status"] == "dropped"
    assert proj["funnel_state"]["B"]["0"]["step_statuses"] == ["dropped", "dropped", "dropped"]

    # ---- Step 1：驗證歷史隔離（不跨人、不跨方案）+ B 的 pid 0 不再收到 Prompt ----
    prompts_a1 = F.build_step_prompts(proj, "A", 1)
    prompts_b1 = F.build_step_prompts(proj, "B", 1)
    assert [p["pid"] for p in prompts_a1] == [0, 1, 2, 3, 4, 5]
    assert [p["pid"] for p in prompts_b1] == [1, 2, 3, 4, 5], "B 方案第 1 步棄單的 pid 0 不得再產出 Prompt"

    for p in prompts_a1:
        pid = p["pid"]
        txt = p["prompt"]
        assert f"TAG_A_P{pid}_S0" in txt, f"A pid {pid} 缺少自己的前步紀錄"
        for other in range(6):
            if other != pid:
                assert f"TAG_A_P{other}_S0" not in txt, f"跨人污染：A pid {pid} 看到 pid {other}"
            assert f"TAG_B_P{other}_S0" not in txt, f"跨方案污染：A pid {pid} 看到 B 的反應"

    for p in prompts_b1:
        pid = p["pid"]
        txt = p["prompt"]
        assert f"TAG_B_P{pid}_S0" in txt
        for other in range(6):
            if other != pid:
                assert f"TAG_B_P{other}_S0" not in txt
            assert f"TAG_A_P{other}_S0" not in txt

    # Step 1：A 方案 pid 4 棄單（1 流失）；B 方案 pid 1, 2, 3 棄單（3 流失）
    utt_a1 = {
        pid: (f"TAG_A_P{pid}_S1：{quit_utt}" if pid == 4 else f"TAG_A_P{pid}_S1：{smooth}")
        for pid in range(6)
    }
    utt_b1 = {
        pid: (f"TAG_B_P{pid}_S1：{quit_utt}" if pid in (1, 2, 3) else f"TAG_B_P{pid}_S1：{smooth}")
        for pid in [1, 2, 3, 4, 5]
    }
    res_a1 = F.ingest_and_score_step(proj, "A", 1, utt_a1, embed_fn)
    res_b1 = F.ingest_and_score_step(proj, "B", 1, utt_b1, embed_fn)
    assert res_a1["dropped_count"] == 1 and res_a1["active_count"] == 5
    assert res_b1["dropped_count"] == 3 and res_b1["active_count"] == 2
    assert proj["funnel_state"]["A"]["4"]["status"] == "dropped"
    assert proj["funnel_state"]["A"]["4"]["step_statuses"] == ["passed", "dropped", "dropped"]
    for dropped_pid in (1, 2, 3):
        assert proj["funnel_state"]["B"][str(dropped_pid)]["step_statuses"] == ["passed", "dropped", "dropped"]

    # ---- Step 2：第 2 步棄單的 pid 在第 3 步不得收到 Prompt ----
    prompts_a2 = F.build_step_prompts(proj, "A", 2)
    prompts_b2 = F.build_step_prompts(proj, "B", 2)
    assert [p["pid"] for p in prompts_a2] == [0, 1, 2, 3, 5]
    assert [p["pid"] for p in prompts_b2] == [4, 5]
    assert len(prompts_b2[0]["prior_history"]) == 2
    assert "TAG_B_P4_S0" in prompts_b2[0]["prompt"] and "TAG_B_P4_S1" in prompts_b2[0]["prompt"]
    assert "TAG_B_P1_S1" not in prompts_b2[0]["prompt"]

    utt_a2 = {pid: f"TAG_A_P{pid}_S2：{smooth}" for pid in [0, 1, 2, 3, 5]}
    utt_b2 = {pid: f"TAG_B_P{pid}_S2：{smooth}" for pid in [4, 5]}
    res_a2 = F.ingest_and_score_step(proj, "A", 2, utt_a2, embed_fn)
    res_b2 = F.ingest_and_score_step(proj, "B", 2, utt_b2, embed_fn)
    assert res_a2["dropped_count"] == 0 and res_a2["active_count"] == 5
    assert res_b2["dropped_count"] == 0 and res_b2["active_count"] == 2

    # 測試 JSON 序列化後仍可正常 summarize
    proj_reloaded = json.loads(json.dumps(proj, ensure_ascii=False))
    summary = F.summarize_funnel(proj_reloaded)
    assert summary["panels_validated"] is False
    assert summary["ranking"][0]["variant_id"] == "A"
    assert summary["ranking"][1]["variant_id"] == "B"

    va = summary["variants"]["A"]
    vb = summary["variants"]["B"]
    assert va["step_drop_counts"] == [0, 1, 0]
    assert va["retention_curve"] == [6 / 6, 5 / 6, 5 / 6]
    assert va["final_retention"] == 5 / 6
    assert va["bottleneck_step"] == 2
    assert any("TAG_A_P4_S1" in q for kq in va["killer_quotes"] for q in kq["quotes"])

    assert vb["step_drop_counts"] == [1, 3, 0]
    assert vb["retention_curve"] == [5 / 6, 2 / 6, 2 / 6]
    assert vb["final_retention"] == 2 / 6
    assert vb["bottleneck_step"] == 2
    assert len(vb["steps"][1]["killer_quotes"]) == 3
    print("TEST4 漏斗歷史隔離、Early Drop-off 與留存統計 ok")


def test_all_dropped_edge_case(embed_fn):
    proj = F.create_funnel(
        topic="複雜退款申請",
        audience="一般用戶",
        variants_steps={"A": ["輸入單號", "傳真切結書", "寄回紙本"]},
        panel_size=3,
    )
    quit_utt = "超煩根本看不懂要怎麼弄，直接關掉放棄不退了！"
    F.ingest_and_score_step(proj, "A", 0, {0: quit_utt, 1: quit_utt, 2: quit_utt}, embed_fn)
    assert F.build_step_prompts(proj, "A", 1) == []
    res1 = F.ingest_and_score_step(proj, "A", 1, {}, embed_fn)
    assert res1["entered_count"] == 0 and res1["active_count"] == 0 and res1["retention_rate"] == 0.0
    summary = F.summarize_funnel(proj)
    assert summary["variants"]["A"]["final_retention"] == 0.0
    print("TEST5 全員提前棄單邊界情境 ok")


def main():
    embed_fn = get_embed_fn()
    test_profile_and_prompts()
    test_anchor_extremes_and_monotonicity(embed_fn)
    test_create_funnel_validation()
    test_history_isolation_and_early_dropoff(embed_fn)
    test_all_dropped_edge_case(embed_fn)
    print("ALL PASS")


if __name__ == "__main__":
    main()
