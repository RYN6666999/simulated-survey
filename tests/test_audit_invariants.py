"""Step 7 獨立審驗官回歸與對抗測試套件（INV-1 ~ INV-4 + 接縫契約 + 實戰攻擊）。

涵蓋：
1. INV-1：adapters 層零計分公式（AST/靜態檢查）、純邏輯核心零模型/網路相依、所有面向輸出 5 維浮點機率分布（不整數化）。
2. INV-2：預設 offer 向後相容性（不傳 profile 與 profile='offer' 100% 等價）、跨模式防護。
3. INV-3：未驗證面向（reels_hook, workflow_funnel）validated 強制為 False，且真實 MiniLM 通過極端句單調性驗證。
4. INV-4：隨機屬性測試（多方案、多步驟 2–6 步、多受訪者、金絲雀台詞標記），驗證零跨人/跨方案污染與 Early Drop-off 永久截斷。
5. 對抗模擬：不存在 profile、0/1/7 步驟、全體 Step 0 棄單、未跑台詞即呼叫 CLI/API score/report/compare/followup、重複 /run、惡意字串注入（{}、</script>、換行、[開頭）。
"""

import ast
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from fastapi.testclient import TestClient  # noqa: E402

from adapters import api, mcp_server, runner, store  # noqa: E402
from adapters.embedding import get_embed_fn  # noqa: E402
from panel_core import elicit, funnel as F, panel as P, report as report_mod, ssr  # noqa: E402
from panel_core.profiles import get_profile, list_profiles  # noqa: E402


def _fake_embed(text: str) -> list[float]:
    v = [0.0] * 64
    for ch in text:
        h = int(hashlib.md5(ch.encode("utf-8")).hexdigest(), 16)
        v[h % 64] += 1.0
        v[(h >> 8) % 64] += 0.5
    return v


def _expected_score(pmf: list[float]) -> float:
    return sum((i + 1) * p for i, p in enumerate(pmf))


def test_inv1_adapters_zero_scoring_and_pmf_shape():
    # 1) AST + 靜態掃描所有 adapters/*.py，確認零計分公式
    adapters_dir = os.path.join(ROOT, "adapters")
    banned_func_names = re.compile(r"(pmf|softmax|cos|similarity|top2box|bottom2box|rank)", re.I)
    for fname in sorted(os.listdir(adapters_dir)):
        if not fname.endswith(".py"):
            continue
        fpath = os.path.join(adapters_dir, fname)
        src = open(fpath, encoding="utf-8").read()
        tree = ast.parse(src, filename=fname)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                assert not banned_func_names.search(node.name), (
                    f"adapters/{fname}:{node.lineno} 出現疑似計分函式定義 {node.name}"
                )
        for lineno, line in enumerate(src.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#") or "import" in stripped:
                continue
            assert "softmax" not in stripped and "Math.pow" not in stripped, (
                f"adapters/{fname}:{lineno} 出現禁用計分關鍵字"
            )
            assert "pmf_from_vectors" not in stripped, (
                f"adapters/{fname}:{lineno} 不得在 adapter 呼叫底層向量比對"
            )

    # 2) static/index.html 嚴守文案憲法
    html = open(os.path.join(adapters_dir, "static", "index.html"), encoding="utf-8").read()
    for forbidden in ("SSR", "PMF", "Top2Box", "Bottom2Box"):
        assert not re.search(rf"\b{forbidden}\b", html, re.I), f"index.html 洩漏術語 {forbidden}"

    # 3) panel_core 模組在隔離環境下不引入任何網路或模型套件
    code = (
        "import sys; "
        "import panel_core.profiles, panel_core.profile_reels, panel_core.profile_workflow, "
        "panel_core.funnel, panel_core.elicit, panel_core.panel; "
        "bad = [m for m in ('adapters', 'torch', 'sentence_transformers', 'openai', 'requests', 'fastapi', 'curl_cffi') if m in sys.modules]; "
        "assert not bad, bad"
    )
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)

    # 4) 所有註冊 profile 的 PMF 必為 5 維浮點機率分布、和為 1、不整數化
    for prof_info in list_profiles():
        prof = get_profile(prof_info["name"])
        avecs = [(g, s, t, _fake_embed(t)) for g, s, t in prof.anchors()]
        assert len(avecs) >= 15
        for sample in ("完全看不懂直接滑走封鎖", "普通一般般看看", "超棒超順暢我一定要買一定要看完！"):
            pmf = elicit.pmf_from_vectors(_fake_embed(sample), avecs)
            assert len(pmf) == 5
            assert all(isinstance(x, float) and 0.0 <= x <= 1.0 for x in pmf)
            assert abs(sum(pmf) - 1.0) < 1e-6
            assert any(0.0 < x < 1.0 for x in pmf), f"PMF 不得整數化: {pmf}"
    print("AUDIT_INV1 ok: adapters 零計分、core 零模型依賴、全 profile 5 維浮點 PMF 通過")


