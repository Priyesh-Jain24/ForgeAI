"""Local control API. Run from the trusted ForgeAI directory with one Uvicorn worker."""

import asyncio
import json
import logging
import os
import re
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

import portalocker
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from .github import router
from .service import Busy, Conflict, Missing, Review, Service, Settings, Task

RunID = Annotated[str, PathParam(pattern=r"^[0-9a-f]{32}$")]
Credentials = Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]


class Status(BaseModel):
    id: str
    status: str
    seq: int
    updated: float


class Event(BaseModel):
    seq: int
    at: float
    event: str
    metadata: dict[str, Any]


class PatchRecord(BaseModel):
    revision: int
    hash: str
    patch: str


class Proposal(BaseModel):
    expires: float
    fingerprint: str
    edit: dict[str, str]


def create_app(
    *, roots: dict[str, Path] | None = None, db: Path = Path(".forgeai/api.sqlite3")
) -> FastAPI:
    operator = os.getenv("FORGEAI_API_TOKEN", "")
    reviewer = os.getenv("FORGEAI_REVIEW_TOKEN", "")
    if operator == reviewer or not all(
        re.fullmatch(r"[A-Za-z0-9_-]{32,128}", v) for v in (operator, reviewer)
    ):
        raise ValueError("Set two distinct strong API credentials")
    if roots is None:
        extra = json.loads(os.getenv("FORGEAI_REPOSITORIES", "{}"))
        if (
            not isinstance(extra, dict)
            or "shipping" in extra
            or not all(isinstance(v, str) and Path(v).is_absolute() for v in extra.values())
        ):
            raise ValueError("Configure absolute read-only roots")
        roots = {
            "shipping": Path("examples/shipping"),
            **{k: Path(v) for k, v in extra.items()},
        }
    service = Service(roots, db)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        lock = db.with_suffix(".lock")
        if (
            lock.is_symlink()
            or lock.is_junction()
            or (lock.exists() and lock.stat().st_nlink != 1)
        ):
            raise ValueError("Unsafe lock")
        with portalocker.Lock(str(lock), mode="a", timeout=0):
            try:
                yield
            finally:
                await run_in_threadpool(service.close)

    def authorized(auth: Credentials) -> bool:
        key = auth.credentials.encode()
        if secrets.compare_digest(key, reviewer.encode()):
            return True
        if secrets.compare_digest(key, operator.encode()):
            return False
        raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": "Bearer"})

    def review_only(is_reviewer: Annotated[bool, Depends(authorized)]) -> None:
        if not is_reviewer:
            raise HTTPException(403, "Reviewer required")

    restricted = [Depends(review_only)]
    app = FastAPI(
        title="ForgeAI local control API",
        version="6",
        lifespan=lifespan,
        description=(
            "Single trusted operator. Repository aliases only. "
            "Reviewer required for approvals and model changes."
        ),
        dependencies=[Depends(authorized)],
        docs_url=None,
        redoc_url=None,
        responses={
            401: {"description": "Bearer token required"},
            403: {"description": "Reviewer required"},
            404: {"description": "Unknown alias or run"},
            409: {"description": "State conflict or disabled inference"},
            413: {"description": "Missing content length or body over 8192 bytes"},
            422: {"description": "Invalid request"},
            429: {"description": "Queue full"},
        },
    )

    @app.middleware("http")
    async def limits(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.monotonic()
        if len(request.headers.getlist("authorization")) > 1:
            return JSONResponse({"detail": "Ambiguous authorization"}, 401)
        if request.method in {"POST", "PUT"}:
            size = request.headers.get("content-length", "")
            if (
                "transfer-encoding" in request.headers
                or not re.fullmatch(r"[0-9]{1,5}", size)
                or int(size) > 8192
            ):
                return JSONResponse({"detail": "Bounded content length required"}, 413)
        response = await call_next(request)
        logging.getLogger("uvicorn.error").info(
            json.dumps(
                dict(
                    event="api_response",
                    method=request.method
                    if request.method in ("GET", "PUT", "POST")
                    else "other",
                    route=getattr(request.scope.get("route"), "path", "unknown"),
                    status=response.status_code,
                    headers_ms=round(1000 * (time.monotonic() - started), 2),
                )
            )
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": "Invalid request"}, 422)

    async def failure(_: Request, exc: Exception) -> JSONResponse:
        code = 404 if isinstance(exc, Missing) else 429 if isinstance(exc, Busy) else 409
        return JSONResponse(
            {
                "detail": {
                    404: "Not found",
                    429: "Queue full",
                    409: "State conflict or disabled inference",
                }[code]
            },
            code,
        )

    for error in (Missing, Busy, Conflict):
        app.add_exception_handler(error, failure)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Authenticated API and SQLite readiness. No provider calls."""
        service.settings()
        return {"status": "ok", "storage": "ready"}

    @app.get("/runs/{rid}/diffs", dependencies=restricted, response_model=list[PatchRecord])
    def diffs(rid: RunID) -> list[dict[str, Any]]:
        """Reviewer-only cumulative patches, verified against the event journal."""
        return service.diffs(rid)

    @app.get("/repositories")
    def repositories() -> list[str]:
        """List operator-configured aliases without exposing host paths."""
        return sorted(service.roots)

    @app.get("/models")
    def settings() -> Settings:
        """Read the persisted local default. See the Settings enum for permitted IDs."""
        return service.settings()

    @app.put("/models", dependencies=restricted)
    def configure(update: Settings) -> Settings:
        """Reviewer only. New live tasks inherit this default. Existing runs stay pinned."""
        return service.settings(update)

    @app.post("/tasks", status_code=202, response_model=Status)
    def submit(task: Task) -> dict[str, Any]:
        """Queue find (literal), inspect (local), demo (scripted) or fix-shipping (local).
        Use strategy team for fix-shipping. Submit issue repairs via /github/tasks.
        """
        if any(value in task.prompt for value in (operator, reviewer)):
            raise HTTPException(422, "Invalid request")
        return service.submit(task)

    @app.get("/runs", response_model=list[Status])
    def recent() -> list[dict[str, Any]]:
        """Most recent 100 API runs."""
        return service.recent()

    @app.get("/runs/{rid}", response_model=Status)
    def status(rid: RunID) -> dict[str, Any]:
        """Get current run state and latest durable event sequence."""
        return service.status(rid)

    @app.get("/runs/{rid}/history", response_model=list[Event])
    def history(rid: RunID) -> list[dict[str, Any]]:
        """Read metadata-only execution history, including inspection citations."""
        return service.history(rid)

    @app.post("/runs/{rid}/cancel", response_model=Status)
    def cancel(rid: RunID) -> dict[str, Any]:
        """Cancel cooperatively. Bounded in-flight operations may finish."""
        return service.cancel(rid)

    @app.post("/runs/{rid}/recover", status_code=202, response_model=Status)
    def recover(rid: RunID) -> dict[str, Any]:
        """Resume an interrupted API checkpoint with its original budgets and model."""
        return service.resume(rid)

    @app.get("/runs/{rid}/approval", dependencies=restricted, response_model=Proposal)
    def proposal(rid: RunID) -> dict[str, Any]:
        """Reviewer only. Read the exact proposed sandbox edit and expiry."""
        return service.proposal(rid)

    @app.post(
        "/runs/{rid}/approval", dependencies=restricted, status_code=202, response_model=Status
    )
    def decide(rid: RunID, review: Review) -> dict[str, Any]:
        """Reviewer only. Approve or reject the pending fingerprint once."""
        return service.resume(rid, review)

    @app.get(
        "/runs/{rid}/events",
        response_class=StreamingResponse,
        responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
    )
    async def events(
        rid: RunID, last_event_id: Annotated[int, Header(ge=0, le=2147483647)] = 0
    ) -> StreamingResponse:
        """Replay after Last-Event-ID, then stream until paused, interrupted or terminal."""
        await run_in_threadpool(service.status, rid)

        async def stream() -> AsyncIterator[str]:
            yield ": connected\n\n"
            cursor = last_event_id
            idle = 0
            while True:
                row = await run_in_threadpool(service.status, rid)
                batch = await run_in_threadpool(service.history, rid, cursor)
                for item in batch:
                    cursor = item["seq"]
                    yield f"id: {cursor}\nevent: {item['event']}\ndata: {json.dumps(item)}\n\n"
                if row["status"] not in {"running", "queued"}:
                    return
                idle = 0 if batch else idle + 1
                if idle >= 50:
                    yield ": heartbeat\n\n"
                    idle = 0
                await asyncio.sleep(0.2)

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    app.include_router(router(service, restricted))
    return app
