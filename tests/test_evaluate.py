"""Unit tests for evaluate orchestrator — stub harness, no network."""

from __future__ import annotations

import json
from pathlib import Path

import scripts.evaluate as evaluate
import scripts.harness as harness


def test_evaluate_skips_when_tier0_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(
        harness,
        "install_tool",
        lambda *a, **k: {"ok": True, "installed": False},
    )
    monkeypatch.setattr(
        harness,
        "tier0",
        lambda *a, **k: {"ok": False, "method": "cli-help", "detail": "COD_AUTOLAB_RUN: missing"},
    )
    result_path = tmp_path / "result.json"
    out = evaluate.evaluate(
        tool_slug="broken",
        categoria="cli",
        tasks=[{"prompt": "x", "criterio": "y"}],
        sandbox=tmp_path / "sandbox",
        cache_dir=tmp_path / "cache",
        out_path=result_path,
        stub_agent=True,
        notify=False,
    )
    assert out["verdict"] == "skip_tier0"
    data = json.loads(result_path.read_text(encoding="utf-8"))
    assert data["verdict"] == "skip_tier0"


def test_evaluate_skips_when_install_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(
        harness,
        "install_tool",
        lambda *a, **k: {"ok": False, "detail": "COD_AUTOLAB_RUN: pip fail"},
    )
    monkeypatch.setattr(harness, "ensure_sandbox_git", lambda *a, **k: None)
    result_path = tmp_path / "result.json"
    out = evaluate.evaluate(
        tool_slug="nope",
        categoria="cli",
        tasks=[{"prompt": "x", "criterio": "y"}],
        sandbox=tmp_path / "sandbox",
        cache_dir=tmp_path / "cache",
        out_path=result_path,
        stub_agent=True,
        notify=False,
    )
    assert out["verdict"] == "skip_install"


def test_evaluate_skips_when_tasks_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "ensure_sandbox_git", lambda *a, **k: None)
    result_path = tmp_path / "result.json"
    out = evaluate.evaluate(
        tool_slug="x",
        categoria="cli",
        tasks=[],
        sandbox=tmp_path / "sandbox",
        cache_dir=tmp_path / "cache",
        out_path=result_path,
        stub_agent=True,
        notify=False,
    )
    assert out["verdict"] == "skip_tasks"


def test_evaluate_com_vs_sem_delta(tmp_path, monkeypatch):
    monkeypatch.setattr(
        harness,
        "install_tool",
        lambda *a, **k: {"ok": True, "installed": False},
    )
    monkeypatch.setattr(
        harness,
        "tier0",
        lambda *a, **k: {"ok": True, "method": "cli-help", "detail": "ok"},
    )
    monkeypatch.setattr(harness, "register_tool", lambda *a, **k: {"registered": True, "kind": "cli", "path_hint": "x"})
    monkeypatch.setattr(harness, "git_clean", lambda *a, **k: None)
    monkeypatch.setattr(harness, "ensure_sandbox_git", lambda *a, **k: None)

    def fake_run_task(prompt, sandbox, *, with_tool, **kwargs):
        ok = with_tool
        return {
            "ok": ok,
            "exit_code": 0 if ok else 1,
            "transcript": "done" if ok else "fail",
            "duration_s": 1.0,
            "stub": True,
        }

    monkeypatch.setattr(harness, "run_task", fake_run_task)

    result_path = tmp_path / "result.json"
    out = evaluate.evaluate(
        tool_slug="good-tool",
        categoria="cli",
        tasks=[{"prompt": "do thing", "criterio": "done"}],
        sandbox=tmp_path / "sandbox",
        cache_dir=tmp_path / "cache",
        out_path=result_path,
        stub_agent=True,
        notify=False,
    )
    assert out["verdict"] == "helps"
    assert out["tasks"][0]["sem"]["ok"] is False
    assert out["tasks"][0]["com"]["ok"] is True
    assert out["tasks"][0]["delta"] == "com_wins"
