import base64
import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response

from .db import (
    init_db,
    close_db,
    db_assignees,
    db_counts,
    db_create_task,
    db_delete_task,
    db_get_task,
    db_list_tasks,
    db_locations,
    db_tags,
    db_update_task,
)
from .filters import parse_filter
from .migrations import run_migrations
from .models import (
    AssigneeCount,
    Counts,
    FilterItem,
    FilterPatch,
    LocationCount,
    TagCount,
    Task,
    TaskCreate,
    TaskPatch,
)
from .mqtt import mqtt_publish
from .parser import inject_source_timestamp, parse_text, remove_completion, stamp_completion, strip_tokens

@asynccontextmanager
async def lifespan(app: FastAPI):
    run_migrations(os.environ["DATABASE_PATH"])
    await init_db()
    yield
    await close_db()


app = FastAPI(title="aswarm Task API", lifespan=lifespan)


def _row_to_task(row: dict) -> Task:
    return Task(
        id=row["id"],
        text=row["text"],
        name=strip_tokens(row["text"]),
        status=row["status"],
        due=row.get("due"),
        priority=row.get("priority"),
        duration=row.get("duration"),
        tags=row["tags"] if isinstance(row["tags"], list) else json.loads(row["tags"] or "[]"),
        location=row.get("location"),
        assignee_agent=row.get("assignee_agent"),
        assignee_human=row.get("assignee_human"),
        created_at=row["created_at"],
        completed_at=row.get("completed_at"),
    )


# ── Tasks ─────────────────────────────────────────────────────────────────────

@app.post("/tasks", response_model=Task, status_code=201)
async def create_task(body: TaskCreate):
    now = datetime.now(timezone.utc).isoformat()
    text = inject_source_timestamp(body.text, now)
    parsed = parse_text(text)
    row = {
        "id": str(uuid.uuid4()),
        "text": text,
        "status": parsed["status"],
        "due": parsed["due"],
        "priority": parsed["priority"],
        "duration": parsed["duration"],
        "tags": parsed["tags"],
        "location": parsed["location"],
        "assignee_agent": parsed["assignee_agent"],
        "assignee_human": parsed["assignee_human"],
        "created_at": now,
        "completed_at": None,
    }
    await db_create_task(row)
    row["tags"] = json.loads(row["tags"])
    mqtt_publish("tasks/read", text)
    return _row_to_task(row)


@app.get("/tasks", response_model=list[Task])
async def list_tasks(
    status: str = Query(default="open"),
    filter: str = Query(default=""),
    inbox: bool = Query(default=False),
):
    if inbox:
        where, params = "status!='closed' AND tags='[]'", []
    elif filter.strip():
        try:
            decoded = base64.b64decode(filter).decode("utf-8")
        except Exception:
            decoded = filter  # fallback: treat as raw (aids manual curl debugging)
        where, params = parse_filter(decoded)
    else:
        where, params = "status!='closed'", []
    rows = await db_list_tasks(status, where, params)
    return [_row_to_task(r) for r in rows]


@app.get("/tasks/{task_id}", response_model=Task)
async def get_task(task_id: str):
    row = await db_get_task(task_id)
    if row is None:
        raise HTTPException(404)
    return _row_to_task(row)


@app.patch("/tasks/{task_id}", response_model=Task)
async def update_task(task_id: str, body: TaskPatch):
    existing = await db_get_task(task_id)
    if existing is None:
        raise HTTPException(404)

    now = datetime.now(timezone.utc).isoformat()
    text = body.text
    parsed = parse_text(text)
    new_status = parsed["status"]

    if new_status == "closed":
        text = stamp_completion(text, now)
        completed_at = now
    elif existing["status"] == "closed":
        text = remove_completion(text)
        completed_at = None
    else:
        completed_at = existing.get("completed_at")

    parsed = parse_text(text)
    fields = {
        "text": text,
        "status": parsed["status"],
        "due": parsed["due"],
        "priority": parsed["priority"],
        "duration": parsed["duration"],
        "tags": parsed["tags"],
        "location": parsed["location"],
        "assignee_agent": parsed["assignee_agent"],
        "assignee_human": parsed["assignee_human"],
        "completed_at": completed_at,
    }

    await db_update_task(task_id, fields)
    row = await db_get_task(task_id)
    mqtt_publish("tasks/read", text)
    return _row_to_task(row)


@app.delete("/tasks/{task_id}", status_code=204)
async def delete_task(task_id: str):
    deleted = await db_delete_task(task_id)
    if not deleted:
        raise HTTPException(404)
    return Response(status_code=204)


# ── Taxonomy ──────────────────────────────────────────────────────────────────

@app.get("/tags", response_model=list[TagCount])
async def tags():
    return await db_tags()


@app.get("/locations", response_model=list[LocationCount])
async def locations():
    return await db_locations()


@app.get("/assignees", response_model=list[AssigneeCount])
async def assignees():
    return await db_assignees()


@app.get("/counts", response_model=Counts)
async def counts():
    return await db_counts()


def _filters_path() -> Path:
    return Path(os.environ.get("FILTERS_PATH", "filters.json"))

def _read_filters() -> list:
    p = _filters_path()
    return json.loads(p.read_text()) if p.exists() else []

def _write_filters(filters: list) -> None:
    _filters_path().write_text(json.dumps(filters, indent=2))


@app.get("/filters", response_model=list[FilterItem])
async def list_filters():
    return _read_filters()


@app.post("/filters", response_model=FilterItem, status_code=201)
async def create_filter(body: FilterItem):
    filters = _read_filters()
    filters.append({"name": body.name, "filter": body.filter})
    _write_filters(filters)
    return filters[-1]


@app.patch("/filters/{idx}", response_model=FilterItem)
async def update_filter(idx: int, body: FilterPatch):
    filters = _read_filters()
    if idx < 0 or idx >= len(filters):
        raise HTTPException(404)
    if body.name is not None:
        filters[idx]["name"] = body.name
    if body.filter is not None:
        filters[idx]["filter"] = body.filter
    _write_filters(filters)
    return filters[idx]


@app.put("/filters", response_model=list[FilterItem])
async def reorder_filters(body: list[FilterItem]):
    filters = [{"name": f.name, "filter": f.filter} for f in body]
    _write_filters(filters)
    return filters


@app.delete("/filters/{idx}", status_code=204)
async def delete_filter(idx: int):
    filters = _read_filters()
    if idx < 0 or idx >= len(filters):
        raise HTTPException(404)
    filters.pop(idx)
    _write_filters(filters)
    return Response(status_code=204)