def test_inv2_offer_backward_compatibility_and_mode_guards():
    p_default = P.create("健身課", "台北市上班族", ["超便宜健身課", "在家輕鬆練"], panel_size=8, context="限時3天")
    p_offer = P.create("健身課", "台北市上班族", ["超便宜健身課", "在家輕鬆練"], panel_size=8, context="限時3天", profile="offer")

    assert p_default == p_offer
    assert p_default["profile"] == "offer"

    prompts_def = P.build_prompts(p_default)
    prompts_off = P.build_prompts(p_offer)
    assert prompts_def == prompts_off and len(prompts_def) == 16

    for per in p_default["panel"]:
        assert elicit.build_prompt(per, "測試文案", context="背景") == elicit.build_prompt(
            per, "測試文案", context="背景", profile="offer"
        )
        assert elicit.build_prompt(per, "測試文案", context="背景") == get_profile("offer").build_prompt(
            per, "測試文案", context="背景"
        )
        assert elicit.build_followup_prompt(per, "測試文案", "太貴了", context="背景") == elicit.build_followup_prompt(
            per, "測試文案", "太貴了", context="背景", profile="offer"
        )

    utts_a = ["一句話就懂他要賣什麼，我想問價錢" for _ in p_default["panel"]]
    utts_b = ["看起來就是詐騙，我不會點" for _ in p_default["panel"]]
    P.ingest(p_default, "A", utts_a)
    P.ingest(p_default, "B", utts_b)
    P.ingest(p_offer, "A", utts_a)
    P.ingest(p_offer, "B", utts_b)

    res_def = P.score(p_default, _fake_embed)
    res_off = P.score(p_offer, _fake_embed)
    assert res_def == res_off
    assert res_def["panels_validated"] is True
    assert P.report(res_def) == P.report(res_off)
    assert P.build_followup_prompts(p_default, res_def, "B") == P.build_followup_prompts(p_offer, res_off, "B")

    # 跨模式誤用防護
    try:
        P.create("t", "a", ["v1", "v2"], profile="workflow_funnel")
        raise AssertionError("P.create 應拒絕 funnel mode 的 profile")
    except ValueError:
        pass

    try:
        F.create_funnel("t", "a", [["s1", "s2"]], profile="offer")
        raise AssertionError("F.create_funnel 應拒絕 single mode 的 profile")
    except ValueError:
        pass

    try:
        P.create("t", "a", ["v1", "v2"], panel_size=0)
        raise AssertionError("P.create 應拒絕 panel_size <= 0")
    except ValueError:
        pass

    try:
        P.ingest(p_default, "Z", utts_a)
        raise AssertionError("P.ingest 應拒絕不存在的 variant_id")
    except KeyError:
        pass
    print("AUDIT_INV2 ok: offer 向後相容 100% 等價與跨模式接縫防護通過")


