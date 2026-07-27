"""Unit tests for harness (Tier 0 / agent runner) — stubs only, no real CLI."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import scripts.harness as harness


def test_tier0_cli_help_ok(tmp_path, monkeypatch):
    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout="usage: tool", stderr="")

    out = harness.tier0("cli", "mytool", run=fake_run)
    assert out["ok"] is True
    assert out["method"] == "cli-help"


def test_tier0_cli_help_fail():
    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 127, stdout="", stderr="not found")

    out = harness.tier0("cli", "missing-tool", run=fake_run)
    assert out["ok"] is False
    assert "COD_AUTOLAB_RUN" in out["detail"]


def test_tier0_mcp_list_tools_ok():
    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout='[{"name":"x"}]', stderr="")

    out = harness.tier0("mcp", "some-mcp", repo_url="https://example.com/mcp", run=fake_run)
    assert out["ok"] is True
    assert out["method"] == "mcp-list-tools"


def test_tier0_extensao_is_install_check_only():
    out = harness.tier0("extensao", "prettier", run=lambda *a, **k: None)
    assert out["ok"] is True
    assert out["method"] == "extensao-note"
    assert "editor" in out["detail"].lower() or "gui" in out["detail"].lower()


def test_register_mcp_writes_cursor_config(tmp_path):
    info = harness.register_tool("mcp", "demo", "https://example.com/mcp-server", tmp_path)
    cfg = tmp_path / ".cursor" / "mcp.json"
    assert cfg.is_file()
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert "mcpServers" in data
    assert info["registered"] is True


def test_git_clean_resets_sandbox(tmp_path):
    (tmp_path / "tracked.txt").write_text("v1", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t.local"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "i"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / "tracked.txt").write_text("dirty", encoding="utf-8")
    (tmp_path / "junk.txt").write_text("x", encoding="utf-8")
    harness.git_clean(tmp_path)
    assert (tmp_path / "tracked.txt").read_text(encoding="utf-8") == "v1"
    assert not (tmp_path / "junk.txt").exists()


def test_run_task_stub_agent(tmp_path):
    result = harness.run_task(
        "add hello",
        tmp_path,
        with_tool=True,
        stub=True,
        stub_ok=True,
    )
    assert result["exit_code"] == 0
    assert result["ok"] is True
    assert "transcript" in result
    assert result["duration_s"] >= 0


def test_task_fulfilled_exit_zero():
    assert harness.task_fulfilled({"exit_code": 0, "transcript": "done"}, {"criterio": "x"}) is True
    assert harness.task_fulfilled({"exit_code": 1, "transcript": "fail"}, {"criterio": "x"}) is False


def test_task_fulfilled_prefers_ok_flag_over_exit_code():
    # cursor pode sair 0 mas dizer FAIL no transcript → run_task seta ok=False
    assert harness.task_fulfilled({"ok": False, "exit_code": 0, "transcript": "FAIL"}, {"criterio": "x"}) is False
    assert harness.task_fulfilled({"ok": True, "exit_code": 0, "transcript": "DONE"}, {"criterio": "x"}) is True


def test_install_tool_cli_already_on_path():
    def fake_run(cmd, **kwargs):
        if cmd[0] == "ruff" or (len(cmd) > 1 and cmd[0].endswith("python")):
            pass
        if cmd[:1] == ["ruff"] or cmd[0] == "ruff":
            return subprocess.CompletedProcess(cmd, 0, stdout="usage: ruff", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="usage", stderr="")

    # tool already answers --help
    def run_help(cmd, **kwargs):
        if cmd == ["mytool", "--help"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="usage: mytool", stderr="")
        raise AssertionError(f"unexpected {cmd}")

    out = harness.install_tool("cli", "mytool", run=run_help)
    assert out["ok"] is True
    assert out.get("already") is True


def test_install_tool_cli_pip_when_missing():
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        if cmd == ["missing-cli", "--help"]:
            raise FileNotFoundError("missing-cli")
        if cmd[:4] == [__import__("sys").executable, "-m", "pip", "install"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="no")

    out = harness.install_tool("cli", "missing-cli", run=run)
    assert out["ok"] is True
    assert out["installed"] is True
    assert any(c[:4] == [__import__("sys").executable, "-m", "pip", "install"] for c in calls)


def test_install_tool_clone_fallback_when_not_python(tmp_path):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        if cmd == ["skill-pack", "--help"]:
            raise FileNotFoundError("skill-pack")
        if cmd[:4] == [__import__("sys").executable, "-m", "pip", "install"]:
            return subprocess.CompletedProcess(
                cmd,
                1,
                stdout="",
                stderr="ERROR: does not appear to be a Python project: neither 'setup.py' nor 'pyproject.toml' found.\n",
            )
        if cmd[:3] == ["git", "clone", "--depth"]:
            dest = Path(cmd[5])
            dest.mkdir(parents=True)
            (dest / "README.md").write_text("hi", encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="no")

    out = harness.install_tool(
        "outro",
        "skill-pack",
        "https://github.com/acme/skill-pack",
        run=run,
        vendor_root=tmp_path / "vendor",
    )
    assert out["ok"] is True
    assert out["method"] == "clone"
    assert (tmp_path / "vendor" / "skill-pack" / "README.md").is_file()


def test_tier0_outro_passes_without_cli_help():
    out = harness.tier0("outro", "no-binary", run=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))
    assert out["ok"] is True
    assert out["method"] == "outro-installed"


def test_tier0_outro_rejects_empty_vendor(tmp_path):
    old = harness.VENDOR_ROOT
    harness.VENDOR_ROOT = tmp_path / "vendor"
    try:
        empty = harness.VENDOR_ROOT / "empty-tool"
        empty.mkdir(parents=True)
        out = harness.tier0("outro", "empty-tool")
        assert out["ok"] is False
        assert "vazio" in out["detail"]
    finally:
        harness.VENDOR_ROOT = old


def test_run_task_prompt_includes_vendor_path(tmp_path, monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="DONE\n", stderr="")

    harness.run_task(
        "use the tool",
        tmp_path,
        with_tool=True,
        tool_registration={"registered": True, "kind": "vendor", "path": str(tmp_path / "tool")},
        run=fake_run,
    )
    assert calls
    prompt = calls[0][-1]
    assert "sandbox" in prompt.lower() or "tool" in prompt
    assert "USE-A" in prompt or "usar" in prompt.lower() or str(tmp_path / "tool") in prompt


def test_register_vendor_copies_into_sandbox(tmp_path):
    vend = tmp_path / "vendor" / "tool-x"
    vend.mkdir(parents=True)
    (vend / "README.md").write_text("x", encoding="utf-8")
    monkey_root = tmp_path / "vendor"
    # point VENDOR_ROOT via env-style: use vendor_path with default — set harness.VENDOR_ROOT
    old = harness.VENDOR_ROOT
    harness.VENDOR_ROOT = monkey_root
    try:
        sandbox = tmp_path / "sandbox"
        sandbox.mkdir()
        info = harness.register_tool("outro", "tool-x", "https://github.com/x/y", sandbox)
        assert info["kind"] == "vendor"
        assert (sandbox / "tool" / "README.md").is_file()
    finally:
        harness.VENDOR_ROOT = old


def test_tier0_api_compat_pings(monkeypatch):
    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=10):
        return Resp()

    monkeypatch.setattr(harness.urllib.request, "urlopen", fake_urlopen)
    out = harness.tier0("api-compat", "x", repo_url="https://example.com/v1")
    assert out["ok"] is True
    assert out["method"] == "api-ping"


def test_tier0_api_compat_empty_url():
    out = harness.tier0("api-compat", "x", repo_url="")
    assert out["ok"] is False
