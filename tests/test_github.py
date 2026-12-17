"""Local-only GitHub exercise with a throwaway bare remote and real Git objects."""

import http.client
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from forgeai import github, service
from forgeai.api import create_app
from forgeai.demo import shipping_script

REPO = "forge-test/fees"
OP = {"Authorization": "Bearer " + "o" * 40}
REVIEW = {"Authorization": "Bearer " + "r" * 40}


def setup_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORGEAI_API_TOKEN", "o" * 40)
    monkeypatch.setenv("FORGEAI_REVIEW_TOKEN", "r" * 40)
    monkeypatch.setenv("FORGEAI_GITHUB_TOKEN", "github_pat_FAKE_NEVER_SEND")
    monkeypatch.setenv("FORGEAI_GITHUB_REPOS", REPO)
    monkeypatch.setenv("FORGEAI_LIVE_ENABLED", "1")


def test_access(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    setup_env(monkeypatch)
    with TestClient(create_app(db=tmp_path / "api.db"), headers=OP) as c:
        for route in ("prepare", "review"):
            assert c.post("/github/" + route, json={}).status_code == 403
        for value in ("../bad", "https://github.com/a/b", "-x/z", "a/b.git/../z", "a/.git"):
            assert c.post("/github/clone", json={"repo": value}).status_code == 422
        assert c.post("/github/clone", json={"repo": "unknown/fees"}).status_code == 409
        assert (
            c.post(
                "/tasks", json=dict(kind="repair", repository="shipping", prompt="edit")
            ).status_code
            == 409
        )

        def fake(path: str) -> Any:
            return [
                dict(number=1, title="benign", body=os.environ["FORGEAI_GITHUB_TOKEN"]),
                dict(number=2, title="PR", body="", pull_request={}),
            ]

        monkeypatch.setattr(github, "request", fake)
        assert github.issues(REPO) == []


@pytest.mark.skipif(os.getenv("FORGEAI_DOCKER_TESTS") != "1", reason="Docker opt-in")
def test_issue_pr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    setup_env(monkeypatch)
    seed = tmp_path / "seed"
    remote = tmp_path / "fixture.git"
    shutil.copytree(Path("examples/shipping"), seed)
    git = github.git
    git(seed, "init", "-b", "main")
    git(seed, "add", ".")
    git(seed, "commit", "-m", "initial")
    git(tmp_path, "init", "--bare", "-b", "main", "fixture.git")
    # Replace only the HTTPS destination and transport protocol for the fixture.
    real = subprocess.run

    def local(cmd: list[str], **kwargs: Any) -> Any:
        if cmd[0] == "git":
            assert all("github_pat_" not in arg for arg in cmd)
            cmd = [remote.as_uri() if x == f"https://github.com/{REPO}.git" else x for x in cmd]
            kwargs["env"]["GIT_ALLOW_PROTOCOL"] = "file"
            kwargs["env"].pop("GIT_CONFIG_COUNT", None)
        return real(cmd, **kwargs)

    monkeypatch.setattr(subprocess, "run", local)
    git(seed, "push", remote.as_uri(), "main")

    def head(name: str) -> str:
        return git(remote, "rev-parse", name).decode().strip()

    original = head("main")
    rules: list[str] = ["protected"]
    writes = []

    def mock(path: str, body: dict[str, Any] | None = None) -> Any:
        assert path.startswith("/repos/" + REPO)
        if "/issues?" in path:
            return [dict(number=7, title="Fix fee", body="Free above threshold")]
        if "/git/matching-refs/" in path:
            return []
        if "/rules/" in path:
            return rules
        if "/branches/" in path:
            return dict(commit=dict(sha=head(path.split("/")[-1])), protected=False)
        if path.endswith("/pulls"):
            assert body and body["draft"] and body["base"] == "main"
            writes.append(body)
            return {"number": 8}
        assert not body
        return dict(default_branch="main", size=1, id=123, full_name=REPO, archived=False)

    monkeypatch.setattr(github, "request", mock)
    monkeypatch.setattr(service, "Live", lambda *a, **kw: shipping_script)
    with TestClient(create_app(db=tmp_path / "api.db"), headers=OP) as c:
        assert c.get("/github/repositories").json() == [REPO]
        clone = c.post("/github/clone", json=dict(repo=REPO)).json()
        assert clone["sha"] == original
        task = dict(
            repo=REPO, number=7, mode="repair", fingerprint=clone["issues"][0]["fingerprint"]
        )
        monkeypatch.setenv("FORGEAI_GITHUB_GRADERS", "{}")
        assert c.post("/github/tasks", json=task).status_code == 409
        monkeypatch.setenv(
            "FORGEAI_GITHUB_GRADERS",
            json.dumps(
                {
                    REPO + "#7": dict(
                        module="shipping",
                        function="fee",
                        cases=[[49], [50], [51]],
                        expected=[5, 0, 0],
                    )
                }
            ),
        )
        rid = c.post("/github/tasks", json=task).json()["id"]
        url = "/runs/" + rid
        for status in ("awaiting-approval", "awaiting-approval", "verified"):
            deadline = time.monotonic() + 60
            while (row := c.get(url).json())["status"] != status:
                assert time.monotonic() < deadline and row["status"] in ("running", "queued"), (
                    row
                )
                time.sleep(0.1)
            if status == "verified":
                break
            edit = c.get(url + "/approval", headers=REVIEW).json()
            assert (
                c.post(
                    url + "/approval",
                    json=dict(decision="approve", fingerprint=edit["fingerprint"]),
                    headers=REVIEW,
                ).status_code
                == 202
            )

        def prepare() -> dict[str, Any]:
            return dict(c.post("/github/prepare", json=dict(run=rid), headers=REVIEW).json())

        def review(plan: dict[str, Any], decision: str = "publish") -> int:
            return c.post(
                "/github/review",
                headers=REVIEW,
                json=dict(run=rid, fingerprint=plan["fingerprint"], decision=decision),
            ).status_code

        plan = prepare()
        assert "total >= 50" in plan["diff"]
        assert review({"fingerprint": "0" * 64}) == 409
        assert review(plan, "reject") == 200 and review(plan) == 409
        assert review(prepare()) == 409
        rules.clear()
        collision = prepare()
        # Simulate another actor creating the destination after the API preflight.
        ref = "refs/heads/" + collision["branch"]
        git(remote, "update-ref", ref, original)
        with pytest.raises(service.Conflict):
            github.transport(
                tmp_path / "github" / clone["alias"] / "objects.git",
                REPO,
                "main",
                collision["branch"],
                collision["commit"],
            )
        assert head(ref) == original
        git(remote, "update-ref", "-d", ref)
        plan = prepare()
        assert not writes and git(remote, "branch", "--list", "forgeai-*") == b""
        assert review(plan) == 200 and review(plan) == 409
        assert c.get("/github/publications").status_code == 403
        rows = c.get("/github/publications", headers=REVIEW).json()
        assert rows[0]["url"] == "https://github.com/forge-test/fees/pull/8"
        assert "diff" not in rows[0]
        assert head("main") == original and len(writes) == 1
        assert head(plan["branch"]) == plan["commit"]
        assert b"total >= 50" in git(remote, "show", plan["commit"] + ":shipping.py")
        assert (seed / "shipping.py").read_bytes() == Path(
            "examples/shipping/shipping.py"
        ).read_bytes()


def test_auth_and_redirect(monkeypatch: pytest.MonkeyPatch) -> None:
    setup_env(monkeypatch)

    class Fake:
        status = 302

        def __init__(self, host: str, timeout: int, context: Any) -> None:
            assert host == "api.github.com" and 0 < timeout <= 15

        def request(
            self, method: str, path: str, body: str | None, headers: dict[str, str]
        ) -> None:
            assert method == "GET" and path == "/repos/" + REPO and body is None
            assert headers["Authorization"] == "Bearer " + os.environ["FORGEAI_GITHUB_TOKEN"]

        def getresponse(self) -> "Fake":
            return self

        def close(self) -> None:
            pass

    monkeypatch.setattr(http.client, "HTTPSConnection", Fake)
    with pytest.raises(service.Conflict):
        github.request("/repos/" + REPO)
    monkeypatch.delenv("FORGEAI_GITHUB_TOKEN")
    with pytest.raises(service.Conflict):
        github.request("/repos/" + REPO)


def test_free_exception_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    flags = {"private": True, "protected": False, "exists": False}

    def request(path: str) -> Any:
        if "/rules/" in path:
            raise github.RulesUnavailable
        if "/branches/" in path:
            return dict(protected=flags["protected"])
        if "matching-refs" in path:
            return [1] if flags["exists"] else []
        return dict(private=flags["private"], full_name=REPO, default_branch="main")

    monkeypatch.setattr(github, "request", request)
    monkeypatch.delenv("FORGEAI_GITHUB_FREE_PRIVATE_REPO", raising=False)
    with pytest.raises(service.Conflict):
        github.check_rules(REPO, "forgeai-new")
    monkeypatch.setenv("FORGEAI_GITHUB_FREE_PRIVATE_REPO", REPO)
    github.check_rules(REPO, "forgeai-new")
    with pytest.raises(service.Conflict):
        github.check_rules("other/repo", "forgeai-new")
    for key in flags:
        flags[key] = not flags[key]
        with pytest.raises(service.Conflict):
            github.check_rules(REPO, "forgeai-new")
        flags[key] = not flags[key]
