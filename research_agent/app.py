from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
from threading import Thread
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .agent import ResearchAgent

ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = ROOT / "public"
MAX_SEEDS = 10

app = FastAPI(title="Fieldnotes Custom Research Agent")
logger = logging.getLogger(__name__)


class ResearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2_000)
    seed_urls: list[str] = Field(default_factory=list, max_length=MAX_SEEDS)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
        "style-src 'self'; script-src 'self'; base-uri 'none'; frame-ancestors 'none'"
    )
    return response


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "openai_configured": bool(os.getenv("OPENAI_API_KEY")),
        "openalex_api_key_configured": bool(os.getenv("OPENALEX_API_KEY")),
        "discovery": "OpenAlex scholarly index + user-seeded same-site crawling",
    }


@app.post("/api/research")
async def research(request: ResearchRequest):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Enter a research question.")

    events: queue.Queue[dict | None] = queue.Queue()

    def progress(event: dict) -> None:
        events.put({"type": "progress", **event})

    def run_agent() -> None:
        try:
            agent = ResearchAgent()
            result = agent.run(question, request.seed_urls, progress)
            events.put({"type": "result", **result})
        except Exception as error:
            logger.exception("Research request failed")
            events.put({"type": "error", "error": str(error) or "Research failed."})
        finally:
            events.put(None)

    async def stream_events():
        worker = Thread(target=run_agent, daemon=True)
        worker.start()
        while True:
            try:
                event = await asyncio.to_thread(events.get, True, 15)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if event is None:
                break
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        stream_events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@app.get("/")
async def index():
    return FileResponse(PUBLIC_DIR / "index.html")


app.mount("/", StaticFiles(directory=PUBLIC_DIR), name="public")
