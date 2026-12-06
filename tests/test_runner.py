"""Runner behaviour against fake worker executables (no FreeCAD needed)."""

from __future__ import annotations

import stat
import sys
import textwrap
from pathlib import Path

from fcbuild.config import load_config
from fcbuild.freecad_locator import FreeCADInstall
from fcbuild.plan import make_plan
from fcbuild.runner import run_plan

CONFIG = """
version: 1
builds:
  part:
    source: part.FCStd
    variants: {a: {Box.W: 1}, b: {Box.W: 2}, c: {Box.W: 3}}
    outputs: {objects: [Box], formats: [step]}
  other:
    source: other.FCStd
    outputs: {objects: [Box], formats: [step]}
"""


def fake_freecad(tmp_path: Path, body: str) -> FreeCADInstall:
    """An executable Python script standing in for FreeCADCmd."""
    script = tmp_path / "fake-freecadcmd"
    script.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return FreeCADInstall(script, "0.0", "test")


def plan_for(tmp_path: Path):  # type: ignore[no-untyped-def]
    (tmp_path / "fcbuild.yaml").write_text(CONFIG)
    return make_plan(load_config(tmp_path / "fcbuild.yaml"))


PRELUDE = """
import json, os, signal, sys, time
job = json.load(open(os.environ["FCBUILD_JOB"]))
sink = open(job["result_path"], "w")
def emit(**event):
    sink.write(json.dumps(event) + "\\n"); sink.flush()
def finish(variant_id, ok=True):
    emit(event="variant", id=variant_id, ok=ok, errors=[] if ok else ["boom"], warnings=[],
         written=[], traceback=None)
"""


def test_one_worker_per_source_and_results_in_job_order(tmp_path: Path) -> None:
    freecad = fake_freecad(tmp_path, PRELUDE + """
emit(event="started", protocol=1, freecad_version="9.9.9")
for variant in job["variants"]:
    emit(event="variant_start", id=variant["id"]); finish(variant["id"])
emit(event="done")
""")
    outcomes = run_plan(freecad, plan_for(tmp_path))
    assert [outcome.source.name for outcome in outcomes] == ["part.FCStd", "other.FCStd"]
    assert [v.label for v in outcomes[0].variants] == ["part:a", "part:b", "part:c"]
    assert all(outcome.ok and outcome.freecad_version == "9.9.9" for outcome in outcomes)


def test_crash_mid_variant_keeps_finished_results(tmp_path: Path) -> None:
    freecad = fake_freecad(tmp_path, PRELUDE + """
if job["variants"][0]["id"] != "part:a":
    emit(event="done"); sys.exit(0)
emit(event="started", protocol=1, freecad_version="9.9.9")
emit(event="variant_start", id="part:a"); finish("part:a")
emit(event="variant_start", id="part:b")
os.kill(os.getpid(), signal.SIGSEGV)
""")
    first = run_plan(freecad, plan_for(tmp_path))[0]
    a, b, c = first.variants
    assert a.ok
    assert not b.ok and "while building this variant" in b.errors[0]
    assert not c.ok and "not run" in c.errors[0] and "part:b" in c.errors[0]
    assert not first.ok


def test_crash_before_any_result(tmp_path: Path) -> None:
    freecad = fake_freecad(tmp_path, "import os, signal\nos.kill(os.getpid(), signal.SIGSEGV)\n")
    outcome = run_plan(freecad, plan_for(tmp_path))[0]
    assert all(not variant.ok for variant in outcome.variants)
    assert "worker died" in outcome.variants[0].errors[0]


def test_truncated_last_line_is_ignored(tmp_path: Path) -> None:
    freecad = fake_freecad(tmp_path, PRELUDE + """
emit(event="started", protocol=1, freecad_version="1")
emit(event="variant_start", id="part:a"); finish("part:a")
sink.write('{"event": "variant_sta'); sink.flush()
os.kill(os.getpid(), signal.SIGKILL)
""")
    variants = run_plan(freecad, plan_for(tmp_path))[0].variants
    assert variants[0].ok and not variants[1].ok


def test_timeout_fails_unfinished_variants(tmp_path: Path) -> None:
    freecad = fake_freecad(tmp_path, PRELUDE + """
emit(event="started", protocol=1, freecad_version="1")
emit(event="variant_start", id="part:a"); finish("part:a")
emit(event="variant_start", id="part:b")
time.sleep(60)
""")
    outcome = run_plan(freecad, plan_for(tmp_path), timeout_seconds=1)[0]
    assert outcome.variants[0].ok
    assert "timed out after 1s" in outcome.variants[1].errors[0]


def test_worker_log_is_kept_for_diagnosis(tmp_path: Path) -> None:
    freecad = fake_freecad(tmp_path, "print('hello from the worker')\n")
    assert "hello from the worker" in run_plan(freecad, plan_for(tmp_path))[0].log
