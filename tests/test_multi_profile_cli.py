"""多面向 CLI 與 Runner 整合測試（offer / reels_hook / workflow_funnel）。

驗證項目：
1. panel_core.profiles 開箱自動載入 offer、reels_hook、workflow_funnel（無循環匯入）。
2. cli.py create 預設 --profile=offer（INV-2）、--profile reels_hook、--profile workflow_funnel（支援 --- 分隔與 JSON 檔）。
3. cli.py run --mode prompts 在 reels_hook 與 workflow_funnel 皆正確產出對應面向提示詞。
4. runner.run_funnel_auto 搭配 mock LLM + 真實 get_embed_fn()，驗證 Early Drop-off 確實減少 LLM 呼叫次數，並通過 cli.py score / report 輸出。
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from adapters import runner, store  # noqa: E402
from adapters.embedding import get_embed_fn  # noqa: E402
from panel_core import funnel as F  # noqa: E402
from panel_core.profiles import get_profile, list_profiles  # noqa: E402


def _run_cli(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
    cmd = [sys.executable, os.path.join(ROOT, "adapters", "cli.py"), *args]
    res = subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)
    return res


def test_profiles_autoload():
    names = {p["name"] for p in list_profiles()}
    assert {"offer", "reels_hook", "workflow_funnel"}.issubset(names), f"缺少內建 profile: {names}"
    assert get_profile().name == "offer"
    assert get_profile("reels_hook").mode == "single"
    assert get_profile("workflow_funnel").mode == "funnel"
    print("TEST1 profiles 開箱自動載入 ok")


def test_cli_create_and_prompts():
    tmp_dir = tempfile.mkdtemp(prefix="panel_multi_cli_")
    sessions_dir = os.path.join(tmp_dir, "sessions")
    env = {**os.environ, "PANEL_SESSIONS": sessions_dir}
    try:
        # 1) 不傳 --profile 預設為 offer（INV-2）
        offer_file = os.path.join(tmp_dir, "offer.txt")
        with open(offer_file, "w", encoding="utf-8") as f:
            f.write("7天免費試用，無效全額退費\n限時報名折500元\n")
        res_offer = _run_cli(
            ["create", "--topic", "線上課程", "--audience", "上班族", "--file", offer_file],
            env,
        )
        d_offer = json.loads(res_offer.stdout)
        assert d_offer["profile"] == "offer"
        assert d_offer["variants"] == ["A", "B"]

        # 2) --profile reels_hook
        reels_file = os.path.join(tmp_dir, "reels.txt")
        with open(reels_file, "w", encoding="utf-8") as f:
            f.write("每天久坐8小時的人注意了\n你還在花冤枉錢買保健品嗎\n")
        res_reels = _run_cli(
            [
                "create",
                "--topic", "肩頸伸展",
                "--audience", "久坐上班族",
                "--file", reels_file,
                "--profile", "reels_hook",
            ],
            env,
        )
        d_reels = json.loads(res_reels.stdout)
        assert d_reels["profile"] == "reels_hook"
        assert d_reels["mode"] == "single"

        reels_prompts_out = os.path.join(tmp_dir, "reels_prompts.json")
        _run_cli(["run", d_reels["project_id"], "--mode", "prompts", "--out", reels_prompts_out], env)
        with open(reels_prompts_out, encoding="utf-8") as f:
            reels_prompts = json.load(f)
        assert len(reels_prompts) == 200
        assert "IG Reels / TikTok" in reels_prompts[0]["prompt"]
        assert "前 3 秒" in reels_prompts[0]["prompt"]

        # 3) --profile workflow_funnel（--- 分隔純文字檔）
        funnel_txt = os.path.join(tmp_dir, "funnel.txt")
        with open(funnel_txt, "w", encoding="utf-8") as f:
            f.write(
                "開啟App點註冊\n輸入手機收簡訊\n設定密碼完成\n"
                "---\n"
                "開啟App點註冊\n上傳雙證件與財力證明\n等待三日人工審核\n"
            )
        res_ftxt = _run_cli(
            [
                "create",
                "--topic", "會員開戶",
                "--audience", "一般用戶",
                "--file", funnel_txt,
                "--profile", "workflow_funnel",
                "--panel-size", "6",
            ],
            env,
        )
        d_ftxt = json.loads(res_ftxt.stdout)
        assert d_ftxt["profile"] == "workflow_funnel"
        assert d_ftxt["mode"] == "funnel"
        assert d_ftxt["variants"] == ["A", "B"]

        funnel_prompts_out = os.path.join(tmp_dir, "funnel_prompts.json")
        _run_cli(["run", d_ftxt["project_id"], "--mode", "prompts", "--out", funnel_prompts_out], env)
        with open(funnel_prompts_out, encoding="utf-8") as f:
            funnel_prompts = json.load(f)
        # 2 方案 × 6 人，先出第 1 步（step=1）共 12 筆
        assert len(funnel_prompts) == 12
        assert all(p["step"] == 1 for p in funnel_prompts)

        # 4) --profile workflow_funnel（JSON 檔）
        funnel_json = os.path.join(tmp_dir, "funnel.json")
        with open(funnel_json, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "Fast": ["一鍵授權登入", "直接開始使用"],
                    "Legacy": ["填寫20格表單", "信箱驗證", "電話複核"],
                },
                f,
                ensure_ascii=False,
            )
        res_fjson = _run_cli(
            [
                "create",
                "--topic", "註冊流程",
                "--audience", "新用戶",
                "--file", funnel_json,
                "--profile", "workflow_funnel",
                "--panel-size", "4",
            ],
            env,
        )
        d_fjson = json.loads(res_fjson.stdout)
        assert d_fjson["variants"] == ["Fast", "Legacy"]
        print("TEST2 CLI create（offer / reels_hook / workflow_funnel txt+json）與 prompts ok")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def test_run_funnel_auto_early_dropoff_and_cli_report():
    tmp_dir = tempfile.mkdtemp(prefix="panel_funnel_auto_")
    old_sessions = store.SESSIONS_DIR
    store.SESSIONS_DIR = tmp_dir
    env = {**os.environ, "PANEL_SESSIONS": tmp_dir}
    try:
        embed_fn = get_embed_fn()
        proj = F.create_funnel(
            topic="線上開戶流程",
            audience="上班族",
            variants_steps={
                "A": ["選開戶方案", "刷臉快速驗證", "一鍵送出完成"],
                "B": ["選開戶方案", "手動輸入30欄繁瑣憑證", "等待人工回電"],
            },
            panel_size=6,
            context="午休用手機操作",
        )
        pid = "funnel_auto_01"
        store.save(pid, proj)

        call_log: list[tuple[str, str]] = []
        progress_events: list[tuple[int, int]] = []

        smooth = "流程超順暢又清楚，點兩下就秒速填完過關，我立刻繼續往下一步完成！"
        quit_msg = "步驟超級麻煩又看無在寫什麼，氣到失去耐心，我直接關掉網頁放棄不辦了！"

        def mock_llm(prompt: str) -> str:
            if "手動輸入30欄繁瑣憑證" in prompt:
                # 模擬僅受訪者004、005願意硬撐，000–003 在第 2 步棄單
                if "受訪者004" in prompt or "受訪者005" in prompt:
                    call_log.append(("B_S2_pass", "pass"))
                    return smooth
                call_log.append(("B_S2_drop", "drop"))
                return quit_msg
            call_log.append(("other", "pass"))
            return smooth

        summary = runner.run_funnel_auto(
            proj,
            embed_fn,
            llm_fn=mock_llm,
            workers=1,
            progress=lambda d, n: progress_events.append((d, n)),
        )
        store.save(pid, proj)

        # 無 Early Drop-off 時：2 方案 × 6 人 × 3 步 = 36 次 LLM 呼叫
        # 4 人於 B 第 2 步棄單後，B 第 3 步僅呼叫 2 次，總計 18 + (6 + 6 + 2) = 32 次
        assert len(call_log) < 36, f"預期 Early Drop-off 減少呼叫次數，實得 {len(call_log)}"
        assert len(call_log) == 32, f"預期精確 32 次呼叫（省下 4 次），實得 {len(call_log)}"
        assert progress_events, "progress callback 應被觸發"

        va = summary["variants"]["A"]
        vb = summary["variants"]["B"]
        assert va["step_drop_counts"] == [0, 0, 0]
        assert va["final_retention"] == 1.0
        assert vb["step_drop_counts"] == [0, 4, 0]
        assert vb["final_retention"] == 2 / 6
        assert vb["bottleneck_step"] == 2
        assert summary["ranking"][0]["variant_id"] == "A"
        assert summary["panels_validated"] is False

        # 驗證 cli.py score 與 cli.py report 自動辨識 funnel 模式
        res_score = _run_cli(["score", pid], env)
        assert "第 A 方案" in res_score.stdout and "第 B 方案" in res_score.stdout

        res_rep = _run_cli(["report", pid], env)
        rep = json.loads(res_rep.stdout)
        assert rep["profile"] == "workflow_funnel"
        assert rep["panels_validated"] is False
        assert rep["ranking"][0]["variant_id"] == "A"
        assert rep["variants"]["B"]["step_drop_counts"] == [0, 4, 0]
        print(
            f"TEST3 run_funnel_auto Early Drop-off ok: LLM calls={len(call_log)}/36 | "
            f"B_drops={vb['step_drop_counts']} | winner={rep['ranking'][0]['variant_id']}"
        )
    finally:
        store.SESSIONS_DIR = old_sessions
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main():
    test_profiles_autoload()
    test_cli_create_and_prompts()
    test_run_funnel_auto_early_dropoff_and_cli_report()
    print("ALL PASS")


if __name__ == "__main__":
    main()
