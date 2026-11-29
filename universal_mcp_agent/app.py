"""HTTP dashboard and authenticated worker API for other AIs."""

from __future__ import annotations

import os

import json
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import KNOWN_MODELS, dashboard_token
from .runtime import Runtime, build_runtime

STATIC_DIR = Path(__file__).resolve().parent / "static"

runtime: Runtime | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global runtime
    runtime = await build_runtime()
    try:
        yield
    finally:
        await runtime.close()
        runtime = None


app = FastAPI(title="Universal MCP Agent", lifespan=lifespan)
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def get_runtime() -> Runtime:
    if runtime is None:
        raise HTTPException(503, "agent is starting")
    return runtime


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    kind, _, token = authorization.partition(" ")
    if kind.lower() == "bearer" and token:
        return token.strip()
    return None


def require_dashboard(
    request: Request,
    authorization: str | None = Header(default=None),
    x_dashboard_token: str | None = Header(default=None, alias="X-Dashboard-Token"),
    token: str | None = Query(default=None),
) -> str:
    expected = dashboard_token()
    if not expected:
        raise HTTPException(500, "DASHBOARD_TOKEN is not set")
    cookie = request.cookies.get("dashboard_token")
    provided = x_dashboard_token or token or cookie or _bearer(authorization)
    if provided != expected:
        raise HTTPException(401, "dashboard login required")
    return "owner"


def require_controller(
    authorization: str | None = Header(default=None),
    rt: Runtime = Depends(get_runtime),
) -> str:
    label = rt.auth.authenticate(_bearer(authorization))
    if not label:
        raise HTTPException(401, "invalid or revoked API key")
    return label


class ChatBody(BaseModel):
    message: str = Field(min_length=1)
    model: str | None = None


class ModelBody(BaseModel):
    model: str = Field(min_length=1)


class CommandBody(BaseModel):
    prompt: str = Field(min_length=1)
    model: str | None = None


class ResolveBody(BaseModel):
    note: str = ""


def _job_payload(job: Any) -> dict[str, Any]:
    return {
        "id": job.id,
        "status": job.status,
        "reply": job.final_text,
        "model": job.model,
        "source": job.source,
        "approval_ids": job.approval_ids,
        "error": job.error,
    }


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    page = STATIC_DIR / "index.html"
    return HTMLResponse(page.read_text(encoding="utf-8"))


@app.post("/api/login")
async def login(body: dict[str, str]) -> JSONResponse:
    expected = dashboard_token()
    if not expected or body.get("token") != expected:
        raise HTTPException(401, "wrong dashboard token")
    response = JSONResponse({"ok": True})
    response.set_cookie(
        "dashboard_token",
        expected,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )
    return response


@app.get("/api/status")
async def api_status(_: str = Depends(require_dashboard), rt: Runtime = Depends(get_runtime)) -> dict:
    failed = rt.mcp_host.failed if rt.mcp_host is not None else {}
    tool_count = len(rt.agent.router.openai_tools())
    return {
        "model": rt.agent.model,
        "models": _model_list(rt.agent.model),
        "browser_paused": rt.agent.browser_paused,
        "pending_approvals": len(rt.agent.gate.pending()),
        "tools": tool_count,
        "mcp_failed": failed,
        "controllers": rt.auth.status(),
        "outbox": len(rt.outbox.list_items()),
        "notices": rt.notifier.status(),
        "vault": rt.vault.status(),
        "drives": rt.drives.list_drives(),
        "gmail": rt.gmail.status(),
        "pages": rt.pages.status(),
        "watchlist": len(rt.watchlist.list_items()),
        "live_chat": rt.live_chat.status(),
        "phone": rt.phone.status(),
        "kraken": rt.kraken.status(),
        "jobs_saved": len(rt.jobs.list_items()),
        "ssdi_notice": ("Money this agent helps you earn can count as income. "
            "If you receive SSDI or other disability benefits, talk to your benefits helper "
            "before you accept a paid job or the first payment lands."),
    }


@app.post("/api/chat")
async def api_chat(
    body: ChatBody,
    _: str = Depends(require_dashboard),
    rt: Runtime = Depends(get_runtime),
) -> dict:
    job = await rt.agent.run(body.message, source="dashboard", model=body.model)
    return _job_payload(job)


