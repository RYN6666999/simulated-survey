"""api.py — HTML 前端走這裡（/api/*）；/mcp 給 agent。零計分公式。"""

import sys

sys.path.insert(0, __file__.rsplit("/", 2)[0])

from fastapi import FastAPI, HTTPException  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from panel_core import panel as P  # noqa: E402
from adapters import runner, store  # noqa: E402

app = FastAPI(title="panel_core API")


class CreateBody(BaseModel):
    topic: str
    audience: str
    variants: list[str]


@app.post("/api/panel")
def create(body: CreateBody):
    try:
        project = P.create(body.topic, body.audience, body.variants)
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