def test_inv3_unvalidated_flags_and_minilm_extremes():
    by_name = {p["name"]: p for p in list_profiles()}
    assert by_name["offer"]["validated"] is True
    assert by_name["reels_hook"]["validated"] is False
    assert by_name["workflow_funnel"]["validated"] is False

    embed_fn = get_embed_fn()

    # reels_hook 端到端與極端單調性
    reels_anchors = [(g, s, t, embed_fn(t)) for g, s, t in get_profile("reels_hook").anchors()]
    r_pos = elicit.pmf_from_vectors(embed_fn("太精彩太有共鳴了！超好奇後面怎麼講，一定要看完！"), reels_anchors)
    r_mid = elicit.pmf_from_vectors(embed_fn("就普通一般的短影音開場，沒什麼特別的，隨便看一下。"), reels_anchors)
    r_neg = elicit.pmf_from_vectors(embed_fn("又來了假掰業配廢話，無聊透頂又跟我毫無關係，直接滑走封鎖！"), reels_anchors)
    assert ssr.top2box(r_pos) > 0.7 and ssr.bottom2box(r_neg) > 0.7
    assert _expected_score(r_neg) < _expected_score(r_mid) < _expected_score(r_pos)

    # workflow_funnel 端到端與極端單調性
    wf_anchors = [(g, s, t, embed_fn(t)) for g, s, t in get_profile("workflow_funnel").anchors()]
    w_pos = elicit.pmf_from_vectors(embed_fn("超順暢又直覺好懂，點兩下就填完，我現在就想一路送出完成！"), wf_anchors)
    w_mid = elicit.pmf_from_vectors(embed_fn("就普通填寫頁面，一般般沒什麼問題但也沒特別感想。"), wf_anchors)
    w_neg = elicit.pmf_from_vectors(embed_fn("步驟超級麻煩又完全看不懂在寫什麼，氣到直接關掉網頁放棄不辦了！"), wf_anchors)
    assert ssr.top2box(w_pos) > 0.7 and ssr.bottom2box(w_neg) > 0.7
    assert _expected_score(w_neg) < _expected_score(w_mid) < _expected_score(w_pos)
    print("AUDIT_INV3 ok: 未驗證旗標與雙新面向 MiniLM 單調性驗證通過")


