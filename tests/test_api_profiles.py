"""Subtask 4.2 驗收測試：FastAPI 面向切換（/api/profiles、/api/panel、靜態前端相容性）。"""

import os
import re
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from fastapi.testclient import TestClient  # noqa: E402

from adapters import api, store  # noqa: E402


def _with_temp_sessions(fn):
    tmp_dir = tempfile.mkdtemp(prefix="panel_api_profiles_")
    orig_dir = store.SESSIONS_DIR
    store.SESSIONS_DIR = tmp_dir
    try:
        return fn(TestClient(api.app))
    finally:
        store.SESSIONS_DIR = orig_dir
        shutil.rmtree(tmp_dir, ignore_errors=True)


def test_get_profiles():
    def _run(client: TestClient):
        res = client.get("/api/profiles")
        assert res.status_code == 200, res.text
        data = res.json()
        assert "profiles" in data and isinstance(data["profiles"], list)
        by_name = {p["name"]: p for p in data["profiles"]}
        assert {"offer", "reels_hook", "workflow_funnel"}.issubset(by_name.keys()), by_name

        for p in data["profiles"]:
            assert set(p.keys()) == {"name", "label", "mode", "validated"}, p

        assert by_name["offer"]["mode"] == "single"
        assert by_name["offer"]["validated"] is True
        assert by_name["reels_hook"]["mode"] == "single"
        assert by_name["reels_hook"]["validated"] is False
        assert by_name["workflow_funnel"]["mode"] == "funnel"
        assert by_name["workflow_funnel"]["validated"] is False

    _with_temp_sessions(_run)
    print("TEST1 GET /api/profiles ok")


def test_create_panel_default_and_offer():
    def _run(client: TestClient):
        # 不帶 profile 應預設為 offer，完全向後相容
        res_default = client.post(
            "/api/panel",
            json={
                "topic": "實戰課",
                "audience": "台北上班族",
                "variants": ["方案 A 文案", "方案 B 文案"],
            },
        )
        assert res_default.status_code == 200, res_default.text
        d_default = res_default.json()
        assert d_default["variant_ids"] == ["A", "B"]
        proj_default = store.load(d_default["project_id"])
        assert proj_default["profile"] == "offer"

        # 顯式帶入 profile="offer"
        res_offer = client.post(
            "/api/panel",
            json={
                "topic": "實戰課",
                "audience": "台北上班族",
                "variants": ["方案 A 文案", "方案 B 文案"],
                "context": "台灣實戰課程",
                "profile": "offer",
            },
        )
        assert res_offer.status_code == 200, res_offer.text
        d_offer = res_offer.json()
        assert d_offer["variant_ids"] == ["A", "B"]
        proj_offer = store.load(d_offer["project_id"])
        assert proj_offer["profile"] == "offer"

    _with_temp_sessions(_run)
    print("TEST2 POST /api/panel default & offer ok")


def test_create_panel_reels_hook():
    def _run(client: TestClient):
        res = client.post(
            "/api/panel",
            json={
                "topic": "AI 工作流短影音",
                "audience": "25-35歲上班族",
                "variants": ["你還在手動複製貼上嗎？", "今天教你一個小技巧"],
                "profile": "reels_hook",
            },
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["variant_ids"] == ["A", "B"]
        proj = store.load(data["project_id"])
        assert proj["profile"] == "reels_hook"

        p_res = client.get(f"/api/panel/{data['project_id']}/prompts")
        assert p_res.status_code == 200, p_res.text
        prompts = p_res.json()
        assert len(prompts) == 200
        assert "Reels" in prompts[0]["prompt"] or "前 3 秒" in prompts[0]["prompt"]

    _with_temp_sessions(_run)
    print("TEST3 POST /api/panel reels_hook ok")


def test_create_panel_invalid_profile_returns_400():
    def _run(client: TestClient):
        res = client.post(
            "/api/panel",
            json={
                "topic": "測試主題",
                "audience": "測試受眾",
                "variants": ["文案 A", "文案 B"],
                "profile": "does_not_exist",
            },
        )
        assert res.status_code == 400, f"預期 400，實際 {res.status_code}: {res.text}"
        assert "未知的 profile" in res.json()["detail"]

    _with_temp_sessions(_run)
    print("TEST4 POST /api/panel invalid profile -> 400 ok")


def test_create_panel_workflow_funnel():
    def _run(client: TestClient):
        # 支援換行與箭頭拆步驟
        res = client.post(
            "/api/panel",
            json={
                "topic": "線上報稅流程",
                "audience": "台灣上班族",
                "variants": [
                    "選報稅方式\n確認試算金額\n一鍵送出",
                    "選報稅方式 -> 手動輸入30欄 -> 等待列印",
                ],
                "profile": "workflow_funnel",
            },
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["variant_ids"] == ["A", "B"]
        proj = store.load(data["project_id"])
        assert proj["profile"] == "workflow_funnel"
        assert proj["mode"] == "funnel"
        assert proj["variants"]["A"] == ["選報稅方式", "確認試算金額", "一鍵送出"]
        assert proj["variants"]["B"] == ["選報稅方式", "手動輸入30欄", "等待列印"]

        p_res = client.get(f"/api/panel/{data['project_id']}/prompts")
        assert p_res.status_code == 200, p_res.text
        prompts = p_res.json()
        assert len(prompts) == 200

        # 少於 2 步應回傳清晰 400 錯誤
        bad_res = client.post(
            "/api/panel",
            json={
                "topic": "線上報稅流程",
                "audience": "台灣上班族",
                "variants": ["只有一步的流程"],
                "profile": "workflow_funnel",
            },
        )
        assert bad_res.status_code == 400, bad_res.text
        assert "2–6 個步驟" in bad_res.json()["detail"]

    _with_temp_sessions(_run)
    print("TEST5 POST /api/panel workflow_funnel ok")


def test_static_frontend_profile_ui_and_constitution():
    def _run(client: TestClient):
        res = client.get("/")
        assert res.status_code == 200
        html = res.text
        assert 'id="profile"' in html
        assert 'id="profileHint"' in html
        assert "/api/profiles" in html
        assert "此面向尚未經過真實投放校準" in html
        for forbidden in ("SSR", "PMF", "Top2Box", "Bottom2Box"):
            assert not re.search(rf"\b{forbidden}\b", html, re.I), f"前端違反文案憲法，出現 {forbidden}"

    _with_temp_sessions(_run)
    print("TEST6 static index.html 面向選單與文案憲法檢查 ok")


if __name__ == "__main__":
    test_get_profiles()
    test_create_panel_default_and_offer()
    test_create_panel_reels_hook()
    test_create_panel_invalid_profile_returns_400()
    test_create_panel_workflow_funnel()
    test_static_frontend_profile_ui_and_constitution()
    print("ALL PASS")
