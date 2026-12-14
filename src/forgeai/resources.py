"""Explicit local model ownership during sequential evaluations."""

import ctypes
import json
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from http.client import HTTPConnection
from typing import Any

from .live import DEFAULT_MODEL

_owned: ContextVar[str] = ContextVar("owned_model", default="")


def local(path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    conn = HTTPConnection(
        "127.0.0.1", 11434, timeout=8 if body and body.get("keep_alive") == 0 else 300
    )
    try:
        conn.request(
            "GET" if body is None else "POST",
            "/api/" + path,
            body=None if body is None else json.dumps(body),
            headers={"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Local Ollama returned {response.status}")
        data: dict[str, Any] = json.loads(response.read())
        return data
    finally:
        conn.close()


def available_mib() -> int | None:
    if os.name != "nt":
        return None
    # MEMORYSTATUSEX starts with two DWORDs, total physical and available physical.
    info = (ctypes.c_uint64 * 8)()
    info[0] = ctypes.sizeof(info)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(info)):
        return int(info[2] // (1024 * 1024))
    return None


def release(model: str) -> None:

    local("chat", {"model": model, "messages": [], "keep_alive": 0})


def before_docker() -> None:
    model = _owned.get()
    if model and (free := available_mib()) is not None and free < 512:
        release(model)


@contextmanager
def managed(model: str = DEFAULT_MODEL, *, docker: bool = False) -> Iterator[None]:

    tag = model.removeprefix("ollama_chat/")
    if os.getenv("FORGEAI_LIVE_ENABLED") != "1" or tag not in ("qwen3:4b", "qwen2.5:3b"):
        raise ValueError("Approved local models only")
    if docker:
        check = subprocess.run(
            ["docker", "info", "--format", "{{.OSType}}"],
            capture_output=True,
            timeout=20,
            check=True,
        )
        if check.stdout.strip() != b"linux":
            raise RuntimeError("Linux Docker required")
    token = _owned.set(tag)
    try:
        local(
            "chat",
            {"model": tag, "messages": [], "keep_alive": "10m", "options": {"num_ctx": 4096}},
        )
        yield
    finally:
        _owned.reset(token)
        release(tag)
