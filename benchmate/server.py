"""uvicorn benchmate.server:app"""
import json
import time
from collections import defaultdict, deque

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from benchmate.agents import Assistant
from benchmate.tools import ROOT

app = FastAPI(title="BenchMate")
bot = Assistant()
recent = defaultdict(deque)
PER_MINUTE = 20


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    last_run: int | None = Field(None, ge=1)


@app.post("/api/ask")
def ask(question: Question, request: Request):
    """Streams one JSON event per line."""
    calls, now = recent[request.client.host], time.monotonic()
    while calls and now - calls[0] > 60:
        calls.popleft()
    if len(calls) >= PER_MINUTE:
        raise HTTPException(429, "Too many questions. Try again in a minute.")
    calls.append(now)
    return StreamingResponse((json.dumps(e, ensure_ascii=False) + "\n" for e in bot.ask(question.text, question.last_run)), media_type="application/x-ndjson")


@app.get("/api/runs/{run_id}")
def run(run_id: int):
    samples = bot.tools.samples(run_id)
    if not samples:
        raise HTTPException(404, "No such run")
    return samples


@app.get("/api/status")
def status():
    return {"model": bot.model if bot.key else None}


app.mount("/", StaticFiles(directory=ROOT / "web", html=True))
