"""Local checkpoints and metadata-only audit events, committed together."""

import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class Journal:
    def __init__(
        self, path: Path = Path(".forgeai/history.sqlite3"), resume: str | None = None
    ):
        self.path = path
        self.id = resume or uuid.uuid4().hex
        self.seq = 0
        self.state: dict[str, Any] = {}
        if any(p.is_symlink() or p.is_junction() for p in (path, *path.parents)):
            raise ValueError("Linked database path")
        if path.exists() and path.stat().st_nlink != 1:
            raise ValueError("Linked database file")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS runs(
                id TEXT PRIMARY KEY, seq INTEGER, status TEXT, state TEXT, updated REAL);
            CREATE TABLE IF NOT EXISTS audit(
                id TEXT, seq INTEGER, at REAL, event TEXT, metadata TEXT, PRIMARY KEY(id,seq));
            """)
            if resume:
                row = db.execute(
                    "SELECT seq,status,state FROM runs WHERE id=?", (resume,)
                ).fetchone()
                if not row or row[1] not in ("running", "awaiting-approval"):
                    raise ValueError("Unknown or terminal run")
                self.seq, self.state = row[0], json.loads(row[2])

    def save(self, event: str, status: str = "running", **metadata: object) -> None:
        now = time.time()
        payload = json.dumps(self.state)
        with closing(sqlite3.connect(self.path)) as db, db:
            if not self.seq:
                db.execute(
                    "INSERT INTO runs VALUES(?,?,?,?,?)", (self.id, 1, status, payload, now)
                )
            elif not db.execute(
                "UPDATE runs SET seq=seq+1,status=?,state=?,updated=? WHERE id=? AND seq=?",
                (status, payload, now, self.id, self.seq),
            ).rowcount:
                raise ValueError("Stale run handle")
            db.execute(
                "INSERT INTO audit VALUES(?,?,?,?,?)",
                (self.id, self.seq + 1, now, event, json.dumps(metadata)),
            )
        self.seq += 1

    def verified(self, run_id: str) -> dict[str, Any]:
        """Read a terminal result without issuing a resumable journal handle."""
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT state FROM runs WHERE id=? AND status='verified'", (run_id,)
            ).fetchone()
            if not row:
                raise ValueError("No verified result")
            return dict(json.loads(row[0]))

    def record(self, run_id: str) -> dict[str, Any] | None:
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute(
                "SELECT id,status,seq,updated FROM runs WHERE id=?", (run_id,)
            ).fetchone()
            return dict(row) if row else None

    def history(self, run_id: str | None = None, *, after: int = 0) -> list[dict[str, Any]]:
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            if not run_id:
                return [
                    dict(r)
                    for r in db.execute(
                        "SELECT id,status,seq,updated FROM runs ORDER BY updated DESC LIMIT 100"
                    )
                ]
            return [
                dict(r, metadata=json.loads(r["metadata"]))
                for r in db.execute(
                    "SELECT * FROM audit WHERE id=? AND seq>? ORDER BY seq", (run_id, after)
                )
            ]
