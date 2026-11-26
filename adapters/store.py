"""專案狀態存取 — adapters 共用。panel_core 是純邏輯，存檔是 adapter 的事。"""

import json
import os

SESSIONS_DIR = os.environ.get("PANEL_SESSIONS", os.path.join(os.path.dirname(__file__), "..", "sessions"))


def new_id() -> str:
    import uuid
    return uuid.uuid4().hex[:8]


def load_or_404(pid: str):
    try:
        return load(pid)
    except FileNotFoundError as e:
        raise KeyError(f"project {pid} 不存在") from e


def _path(project_id: str):
    os.makedirs(SESSIONS_DIR, exist_ok=True)
    safe = "".join(c for c in project_id if c.isalnum() or c in "-_")
    return os.path.join(SESSIONS_DIR, f"{safe}.json")


def save(project_id: str, project: dict):
    with open(_path(project_id), "w", encoding="utf-8") as f:
        json.dump(project, f, ensure_ascii=False)


def load(project_id: str) -> dict:
    with open(_path(project_id), encoding="utf-8") as f:
        return json.load(f)
