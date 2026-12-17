"""Single-use Linux test processes. Only a fixed Docker command reaches the host."""

import json
import os
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import IO

from .workspace import allowed

IMAGE = "python@sha256:bc21b0346f531d55bcf3759f1f03df668fa0f0ba6bb1f5fa50f395f9dd680ea7"
BOOT = """
import os,sys,json,pathlib,unittest,importlib
print("forgeai-ready",file=sys.stderr,flush=True)
files,oracle=json.load(sys.stdin)
os.environ.clear()
for name,text in files.items():
    p=pathlib.Path(name)
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(text)
sys.path.append('/work')
if oracle is not None:
    module,func,cases=oracle
    f=getattr(importlib.import_module(module),func)
    print(json.dumps([f(*args) for args in cases]))
else:
    suite=unittest.defaultTestLoader.discover('.',pattern='test*.py')
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() and result.testsRun>len(result.skipped) else 1)
"""
Oracle = tuple[str, str, list[list[int | list[int]]]]


@dataclass(frozen=True)
class Execution:
    code: int
    stdout: str
    stderr: str
    seconds: float


def drain(pipe: IO[bytes]) -> str:
    with pipe:
        data = pipe.read(8192)
        while pipe.read(65536):
            pass
    return data.decode(errors="replace")


def execute(
    files: dict[str, str],
    timeout: float,
    oracle: Oracle | None = None,
    *,
    deadline: float | None = None,
) -> Execution:
    if not files or not all(map(allowed, files)) or timeout <= 0:
        raise ValueError("Invalid execution request")
    payload = json.dumps([files, oracle]).encode()
    if len(payload) > 4 * 1024 * 1024:
        raise ValueError("Oversized sandbox input")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "HOME",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "PROGRAMDATA",
            "PROGRAMFILES",
            "WINDIR",
            "XDG_RUNTIME_DIR",
        }
    }
    name = "forgeai-" + uuid.uuid4().hex
    args = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "-i",
        "--network=none",
        "--user=65534:65534",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--read-only",
        "--cpus=1",
        "--memory=256m",
        "--memory-swap=256m",
        "--pids-limit=32",
        "--log-driver=none",
        "--ulimit=nofile=256:256",
        "--tmpfs=/work:rw,noexec,nosuid,nodev,size=16m,mode=1777",
        "--workdir=/work",
    ]
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "FTP_PROXY"):
        args.extend(["--env", key + "=", "--env", key.lower() + "="])
    args.extend([IMAGE, "python", "-ISB", "-c", BOOT])
    start = time.monotonic()
    ready = threading.Event()

    def errors(pipe: IO[bytes]) -> str:
        marker = pipe.readline(256)
        if marker == b"forgeai-ready\n":
            ready.set()
            return drain(pipe)
        return (marker.decode(errors="replace") + drain(pipe))[:8192]

    with (
        subprocess.Popen(
            args, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        ) as proc,
        ThreadPoolExecutor(3) as pool,
    ):
        assert proc.stdout and proc.stderr and proc.stdin
        out = pool.submit(drain, proc.stdout)
        err = pool.submit(errors, proc.stderr)

        def send(stream: IO[bytes]) -> None:
            with stream:
                stream.write(payload)

        try:
            # Cold starts get bounded headroom only while no source has been sent.
            end = deadline if deadline is not None else start + timeout
            startup = min(end, start + max(30, timeout))
            while not ready.wait(0.05):
                if proc.poll() is not None:
                    raise RuntimeError("Sandbox startup failed")
                if time.monotonic() >= startup:
                    raise subprocess.TimeoutExpired("docker", timeout)
            remaining = min(timeout, end - time.monotonic())
            if remaining <= 0:
                raise subprocess.TimeoutExpired("docker", timeout)
            writer = pool.submit(send, proc.stdin)
            code = proc.wait(timeout=remaining)
            writer.result()
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            proc.kill()
            proc.wait(timeout=3)
            for delay in (0.0, 0.5, 1.0):
                time.sleep(delay)
                try:
                    removed = subprocess.run(
                        ["docker", "rm", "-f", name], timeout=3, capture_output=True, env=env
                    )
                    if removed.returncode == 0:
                        break
                except subprocess.TimeoutExpired:
                    continue
            if isinstance(exc, KeyboardInterrupt):
                raise
            raise TimeoutError("Sandbox deadline") from None
        if code not in (0, 1):
            raise RuntimeError("Container unavailable or abnormal exit")
        return Execution(code, out.result(), err.result(), round(time.monotonic() - start, 3))
