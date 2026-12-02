"""api.py — HTML 前端走這裡（/api/*）；/mcp 給 agent。零計分公式。"""

import os
import sys

sys.path.insert(0, __file__.rsplit("/", 2)[0])

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from panel_core import panel as P  # noqa: E402
from adapters import runner, store  # noqa: E402

app = FastAPI(title="panel_core API")
_INDEX_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "index.html")


@app.get("/")
def home():
    return FileResponse(_INDEX_HTML)


class CreateBody(BaseModel):
    topic: str
    audience: str
    variants: list[str]
    context: str = ""


@app.post("/api/panel")
def create(body: CreateBody):
    try:
        project = P.create(body.topic, body.audience, body.variants, context=body.context)
    except ValueError as e:
        raise HTTPException(400, str(e))
    pid = store.new_id()
    store.save(pid, project)
    return {"project_id": pid, "variant_ids": list(project["variants"])}


@app.get("/api/panel/{pid}/prompts")
def prompts(pid: str):
    project = store.load_or_404(pid)
    return runner.run_prompts(project)


class IngestBody(BaseModel):
    utterances: dict[str, list[str]]  # variant_id -> 台詞列表


@app.post("/api/panel/{pid}/ingest")
def ingest(pid: str, body: IngestBody):
    project = store.load_or_404(pid)
    for vid, utts in body.utterances.items():
        try:
            P.ingest(project, vid, utts)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, f"{vid}: {e}")
    store.save(pid, project)
    return {"ok": True}


@app.post("/api/panel/{pid}/run")
def run_and_score(pid: str):
    project = store.load_or_404(pid)
    try:
        runner.run_auto(project)
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    from adapters.embedding import get_embed_fn
    result = P.score(project, get_embed_fn())
    store.save(pid, project)
    rep = runner.build_report(pid, project, result)
    rep.pop("backend_health", None)
    return rep


@app.post("/api/panel/{pid}/score")
def score(pid: str):
    project = store.load_or_404(pid)
    if not project["utterances"]:
        raise HTTPException(400, "先 ingest 台詞")
    from adapters.embedding import get_embed_fn
    result = P.score(project, get_embed_fn())
    store.save(pid, project)
    return runner.build_report(pid, project, result)


@app.get("/api/panel/{pid}/compare")
def compare(pid: str, a: str, b: str):
    project = store.load_or_404(pid)
    from adapters.embedding import get_embed_fn
    result = P.score(project, get_embed_fn())
    return P.compare(result, a, b)


@app.post("/api/panel/{pid}/followup")
def followup(pid: str, variant_id: str, limit: int = 5):
    project = store.load_or_404(pid)
    from adapters.embedding import get_embed_fn
    result = P.score(project, get_embed_fn())
    return runner.run_followups(project, result, variant_id, limit=limit)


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
