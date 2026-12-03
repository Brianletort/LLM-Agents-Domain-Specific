"""Control room. It renders server state. It does not invent a status."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from fastapi import FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from atlas_lab.identity.tokens import AUD_SERVICES, TokenRejected, decode_token, require_scope
from atlas_lab.reporting import show_task
from atlas_lab.services.access import lookup_workspace
from atlas_lab.runtime.loop import advance, confirm_task
from atlas_lab.seed import ensure_seeded, state_dir
from atlas_lab.services.ledger import list_receipts, service_db
from atlas_lab.settings import Settings
from atlas_lab.state import db as state
from atlas_lab.checkpoints import load_checkpoint
from atlas_lab.util import redact

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
COOKIE = "atlas_lab_session"
app = FastAPI(title="Atlas Domain Workforce Lab")
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")


def _settings() -> Settings:
    return Settings.from_env()


def _checkpoint_id() -> str:
    return os.environ.get("ATLAS_CHECKPOINT", "m1c1")


def _session_token(settings: Settings) -> str:
    path = settings.state_root / "session.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(secrets.token_hex(16), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def _guard(request: Request, settings: Settings) -> None:
    if request.cookies.get(COOKIE) != _session_token(settings):
        raise HTTPException(status_code=403, detail="supervisor cookie missing")


@app.get("/api/workspaces")
def api_workspaces(alias: str, authorization: str = Header("")):
    settings = _settings()
    token = authorization.removeprefix("Bearer ").strip()
    try:
        claims = decode_token(settings.state_root, token, audience=AUD_SERVICES)
        require_scope(claims, "workspace:read")
    except TokenRejected as exc:
        return JSONResponse({"error": "invalid_token", "reason": exc.reason}, status_code=401)
    checkpoint = load_checkpoint(_checkpoint_id())
    ensure_seeded(settings, checkpoint)
    folder = state_dir(settings, checkpoint.id)
    result = lookup_workspace(service_db(folder), alias)
    result["caller"] = claims["sub"]
    return result


@app.get("/", response_class=HTMLResponse)
def index(request: Request, task: str = ""):
    settings = _settings()
    checkpoint = load_checkpoint(_checkpoint_id())
    ensure_seeded(settings, checkpoint)
    folder = state_dir(settings, checkpoint.id)
    tasks = state.list_tasks(state.task_db(folder))
    selected = task or (tasks[-1]["id"] if tasks else "")
    detail = _detail(settings, folder, selected) if selected else None
    response = TEMPLATES.TemplateResponse(
        request,
        "control_room.html",
        {
            "banner": settings.mode_banner(),
            "checkpoint": checkpoint,
            "tasks": tasks,
            "selected": selected,
            "detail": detail,
            "present": request.query_params.get("view") == "present",
        },
    )
    response.set_cookie(COOKIE, _session_token(settings), httponly=True, samesite="lax")
    return response


@app.post("/tasks/{task_id}/pause")
def pause(task_id: str, request: Request):
    settings = _settings()
    _guard(request, settings)
    folder = state_dir(settings, _checkpoint_id())
    state.set_paused(state.task_db(folder), task_id, True)
    return RedirectResponse(f"/?task={task_id}", status_code=303)


@app.post("/tasks/{task_id}/resume")
def resume(task_id: str, request: Request):
    settings = _settings()
    _guard(request, settings)
    folder = state_dir(settings, _checkpoint_id())
    state.set_paused(state.task_db(folder), task_id, False)
    advance(settings, _checkpoint_id(), task_id)
    return RedirectResponse(f"/?task={task_id}", status_code=303)


@app.post("/tasks/{task_id}/cancel")
def cancel(task_id: str, request: Request):
    settings = _settings()
    _guard(request, settings)
    folder = state_dir(settings, _checkpoint_id())
    db_path = state.task_db(folder)
    task = state.get_task(db_path, task_id)
    task["cancelled"] = True
    state.save_task(db_path, task, previous_status=task["status"])
    advance(settings, _checkpoint_id(), task_id)
    return RedirectResponse(f"/?task={task_id}", status_code=303)


@app.post("/tasks/{task_id}/confirm")
def confirm(task_id: str, request: Request, actor: str = Form(...)):
    settings = _settings()
    _guard(request, settings)
    confirm_task(settings, _checkpoint_id(), task_id, actor)
    advance(settings, _checkpoint_id(), task_id)
    return RedirectResponse(f"/?task={task_id}", status_code=303)


@app.post("/tools/disable")
def disable(request: Request, tool_name: str = Form(...), task: str = Form("")):
    settings = _settings()
    _guard(request, settings)
    folder = state_dir(settings, _checkpoint_id())
    state.disable_tool(state.task_db(folder), _checkpoint_id(), tool_name)
    return RedirectResponse(f"/?task={task}", status_code=303)


def _detail(settings: Settings, folder: Path, task_id: str) -> dict | None:
    db_path = state.task_db(folder)
    task = state.get_task(db_path, task_id)
    if task is None:
        return None
    events = state.list_events(db_path, task_id)
    for event in events:
        event["summary"] = redact(event["summary"])
    receipts = []
    service = service_db(folder)
    if service.exists():
        receipts = [row for row in list_receipts(service) if row["task_id"] == task_id]
    return {
        "task": task,
        "text": show_task(settings, task),
        "events": events,
        "receipts": receipts,
        "evidence": task["fields"].get("evidence") or [],
        "preview": task["fields"].get("preview_payload") or {},
        "disabled_note": "A disabled tool is rejected at execution time.",
    }