@app.post("/api/model")
async def api_model(
    body: ModelBody,
    _: str = Depends(require_dashboard),
    rt: Runtime = Depends(get_runtime),
) -> dict:
    rt.agent.set_model(body.model)
    return {"model": rt.agent.model}


@app.get("/api/events")
async def api_events(_: str = Depends(require_dashboard), rt: Runtime = Depends(get_runtime)):
    queue = rt.events.subscribe()

    async def stream():
        try:
            for event in rt.events.history():
                yield _sse(event)
            while True:
                event = await queue.get()
                yield _sse(event)
        finally:
            rt.events.unsubscribe(queue)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/api/approvals")
async def api_approvals(_: str = Depends(require_dashboard), rt: Runtime = Depends(get_runtime)) -> dict:
    items = [asdict(item) for item in rt.agent.gate.list_all()]
    items.sort(key=lambda row: row.get("created_at") or "", reverse=True)
    return {"approvals": items}


@app.post("/api/approvals/{approval_id}/approve")
async def api_approve(
    approval_id: str,
    body: ResolveBody | None = None,
    _: str = Depends(require_dashboard),
    rt: Runtime = Depends(get_runtime),
) -> dict:
    try:
        job = await rt.agent.apply_approval(approval_id, "approved", (body.note if body else ""))
    except KeyError:
        raise HTTPException(404, "unknown approval") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"ok": True, "job": _job_payload(job) if job else None}


@app.post("/api/approvals/{approval_id}/deny")
async def api_deny(
    approval_id: str,
    body: ResolveBody | None = None,
    _: str = Depends(require_dashboard),
    rt: Runtime = Depends(get_runtime),
) -> dict:
    try:
        job = await rt.agent.apply_approval(approval_id, "denied", (body.note if body else ""))
    except KeyError:
        raise HTTPException(404, "unknown approval") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"ok": True, "job": _job_payload(job) if job else None}


@app.post("/api/browser/takeover")
async def api_takeover(_: str = Depends(require_dashboard), rt: Runtime = Depends(get_runtime)) -> dict:
    rt.agent.take_over_browser()
    return {"browser_paused": True}


@app.post("/api/browser/release")
async def api_release(_: str = Depends(require_dashboard), rt: Runtime = Depends(get_runtime)) -> dict:
    rt.agent.release_browser()
    return {"browser_paused": False}


@app.get("/api/outbox")
async def api_outbox(_: str = Depends(require_dashboard), rt: Runtime = Depends(get_runtime)) -> dict:
    return {"items": rt.outbox.list_items()}


@app.get("/api/outbox/{filename}")
async def api_outbox_file(
    filename: str,
    _: str = Depends(require_dashboard),
    rt: Runtime = Depends(get_runtime),
) -> FileResponse:
    try:
        path = rt.outbox.get(filename)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "file not found") from None
    return FileResponse(path, filename=path.name)


@app.get("/api/conversations")
async def api_conversations(_: str = Depends(require_dashboard), rt: Runtime = Depends(get_runtime)) -> dict:
    return {"conversations": rt.conversations.store.list_all()}


@app.get("/api/conversations/{conv_id}")
async def api_conversation(conv_id: str, _: str = Depends(require_dashboard), rt: Runtime = Depends(get_runtime)) -> dict:
    try:
        return {"id": conv_id, "log": rt.conversations.store.read(conv_id), "text": rt.conversations.format(conv_id)}
    except FileNotFoundError:
        raise HTTPException(404, "unknown conversation") from None


class UnlockBody(BaseModel):
    passphrase: str = Field(min_length=1)


@app.post("/api/vault/unlock")
async def api_vault_unlock(
    body: UnlockBody,
    _: str = Depends(require_dashboard),
    rt: Runtime = Depends(get_runtime),
) -> dict:
    message = rt.vault.unlock(body.passphrase)
    if message.startswith("ERROR"):
        raise HTTPException(400, message)
    return {"ok": True, "vault": rt.vault.status()}


@app.get("/api/drives")
async def api_drives(_: str = Depends(require_dashboard), rt: Runtime = Depends(get_runtime)) -> dict:
    return {"drives": rt.drives.list_drives()}


@app.get("/api/printers")
async def api_printers(_: str = Depends(require_dashboard), rt: Runtime = Depends(get_runtime)) -> dict:
    return {"printers": rt.printer.list_printers()}


