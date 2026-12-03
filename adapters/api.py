"""api.py — HTML 前端走這裡（/api/*）；/mcp 給 agent。零計分公式。"""

import os
import re
import sys

sys.path.insert(0, __file__.rsplit("/", 2)[0])

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from panel_core import (  # noqa: E402
    funnel as F,
    panel as P,
    profile_reels,  # noqa: F401
    profile_workflow,  # noqa: F401
    profiles,
)
from adapters import runner, store  # noqa: E402

app = FastAPI(title="panel_core API")
_INDEX_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "index.html")


@app.get("/")
def home():
    return FileResponse(_INDEX_HTML)


@app.get("/api/profiles")
def get_profiles():
    return {"profiles": profiles.list_profiles()}


class CreateBody(BaseModel):
    topic: str
    audience: str
    variants: list[str] | list[list[str]] | dict[str, list[str]]
    context: str = ""
    profile: str = "offer"


def _parse_funnel_variants(
    variants: list[str] | list[list[str]] | dict[str, list[str]],
) -> list[list[str]] | dict[str, list[str]]:
    if isinstance(variants, dict):
        return variants
    parsed: list[list[str]] = []
    for idx, item in enumerate(variants):
        if isinstance(item, (list, tuple)):
            steps = [str(s).strip() for s in item if str(s).strip()]
        elif isinstance(item, str):
            steps = [s.strip() for s in re.split(r"[\r\n]+|->|→", item) if s.strip()]
        else:
            raise ValueError(f"第 {idx + 1} 個方案格式不正確，請提供步驟清單或以換行／箭頭分隔步驟")
        if len(steps) < 2 or len(steps) > 6:
            raise ValueError(
                f"多步驟漏斗模式第 {idx + 1} 個方案需包含 2–6 個步驟（目前為 {len(steps)} 步），"
                "請用換行或「->」「→」分隔各步驟"
            )
        parsed.append(steps)
    return parsed


@app.post("/api/panel")
def create(body: CreateBody):
    try:
        prof = profiles.get_profile(body.profile)
        if prof.mode == "funnel" or body.profile == "workflow_funnel":
            variants_steps = _parse_funnel_variants(body.variants)
            project = F.create_funnel(
                body.topic,
                body.audience,
                variants_steps,
                context=body.context,
                profile=body.profile,
            )
        else:
            if not isinstance(body.variants, list) or not all(isinstance(v, str) for v in body.variants):
                raise ValueError("單步評估模式僅支援文字文案列表（list[str]）")
            project = P.create(
                body.topic,
                body.audience,
                body.variants,
                context=body.context,
                profile=body.profile,
            )
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    pid = store.new_id()
    store.save(pid, project)
    return {
        "project_id": pid,
        "variant_ids": list(project["variants"]),
        "profile": body.profile,
        "mode": prof.mode,
    }


def _load_project(pid: str) -> dict:
    try:
        return store.load_or_404(pid)
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.get("/api/panel/{pid}/prompts")
def prompts(pid: str):
    project = _load_project(pid)
    return runner.run_prompts(project)


class IngestBody(BaseModel):
    utterances: dict[str, list[str]]  # variant_id -> 台詞列表


@app.post("/api/panel/{pid}/ingest")
def ingest(pid: str, body: IngestBody):
    project = _load_project(pid)
    if runner.is_funnel_project(project):
        raise HTTPException(400, "多步驟漏斗專案請使用 /run 或由 panel_core.funnel 分步寫入")
    for vid, utts in body.utterances.items():
        try:
            P.ingest(project, vid, utts)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, f"{vid}: {e}")
    store.save(pid, project)
    return {"ok": True}


@app.post("/api/panel/{pid}/run")
def run_and_score(pid: str):
    project = _load_project(pid)
    if runner.is_funnel_project(project):
        try:
            rep = runner.run_auto(project)
            rep["mode"] = "funnel"
        except RuntimeError as e:
            raise HTTPException(502, str(e))
        except (ValueError, KeyError) as e:
            raise HTTPException(400, str(e))
        store.save(pid, project)
        return rep
    try:
        runner.run_auto(project)
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    from adapters.embedding import get_embed_fn
    try:
        result = P.score(project, get_embed_fn())
    except (ValueError, KeyError) as e:
        raise HTTPException(400, str(e))
    store.save(pid, project)
    rep = runner.build_report(pid, project, result)
    rep.pop("backend_health", None)
    return rep


@app.post("/api/panel/{pid}/score")
def score(pid: str):
    project = _load_project(pid)
    if runner.is_funnel_project(project):
        has_steps = any(bool(v) for v in (project.get("step_results") or {}).values())
        if not has_steps:
            raise HTTPException(400, "多步驟漏斗尚未有步驟評分資料")
        rep = F.summarize_funnel(project)
        rep["mode"] = "funnel"
        return rep
    if not project.get("utterances"):
        raise HTTPException(400, "先 ingest 台詞")
    from adapters.embedding import get_embed_fn
    try:
        result = P.score(project, get_embed_fn())
    except (ValueError, KeyError) as e:
        raise HTTPException(400, str(e))
    store.save(pid, project)
    return runner.build_report(pid, project, result)


@app.get("/api/panel/{pid}/compare")
def compare(pid: str, a: str, b: str):
    project = _load_project(pid)
    if runner.is_funnel_project(project):
        raise HTTPException(400, "多步驟漏斗專案請查看 /score 的相對排名與每步留存比較")
    if not project.get("utterances"):
        raise HTTPException(400, "先 ingest 台詞")
    from adapters.embedding import get_embed_fn
    try:
        result = P.score(project, get_embed_fn())
        return P.compare(result, a, b)
    except (KeyError, ValueError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/panel/{pid}/followup")
def followup(pid: str, variant_id: str, limit: int = 5):
    project = _load_project(pid)
    if runner.is_funnel_project(project):
        raise HTTPException(400, "多步驟漏斗報告已列出各步驟流失原因與代表原話")
    if not project.get("utterances"):
        raise HTTPException(400, "先 ingest 台詞")
    from adapters.embedding import get_embed_fn
    try:
        result = P.score(project, get_embed_fn())
        return runner.run_followups(project, result, variant_id, limit=limit)
    except (KeyError, ValueError) as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))


class FetchBody(BaseModel):
    url: str
    limit: int = 20


@app.post("/api/fetch")
def fetch_social(body: FetchBody):
    from adapters.social_fetch import fetch_url
    try:
        items = fetch_url(body.url, limit=body.limit)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    return {"count": len(items), "items": items}
