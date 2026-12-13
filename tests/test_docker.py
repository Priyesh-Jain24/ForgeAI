"""Opt-in Docker tests. Fixture code is never imported by host pytest."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from forgeai.coding import run
from forgeai.demo import demo, shipping_grade, shipping_script
from forgeai.journal import Journal
from forgeai.sandbox import execute

pytestmark = pytest.mark.skipif(
    os.getenv("FORGEAI_DOCKER_TESTS") != "1", reason="Docker opt-in"
)


def test_process_crash_and_real_recovery(tmp_path: Path) -> None:
    root = Path(__file__).parents[1] / "examples/shipping"
    db = tmp_path / "checkpoint.sqlite3"
    child = """
import os,sys
from pathlib import Path
from forgeai.demo import shipping_grade, shipping_script
from forgeai.coding import run
from forgeai.journal import Journal
class Crash(Journal):
    def save(self,*args,**kwargs):
        super().save(*args,**kwargs)
        if kwargs.get('exit_code')==1:
            os._exit(72)
run(Path(sys.argv[1]),shipping_script,shipping_grade(),journal=Crash(Path(sys.argv[2])))
"""
    result = subprocess.run([sys.executable, "-I", "-c", child, str(root), str(db)], timeout=35)
    assert result.returncode == 72
    row = Journal(db).history()[0]
    assert row["status"] == "running"
    j = Journal(db, row["id"])
    assert j.state["failures"] == 1
    report = run(root, shipping_script, shipping_grade(), journal=j)
    assert report.outcome == "verified" and report.original_intact
    assert sum(e["action"] == "run_tests" for e in report.events) == 2


def test_recovery() -> None:
    root = Path(__file__).parents[1] / "examples/shipping"
    before = {p: p.read_bytes() for p in root.iterdir()}
    report = demo(root)
    assert report.outcome == "verified" and report.original_intact
    runs = [e["result"] for e in report.events if e["action"] == "run_tests"]
    assert [r["code"] for r in runs if isinstance(r, dict)] == [1, 0]
    assert "FAIL: test_boundary" in str(runs[0])
    assert "total >= 50" in report.patch
    assert before == {p: p.read_bytes() for p in root.iterdir()}


def test_restrictions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORGEAI_CANARY", "private")
    probe = """import unittest,os,sys
from pathlib import Path
class Probe(unittest.TestCase):
    def test_controls(self):
        self.assertEqual(os.getuid(),65534)
        self.assertNotIn('FORGEAI_CANARY',os.environ)
        self.assertFalse(Path('/var/run/docker.sock').exists())
        self.assertEqual(os.listdir('/sys/class/net'),['lo'])
        status=Path('/proc/self/status').read_text().split()
        self.assertEqual(status[status.index('CapEff:')+1],'0000000000000000')
        self.assertEqual(status[status.index('NoNewPrivs:')+1],'1')
        for key,value in [('memory','268435456'),('cpu','100000 100000'),('pids','32')]:
            self.assertEqual(Path('/sys/fs/cgroup/'+key+'.max').read_text().strip(),value)
        with self.assertRaises(OSError):
            Path('/tmp/probe').touch()
        print('x'*50000)
        print('y'*50000,file=sys.stderr)
"""
    result = execute({"test_probe.py": probe}, 15)
    assert result.code == 0, result.stderr[:500]
    assert len(result.stdout) == len(result.stderr) == 8192


def test_timeout() -> None:
    with pytest.raises(TimeoutError):
        execute({"test_sleep.py": "import time; time.sleep(20)"}, 3)