@app.get("/api/browsers")
async def api_browsers(_: str = Depends(require_dashboard), rt: Runtime = Depends(get_runtime)) -> dict:
    return {"browsers": rt.browsers.status()}


@app.post("/api/routine")
async def api_routine(
    request: Request,
    authorization: str | None = Header(default=None),
    rt: Runtime = Depends(get_runtime),
) -> dict:
    expected = os.getenv("ROUTINE_WEBHOOK_TOKEN", "").strip() or dashboard_token()
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    if not expected or token != expected:
        raise HTTPException(401, "routine token required")
    body = {}
    try:
        body = await request.json()
    except Exception:
        body = {}
    task = (body or {}).get("task") or "morning"
    notes = []
    if task in {"auto", "watch", "all"}:
        notes.append(rt.watchlist.check_all())
    if task in {"auto", "morning", "all"}:
        notes.append(rt.morning.write_to_outbox())
    if task in {"auto", "trends", "all"}:
        notes.append(rt.trends.daily())
    return {"ok": True, "task": task, "report": "\n\n".join(notes)}


@app.get("/live", response_class=HTMLResponse)
async def live_page() -> HTMLResponse:
    page = STATIC_DIR / "live.html"
    if not page.is_file():
        return HTMLResponse("Live chat page is missing.", status_code=404)
    return HTMLResponse(page.read_text(encoding="utf-8"))


class LiveMessageBody(BaseModel):
    text: str = Field(min_length=1)
    author: str = "guest"
    token: str = ""


def _live_token_ok(request: Request, token: str | None) -> bool:
    rt = get_runtime()
    expected = rt.live_chat.token
    if not expected:
        return False
    provided = token or request.query_params.get("token") or request.cookies.get("live_chat_token") or _bearer(request.headers.get("authorization"))
    return provided == expected


@app.get("/api/live/messages")
async def live_messages(request: Request, token: str | None = Query(default=None), rt: Runtime = Depends(get_runtime)) -> dict:
    if not rt.live_chat.enabled():
        raise HTTPException(404, "live chat is off")
    if not _live_token_ok(request, token):
        raise HTTPException(401, "live chat token required")
    return {"messages": rt.live_chat.messages()}


@app.post("/api/live/messages")
async def live_post(body: LiveMessageBody, request: Request, rt: Runtime = Depends(get_runtime)) -> dict:
    if not rt.live_chat.enabled():
        raise HTTPException(404, "live chat is off")
    if not _live_token_ok(request, body.token):
        raise HTTPException(401, "live chat token required")
    row = rt.live_chat.add(body.author, body.text)
    return row


@app.get("/health")
async def health() -> dict:
    return {"ok": True}


@app.post("/v1/command")
async def worker_command(
    body: CommandBody,
    source: str = Depends(require_controller),
    rt: Runtime = Depends(get_runtime),
) -> dict:
    job = await rt.agent.run(body.prompt, source=source, model=body.model)
    payload = _job_payload(job)
    payload["outbox"] = rt.outbox.list_items()
    return payload


@app.get("/v1/jobs/{job_id}")
async def worker_job(
    job_id: str,
    _source: str = Depends(require_controller),
    rt: Runtime = Depends(get_runtime),
) -> dict:
    job = rt.agent.jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "unknown job")
    return _job_payload(job)


@app.get("/v1/outbox")
async def worker_outbox(
    _source: str = Depends(require_controller),
    rt: Runtime = Depends(get_runtime),
) -> dict:
    return {"items": rt.outbox.list_items()}


@app.get("/v1/status")
async def worker_status(
    source: str = Depends(require_controller),
    rt: Runtime = Depends(get_runtime),
) -> dict:
    return {
        "controller": source,
        "model": rt.agent.model,
        "browser_paused": rt.agent.browser_paused,
        "pending_approvals": len(rt.agent.gate.pending()),
        "controllers": rt.auth.status(),
    }


class RevokeBody(BaseModel):
    key: str = Field(min_length=1)


@app.post("/api/keys/revoke")
async def api_revoke(
    body: RevokeBody,
    _: str = Depends(require_dashboard),
    rt: Runtime = Depends(get_runtime),
) -> dict:
    rt.auth.revoke(body.key)
    return {"ok": True, "controllers": rt.auth.status()}


def _model_list(current: str) -> list[str]:
    models = list(KNOWN_MODELS)
    if current not in models:
        models.insert(0, current)
    return models


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, default=str)}\n\n"