def test_inv4_randomized_funnel_isolation_property():
    rng = random.Random(20261203)
    # 建置 1 維確定性假向量：讓 "PASS_SENTENCE" 與 "DROP_SENTENCE" 明確分出正負極
    prof = get_profile("workflow_funnel")
    anchors = prof.anchors()
    pos_anchor = next(t for _g, s, t in anchors if s == 5)
    neg_anchor = next(t for _g, s, t in anchors if s == 1)

    def tag_invariant_embed(text: str) -> list[float]:
        # 移除 CANARY token 再做 hash，確保模型分數只看語意不看標籤，同時驗證台詞保留了 CANARY
        cleaned = re.sub(r"CANARY_[A-Z0-9_]+:", "", text)
        if "順暢好懂繼續" in cleaned:
            cleaned = pos_anchor
        elif "超煩看不懂關掉" in cleaned:
            cleaned = neg_anchor
        return _fake_embed(cleaned)

    for trial in range(12):
        n_variants = rng.randint(2, 4)
        panel_size = rng.randint(4, 10)
        variants_steps = {}
        for v_idx in range(n_variants):
            vid = chr(ord("A") + v_idx)
            n_steps = rng.randint(2, 6)
            variants_steps[vid] = [f"{vid}_步{s+1}" for s in range(n_steps)]

        proj = F.create_funnel(
            topic=f"隨機測試主題_{trial}",
            audience="上班族",
            variants_steps=variants_steps,
            panel_size=panel_size,
            context=f"情境_{trial}",
        )

        expected_active = {vid: set(range(panel_size)) for vid in variants_steps}
        expected_dropped = {vid: set() for vid in variants_steps}

        max_steps = max(len(s) for s in variants_steps.values())
        for step_idx in range(max_steps):
            for vid, steps in variants_steps.items():
                if step_idx >= len(steps):
                    continue
                prompts = F.build_step_prompts(proj, vid, step_idx)
                got_pids = {p["pid"] for p in prompts}
                assert got_pids == expected_active[vid], (
                    f"trial={trial} vid={vid} step={step_idx}: 活躍 pid 不符 {got_pids} != {expected_active[vid]}"
                )
                assert got_pids.isdisjoint(expected_dropped[vid]), "已棄單 pid 竟再度產生 prompt"

                # 驗證 INV-4 歷史隔離（不跨人、不跨方案、不含未來步驟）
                for item in prompts:
                    pid = item["pid"]
                    hist = item["prior_history"]
                    assert len(hist) == step_idx
                    assert [h["step"] for h in hist] == list(range(1, step_idx + 1))
                    my_prefix = f"CANARY_{vid}_P{pid}_S"
                    for h_idx, h in enumerate(hist):
                        assert f"{my_prefix}{h_idx}:" in h["utterance"]
                        assert f"{my_prefix}{h_idx}:" in item["prompt"]
                    # 掃描 prompt 內的所有 CANARY token，確認 100% 屬於自己且步數 < step_idx
                    found_canaries = re.findall(r"CANARY_([A-Z]+)_P(\d+)_S(\d+)", item["prompt"])
                    for c_vid, c_pid, c_step in found_canaries:
                        assert c_vid == vid, f"跨方案污染：{vid} pid {pid} 看到 {c_vid}"
                        assert int(c_pid) == pid, f"跨受訪者污染：{vid} pid {pid} 看到 pid {c_pid}"
                        assert int(c_step) < step_idx, f"未來步驟洩漏：{c_step} >= {step_idx}"

                utterances_by_pid = {}
                newly_dropped = set()
                for pid in sorted(expected_active[vid]):
                    should_drop = rng.random() < 0.35
                    phrase = "超煩看不懂關掉放棄不辦" if should_drop else "順暢好懂繼續往下做"
                    utterances_by_pid[pid] = f"CANARY_{vid}_P{pid}_S{step_idx}:{phrase}"
                    if should_drop:
                        newly_dropped.add(pid)

                step_res = F.ingest_and_score_step(proj, vid, step_idx, utterances_by_pid, tag_invariant_embed)
                assert step_res["entered_count"] == len(expected_active[vid])
                assert step_res["dropped_count"] == len(newly_dropped)
                assert step_res["active_count"] == len(expected_active[vid]) - len(newly_dropped)
                assert abs(step_res["retention_rate"] - (step_res["active_count"] / panel_size)) < 1e-12

                for pid in newly_dropped:
                    st = proj["funnel_state"][vid][str(pid)]
                    assert st["status"] == "dropped"
                    assert st["dropped_at"] == step_idx
                    assert st["step_statuses"][step_idx:] == ["dropped"] * (len(steps) - step_idx)

                expected_active[vid] -= newly_dropped
                expected_dropped[vid] |= newly_dropped

        summary = F.summarize_funnel(proj)
        assert summary["panels_validated"] is False
        for vid, vsum in summary["variants"].items():
            curve = vsum["retention_curve"]
            assert len(curve) == len(variants_steps[vid])
            assert all(curve[i] >= curve[i + 1] for i in range(len(curve) - 1)), f"留存曲線未單調遞減: {curve}"
            assert vsum["completed_count"] + vsum["total_dropped"] == panel_size
            assert vsum["completed_count"] == len(expected_active[vid])
        # 驗證 ranking 排序與 final_retention 嚴格一致
        ranks = summary["ranking"]
        for i in range(len(ranks) - 1):
            a, b = ranks[i], ranks[i + 1]
            assert (-a["final_retention"], a["total_dropped"], a["variant_id"]) <= (
                -b["final_retention"], b["total_dropped"], b["variant_id"]
            )
    print("AUDIT_INV4 ok: 12 輪隨機漏斗屬性測試（2–6 步 × 金絲雀隔離 × 棄單截斷）全部通過")


def test_adversarial_inputs_and_empty_states(monkeypatch_flag: bool = True):
    # ---- 1. 不存在的 profile 與無效步驟數 ----
    for bad_prof in ("unknown_prof", "", None, 123):
        try:
            get_profile(bad_prof)  # type: ignore[arg-type]
            raise AssertionError(f"應拒絕無效 profile: {bad_prof!r}")
        except ValueError:
            pass

    for bad_steps in ([], [[]], [[""]], [["僅一步"]], [["1", "2", "3", "4", "5", "6", "7"]], {}):
        try:
            F.create_funnel("主題", "受眾", bad_steps, panel_size=3)  # type: ignore[arg-type]
            raise AssertionError(f"應拒絕無效漏斗步驟: {bad_steps!r}")
        except ValueError:
            pass

    # ---- 2. Step 0 全員放棄後的 Step 1 / Step 2 / summarize / runner / API 邊界 ----
    proj = F.create_funnel(
        "退貨流程",
        "一般消費者",
        {"A": ["填表", "上傳照片", "等待審核"], "B": ["掃條碼", "一鍵確認"]},
        panel_size=4,
    )
    prof = get_profile("workflow_funnel")
    neg_sentence = next(t for _g, s, t in prof.anchors() if s == 1)
    pos_sentence = next(t for _g, s, t in prof.anchors() if s == 5)
    F.ingest_and_score_step(proj, "A", 0, {i: neg_sentence for i in range(4)}, _fake_embed)
    assert F.build_step_prompts(proj, "A", 1) == []
    assert F.build_step_prompts(proj, "A", 2) == []
    s1 = F.ingest_and_score_step(proj, "A", 1, {}, _fake_embed)
    s2 = F.ingest_and_score_step(proj, "A", 2, {}, _fake_embed)
    assert s1["entered_count"] == 0 and s1["active_count"] == 0 and s1["retention_rate"] == 0.0 and s1["mean_pmf"] is None
    assert s2["entered_count"] == 0 and s2["active_count"] == 0 and s2["retention_rate"] == 0.0

    # B 正常走完
    F.ingest_and_score_step(proj, "B", 0, {i: pos_sentence for i in range(4)}, _fake_embed)
    F.ingest_and_score_step(proj, "B", 1, {i: pos_sentence for i in range(4)}, _fake_embed)
    sm = F.summarize_funnel(proj)
    assert sm["variants"]["A"]["final_retention"] == 0.0
    assert sm["variants"]["A"]["completed_count"] == 0
    assert sm["ranking"][0]["variant_id"] == "B"

    # ---- 3. 空狀態下 score / report（pure core + runner + MCP）不可噴 IndexError ----
    empty_single = P.create("t", "a", ["文案一", "文案二"], panel_size=3)
    try:
        P.score(empty_single, _fake_embed)
        raise AssertionError("空台詞 P.score 應拋 ValueError")
    except ValueError:
        pass
    try:
        report_mod.render({"ranking": [], "per_variant": []})
        raise AssertionError("空 ranking render 應拋 ValueError 而非 IndexError")
    except ValueError:
        pass

    # runner.run_funnel_auto 全體 Step 0 即棄單，確認後續步驟 0 次 LLM 呼叫
    proj_all_drop = F.create_funnel(
        "退貨流程", "用戶", {"A": ["步驟1", "步驟2", "步驟3"]}, panel_size=4
    )
    llm_calls = []

    def drop_all_llm(prompt: str) -> str:
        llm_calls.append(prompt)
        return neg_sentence

    auto_sum = runner.run_funnel_auto(proj_all_drop, _fake_embed, llm_fn=drop_all_llm, workers=1)
    assert len(llm_calls) == 4, f"全員 Step 0 棄單後應只呼 4 次 LLM，實得 {len(llm_calls)}"
    assert auto_sum["variants"]["A"]["final_retention"] == 0.0
    assert runner.score(proj_all_drop, _fake_embed)["variants"]["A"]["final_retention"] == 0.0

    # runner.full_report & mcp_server.panel_compare 空狀態防護
    tmp_extra = tempfile.mkdtemp(prefix="panel_audit_extra_")
    orig_s_extra = store.SESSIONS_DIR
    store.SESSIONS_DIR = tmp_extra
    try:
        store.save("empty_single_1", empty_single)
        try:
            runner.full_report("empty_single_1", _fake_embed, mode="prompts")
            raise AssertionError("未跑台詞 full_report 應拋 ValueError")
        except ValueError:
            pass
        _cmp_fn = getattr(mcp_server.panel_compare, "fn", mcp_server.panel_compare)
        try:
            _cmp_fn(project_id="empty_single_1", a="A", b="B")
            raise AssertionError("未跑台詞 MCP panel_compare 應拋 ValueError")
        except ValueError:
            pass
        unrun_funnel = F.create_funnel("t", "a", [["1", "2"]], panel_size=3)
        store.save("empty_funnel_1", unrun_funnel)
        fr_fun = runner.full_report("empty_funnel_1", _fake_embed, mode="prompts")
        assert fr_fun["variants"]["A"]["final_retention"] == 0.0
    finally:
        store.SESSIONS_DIR = orig_s_extra
        shutil.rmtree(tmp_extra, ignore_errors=True)

    # ---- 4. 惡意字串注入（{} / {key} / </script> / 換行 / 引號）不噴 KeyError / ValueError ----
    evil = '測試{0}{missing}</script><script>alert("xss")</script>\n第二行\'引號'
    evil_persona = {
        "pid": 0, "name": evil, "age": 30, "gender": "女", "region": evil,
        "job": evil, "trait": "怕麻煩", "verbosity": 0.7, "topic": evil, "audience": evil,
    }
    for prof_name in ("offer", "reels_hook"):
        p_txt = elicit.build_prompt(evil_persona, evil, context=evil, profile=prof_name)
        assert evil in p_txt
        fu_txt = elicit.build_followup_prompt(evil_persona, evil, evil, context=evil, profile=prof_name)
        assert evil in fu_txt

    wf_prompt = elicit.build_prompt(
        evil_persona, evil, context=evil, profile="workflow_funnel",
        step_index=2, total_steps=3,
        prior_history=[{"step": 1, "step_text": evil, "utterance": evil}],
    )
    assert evil in wf_prompt

    # ---- 5. FastAPI 完整對抗測試（無效輸入、空狀態、404、惡意字串、重複 /run、全數放棄）----
    tmp_dir = tempfile.mkdtemp(prefix="panel_audit_api_")
    orig_sessions = store.SESSIONS_DIR
    orig_ensure_llm = runner.ensure_llm_fn
    orig_emb_mod = sys.modules.get("adapters.embedding")
    store.SESSIONS_DIR = tmp_dir
    try:
        # 注入假 embedding 模組以避開重複載入
        import types
        fake_emb_mod = types.ModuleType("adapters.embedding")
        fake_emb_mod.get_embed_fn = lambda: _fake_embed
        sys.modules["adapters.embedding"] = fake_emb_mod

        client = TestClient(api.app, raise_server_exceptions=False)

        # 不存在 project_id → 404（非 500）
        for method, path in (
            ("get", "/api/panel/missing_id/prompts"),
            ("post", "/api/panel/missing_id/score"),
            ("post", "/api/panel/missing_id/run"),
            ("get", "/api/panel/missing_id/compare?a=A&b=B"),
            ("post", "/api/panel/missing_id/followup?variant_id=A"),
        ):
            r = getattr(client, method)(path)
            assert r.status_code == 404, f"{method} {path} 應回 404，實得 {r.status_code}: {r.text}"

        # 無效 profile / 無效漏斗步驟 → 400（非 500）
        assert client.post("/api/panel", json={"topic": "t", "audience": "a", "variants": ["1", "2"], "profile": "bad_prof"}).status_code == 400
        for bad_v in ([], [""], ["只有一步"], ["1\n2\n3\n4\n5\n6\n7"], {"A": ["一步"]}, {"A": ["1", "2", "3", "4", "5", "6", "7"]}):
            r = client.post("/api/panel", json={"topic": "t", "audience": "a", "variants": bad_v, "profile": "workflow_funnel"})
            assert r.status_code == 400, f"漏斗無效 variants {bad_v!r} 應回 400，實得 {r.status_code}: {r.text}"

        # Single 模式尚未跑完台詞即呼叫 score / compare / followup → 400（非 500）
        c_single = client.post(
            "/api/panel",
            json={"topic": evil, "audience": evil, "context": evil, "variants": [evil, "正常文案 B"], "profile": "reels_hook"},
        )
        assert c_single.status_code == 200, c_single.text
        sid = c_single.json()["project_id"]

        # prompts 含惡意字串不炸裂
        p_single = client.get(f"/api/panel/{sid}/prompts")
        assert p_single.status_code == 200 and len(p_single.json()) == 200
        assert evil in p_single.json()[0]["prompt"]

        for method, path in (
            ("post", f"/api/panel/{sid}/score"),
            ("get", f"/api/panel/{sid}/compare?a=A&b=B"),
            ("post", f"/api/panel/{sid}/followup?variant_id=A"),
        ):
            r = getattr(client, method)(path)
            assert r.status_code == 400, f"空台詞 {method} {path} 應回 400，實得 {r.status_code}: {r.text}"

        # ingest 不存在的 variant_id → 400
        bad_ing = client.post(f"/api/panel/{sid}/ingest", json={"utterances": {"Z": ["hi"] * 100}})
        assert bad_ing.status_code == 400

        # 正常 ingest 惡意字串台詞 + score + compare + nonexistent variant compare/followup
        ok_ing = client.post(
            f"/api/panel/{sid}/ingest",
            json={"utterances": {"A": [evil] * 100, "B": [pos_sentence] * 100}},
        )
        assert ok_ing.status_code == 200
        sc_res = client.post(f"/api/panel/{sid}/score")
        assert sc_res.status_code == 200 and sc_res.json()["panels_validated"] is False
        cmp_ok = client.get(f"/api/panel/{sid}/compare?a=A&b=B")
        assert cmp_ok.status_code == 200 and "verdict" in cmp_ok.json()
        assert client.get(f"/api/panel/{sid}/compare?a=A&b=Z").status_code == 400
        assert client.post(f"/api/panel/{sid}/followup?variant_id=Z").status_code == 400

        # Funnel 模式尚未跑台詞 → /score 回 400，/compare 回 400，/followup 回 400
        c_fun = client.post(
            "/api/panel",
            json={
                "topic": "測試漏斗",
                "audience": "上班族",
                "variants": [["步驟1 {x}", "步驟2 </script>"], ["步驟甲", "步驟乙"]],
                "profile": "workflow_funnel",
            },
        )
        assert c_fun.status_code == 200, c_fun.text
        fid = c_fun.json()["project_id"]
        assert client.post(f"/api/panel/{fid}/score").status_code == 400
        assert client.get(f"/api/panel/{fid}/compare?a=A&b=B").status_code == 400
        assert client.post(f"/api/panel/{fid}/followup?variant_id=A").status_code == 400

        # Funnel /run 全部受訪者 Step 0 即棄單（mock LLM），且重複呼叫 /run 不會 500
        runner.ensure_llm_fn = lambda llm_fn=None: (lambda _prompt: neg_sentence)
        run1 = client.post(f"/api/panel/{fid}/run")
        assert run1.status_code == 200, run1.text
        rep1 = run1.json()
        assert rep1["mode"] == "funnel"
        assert rep1["panels_validated"] is False
        assert rep1["variants"]["A"]["final_retention"] == 0.0
        assert rep1["variants"]["A"]["steps"][1]["entered_count"] == 0
        # 再次呼叫 /prompts 與 /run 不得崩潰
        assert client.get(f"/api/panel/{fid}/prompts").json() == []
        run2 = client.post(f"/api/panel/{fid}/run")
        assert run2.status_code == 200, run2.text
        assert client.post(f"/api/panel/{fid}/score").status_code == 200

        # ---- 6. CLI 對抗測試（未跑台詞即 score/report/compare/followup、無效步驟、含 [ 開頭純文字步驟）----
        env = {**os.environ, "PANEL_SESSIONS": tmp_dir}
        cli_py = os.path.join(ROOT, "adapters", "cli.py")

        # 含 '[' 與 '{' 開頭的純文字漏斗檔不可誤判成 JSON 崩潰
        bracket_txt = os.path.join(tmp_dir, "bracket_funnel.txt")
        with open(bracket_txt, "w", encoding="utf-8") as f:
            f.write("[步驟一] 打開頁面 {x}\n{步驟二} 送出表單 </script>\n---\n[方案B-1] 登入\n[方案B-2] 完成\n")
        p_ok = subprocess.run(
            [sys.executable, cli_py, "create", "--topic", "T", "--audience", "A", "--file", bracket_txt, "--profile", "workflow_funnel", "--panel-size", "4"],
            env=env, capture_output=True, text=True, check=True,
        )
        cli_fid = json.loads(p_ok.stdout)["project_id"]

        # 1 步或 7 步 CLI create 應乾淨失敗（returncode != 0，無 Traceback）
        bad_txt = os.path.join(tmp_dir, "bad_funnel.txt")
        with open(bad_txt, "w", encoding="utf-8") as f:
            f.write("只有一步\n")
        p_bad = subprocess.run(
            [sys.executable, cli_py, "create", "--topic", "T", "--audience", "A", "--file", bad_txt, "--profile", "workflow_funnel"],
            env=env, capture_output=True, text=True,
        )
        assert p_bad.returncode != 0 and "Traceback" not in p_bad.stderr

        # 未跑台詞即呼叫 CLI score / report / compare / followup（funnel 與 single）
        for subcmd in (["score", cli_fid], ["report", cli_fid], ["compare", cli_fid, "--a", "A", "--b", "B"], ["followup", cli_fid, "--variant", "A"]):
            res_sub = subprocess.run([sys.executable, cli_py, *subcmd], env=env, capture_output=True, text=True)
            assert res_sub.returncode != 0 and "Traceback" not in res_sub.stderr, (
                f"CLI {subcmd} 異常輸出: rc={res_sub.returncode} stderr={res_sub.stderr}"
            )

        single_txt = os.path.join(tmp_dir, "single.txt")
        with open(single_txt, "w", encoding="utf-8") as f:
            f.write("文案甲 {a}\n文案乙 </script>\n")
        p_sok = subprocess.run(
            [sys.executable, cli_py, "create", "--topic", "T", "--audience", "A", "--file", single_txt, "--profile", "reels_hook", "--panel-size", "4"],
            env=env, capture_output=True, text=True, check=True,
        )
        cli_sid = json.loads(p_sok.stdout)["project_id"]
        for subcmd in (["score", cli_sid], ["report", cli_sid], ["compare", cli_sid, "--a", "A", "--b", "B"], ["followup", cli_sid, "--variant", "A"]):
            res_sub = subprocess.run([sys.executable, cli_py, *subcmd], env=env, capture_output=True, text=True)
            assert res_sub.returncode != 0 and "Traceback" not in res_sub.stderr, (
                f"CLI {subcmd} 異常輸出: rc={res_sub.returncode} stderr={res_sub.stderr}"
            )
    finally:
        runner.ensure_llm_fn = orig_ensure_llm
        if orig_emb_mod is not None:
            sys.modules["adapters.embedding"] = orig_emb_mod
        else:
            sys.modules.pop("adapters.embedding", None)
        store.SESSIONS_DIR = orig_sessions
        shutil.rmtree(tmp_dir, ignore_errors=True)

    print("AUDIT_ADVERSARIAL ok: 全譜系實戰對抗模擬（400/404/空狀態/全放棄/字串注入/重複run/CLI）全數通過")


def main():
    test_inv1_adapters_zero_scoring_and_pmf_shape()
    test_inv2_offer_backward_compatibility_and_mode_guards()
    test_inv3_unvalidated_flags_and_minilm_extremes()
    test_inv4_randomized_funnel_isolation_property()
    test_adversarial_inputs_and_empty_states()
    print("ALL PASS")


if __name__ == "__main__":
    main()
