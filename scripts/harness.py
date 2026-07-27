"""Driver do agente real (cursor-agent) + Tier 0 sem LLM.

COD_AUTOLAB_RUN: falha ao dirigir o agente / validar a ferramenta.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

logger = logging.getLogger(__name__)

CURSOR = os.environ.get("CURSOR", "cursor-agent")
CURSOR_MODEL = os.environ.get("CURSOR_MODEL", "auto")
TURN_CAP = int(os.environ.get("AUTOLAB_TURN_CAP", "15"))  # advisory; enforced via timeout
VENDOR_ROOT = Path(os.environ.get("AUTOLAB_VENDOR", ".autolab_vendor"))


def vendor_path(tool_slug: str, root: Path | None = None) -> Path:
    return (root or VENDOR_ROOT) / tool_slug


def _http_repo(repo_url: str) -> str:
    """Normaliza URL de clone (aceita git+https://...)."""
    u = (repo_url or "").strip()
    if u.startswith("git+"):
        u = u[4:]
    return u


def _clone_vendor(tool_slug: str, repo_url: str, *, run=subprocess.run, root: Path | None = None) -> dict:
    """Fallback quando nao e pacote pip: git clone (+ npm install se package.json)."""
    url = _http_repo(repo_url)
    if not url.startswith(("http://", "https://")):
        return {"ok": False, "installed": False, "detail": "COD_AUTOLAB_RUN: repo_url invalido p/ clone"}
    dest = vendor_path(tool_slug, root)
    if dest.is_dir() and any(dest.iterdir()):
        return {"ok": True, "installed": True, "method": "clone", "path": str(dest), "detail": f"vendor cache: {dest}"}
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = run(
            ["git", "clone", "--depth", "1", url, str(dest)],
            capture_output=True,
            text=True,
            timeout=300,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "installed": False, "detail": f"COD_AUTOLAB_RUN: git clone: {exc}"}
    if proc.returncode != 0:
        return {
            "ok": False,
            "installed": False,
            "detail": f"COD_AUTOLAB_RUN: git clone exit {proc.returncode}: {(proc.stderr or proc.stdout)[:400]}",
        }
    detail = f"git clone {url}"
    if (dest / "package.json").is_file():
        try:
            npm = run(
                ["npm", "install", "--omit=dev"],
                cwd=dest,
                capture_output=True,
                text=True,
                timeout=300,
            )
            if npm.returncode == 0:
                detail += " + npm install"
            else:
                detail += f" (npm install exit {npm.returncode})"
        except (OSError, subprocess.TimeoutExpired) as exc:
            detail += f" (npm skip: {exc})"
    return {"ok": True, "installed": True, "method": "clone", "path": str(dest), "detail": detail}


def install_tool(
    categoria: str,
    tool_slug: str,
    repo_url: str = "",
    *,
    run=subprocess.run,
    vendor_root: Path | None = None,
) -> dict:
    """Instala a ferramenta ANTES do Tier 0.

    cli/outro: PATH → pip (git+url) → clone vendor (repos sem pyproject).
    """
    cat = (categoria or "outro").lower()
    if cat in ("cli", "outro"):
        # ja no PATH?
        try:
            probe = run([tool_slug, "--help"], capture_output=True, text=True, timeout=30)
            if probe.returncode == 0 or "usage" in (probe.stdout or "").lower() or "usage" in (probe.stderr or "").lower():
                return {"ok": True, "installed": False, "already": True, "detail": "ja no PATH"}
        except (OSError, subprocess.TimeoutExpired):
            pass
        pkg = tool_slug
        if repo_url.startswith(("http://", "https://", "git+")):
            pkg = repo_url if repo_url.startswith("git+") else f"git+{repo_url}"
        elif repo_url and "/" not in repo_url:
            pkg = repo_url  # nome pip diferente do slug
        try:
            proc = run(
                [sys.executable, "-m", "pip", "install", "-q", pkg],
                capture_output=True,
                text=True,
                timeout=300,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"ok": False, "installed": False, "detail": f"COD_AUTOLAB_RUN: pip install: {exc}"}
        if proc.returncode == 0:
            return {"ok": True, "installed": True, "pkg": pkg, "method": "pip", "detail": f"pip install {pkg}"}
        pip_err = (proc.stderr or proc.stdout or "")[:400]
        # repos de skill/plugin/awesome nao sao pacotes Python — clone e o caminho honesto
        if _http_repo(repo_url).startswith(("http://", "https://")):
            cloned = _clone_vendor(tool_slug, repo_url, run=run, root=vendor_root)
            if cloned.get("ok"):
                cloned["pip_detail"] = pip_err
                return cloned
        return {
            "ok": False,
            "installed": False,
            "detail": f"COD_AUTOLAB_RUN: pip install {pkg} exit {proc.returncode}: {pip_err}",
        }
    if cat == "mcp":
        return {"ok": True, "installed": False, "detail": "mcp: registro via .cursor/mcp.json"}
    if cat == "api-compat":
        return {"ok": True, "installed": False, "detail": "api-compat: sem install"}
    if cat == "extensao":
        return {"ok": True, "installed": False, "detail": "extensao: install-check only"}
    if cat == "modelo":
        return {"ok": True, "installed": False, "detail": "modelo: sem install"}
    return {"ok": True, "installed": False, "detail": f"categoria {cat}: sem install"}


def tier0(
    categoria: str,
    tool_slug: str,
    repo_url: str = "",
    *,
    run=subprocess.run,
    sandbox: Path | None = None,
) -> dict:
    """Filtro gratuito sem LLM. Retorna {ok, method, detail}.

    Pre-condicao: install_tool() ja rodou; para MCP, register_tool() ja escreveu mcp.json.
    """
    cat = (categoria or "outro").lower()
    if cat == "extensao":
        return {
            "ok": True,
            "method": "extensao-note",
            "detail": "GUI extension: install-check only; uso real requer editor.",
        }
    if cat == "mcp":
        cmd = [CURSOR, "mcp", "list-tools"]
        try:
            proc = run(cmd, capture_output=True, text=True, timeout=60, cwd=sandbox)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"ok": False, "method": "mcp-list-tools", "detail": f"COD_AUTOLAB_RUN: {exc}"}
        if proc.returncode != 0:
            return {
                "ok": False,
                "method": "mcp-list-tools",
                "detail": f"COD_AUTOLAB_RUN: mcp list-tools exit {proc.returncode}: {proc.stderr or proc.stdout}",
            }
        return {"ok": True, "method": "mcp-list-tools", "detail": (proc.stdout or "")[:500]}
    if cat == "outro":
        # install ja validou (pip ou clone); skills/plugins nao expoe {slug} --help
        vend = vendor_path(tool_slug)
        if vend.is_dir():
            if any(vend.iterdir()):
                return {"ok": True, "method": "vendor-dir", "detail": f"vendor ok: {vend}"}
            return {
                "ok": False,
                "method": "vendor-dir",
                "detail": f"COD_AUTOLAB_RUN: vendor vazio em {vend}",
            }
        return {
            "ok": True,
            "method": "outro-installed",
            "detail": "install ok; usar via PATH/import (sem vendor clone)",
        }
    if cat == "cli":
        cmd = [tool_slug, "--help"]
        try:
            proc = run(cmd, capture_output=True, text=True, timeout=30)
        except FileNotFoundError:
            proc = None
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"ok": False, "method": "cli-help", "detail": f"COD_AUTOLAB_RUN: {exc}"}
        else:
            if proc.returncode == 0 or "usage" in (proc.stdout or "").lower() or "usage" in (proc.stderr or "").lower():
                return {"ok": True, "method": "cli-help", "detail": (proc.stdout or proc.stderr or "")[:500]}
        # binario npm local apos clone
        vend = vendor_path(tool_slug)
        bin_dir = vend / "node_modules" / ".bin"
        if bin_dir.is_dir() and any(bin_dir.iterdir()):
            return {"ok": True, "method": "npm-bin", "detail": f"vendor npm bin: {bin_dir}"}
        # Clone sem CLI no PATH: so passa se houver codigo no vendor (agente usa sandbox/tool)
        if vend.is_dir() and any(vend.iterdir()):
            return {
                "ok": True,
                "method": "vendor-dir",
                "detail": f"vendor ok (usar sandbox/tool): {vend}",
            }
        return {
            "ok": False,
            "method": "cli-help",
            "detail": f"COD_AUTOLAB_RUN: {tool_slug} nao encontrado no PATH apos install",
        }
    if cat == "api-compat":
        if not repo_url:
            return {"ok": False, "method": "api-ping", "detail": "COD_AUTOLAB_RUN: repo_url vazio p/ api-compat"}
        try:
            req = urllib.request.Request(repo_url, method="HEAD")
            urllib.request.urlopen(req, timeout=10)
            return {"ok": True, "method": "api-ping", "detail": f"HEAD ok: {repo_url[:120]}"}
        except (urllib.error.URLError, TimeoutError, ValueError):
            try:
                req = urllib.request.Request(repo_url, method="GET")
                urllib.request.urlopen(req, timeout=10)
                return {"ok": True, "method": "api-ping", "detail": f"GET ok: {repo_url[:120]}"}
            except (urllib.error.URLError, TimeoutError, ValueError) as exc:
                return {"ok": False, "method": "api-ping", "detail": f"COD_AUTOLAB_RUN: ping falhou: {exc}"}
    if cat == "modelo":
        return {"ok": True, "method": "modelo-note", "detail": "modelo: Tier 0 passa; Tier 1 exercita no sandbox."}
    return {"ok": True, "method": "passthrough", "detail": f"categoria {cat}: sem filtro Tier 0"}


def register_tool(categoria: str, tool_slug: str, repo_url: str, sandbox: Path) -> dict:
    """Registra a ferramenta no sandbox (MCP → .cursor/mcp.json; demais: no-op / env)."""
    cat = (categoria or "").lower()
    if cat == "mcp":
        cursor_dir = sandbox / ".cursor"
        cursor_dir.mkdir(parents=True, exist_ok=True)
        server = {
            "command": "npx",
            "args": ["-y", tool_slug],
        }
        if repo_url.startswith("http"):
            server = {"url": repo_url}
        elif repo_url.startswith("npx ") or (repo_url and " " in repo_url):
            parts = repo_url.split()
            server = {"command": parts[0], "args": parts[1:]}
        elif repo_url and not repo_url.startswith("http") and "/" not in repo_url:
            server = {"command": "npx", "args": ["-y", repo_url]}
        cfg = {"mcpServers": {tool_slug: server}}
        (cursor_dir / "mcp.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        return {"registered": True, "kind": "mcp", "path": str(cursor_dir / "mcp.json")}
    if cat in ("cli", "outro"):
        vend = vendor_path(tool_slug)
        if vend.is_dir():
            dest = sandbox / "tool"
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(vend, dest)
            return {"registered": True, "kind": "vendor", "path": str(dest)}
        return {"registered": True, "kind": cat, "path_hint": tool_slug}
    if cat == "api-compat":
        return {"registered": True, "kind": "api-compat", "env_hint": "OPENAI_BASE_URL/API_KEY via runner env"}
    return {"registered": True, "kind": cat or "outro"}


def ensure_sandbox_git(sandbox: Path, *, run=subprocess.run) -> None:
    """Garante repo git no sandbox (checkout do Actions nao traz .git interno)."""
    sandbox.mkdir(parents=True, exist_ok=True)
    if (sandbox / ".git").is_dir():
        return
    run(["git", "init"], cwd=sandbox, check=True, capture_output=True)
    run(["git", "config", "user.email", "autolab@local"], cwd=sandbox, check=True, capture_output=True)
    run(["git", "config", "user.name", "autolab"], cwd=sandbox, check=True, capture_output=True)
    run(["git", "add", "-A"], cwd=sandbox, check=True, capture_output=True)
    run(["git", "commit", "-m", "sandbox baseline", "--allow-empty"], cwd=sandbox, check=True, capture_output=True)


def git_clean(sandbox: Path, *, run=subprocess.run) -> None:
    """Volta o sandbox ao HEAD limpo entre COM e SEM."""
    ensure_sandbox_git(sandbox, run=run)
    run(["git", "reset", "--hard", "HEAD"], cwd=sandbox, check=False, capture_output=True)
    run(["git", "clean", "-fd"], cwd=sandbox, check=False, capture_output=True)


def task_fulfilled(run_result: dict, task: dict) -> bool:
    # Preferir o flag `ok` do run_task (considera FAIL no transcript mesmo com exit 0)
    if "ok" in run_result:
        return bool(run_result["ok"])
    return run_result.get("exit_code", 1) == 0


def run_task(
    prompt: str,
    sandbox: Path,
    *,
    with_tool: bool,
    tool_registration: dict | None = None,
    stub: bool = False,
    stub_ok: bool | None = None,
    timeout: int = 600,
    run=subprocess.run,
) -> dict:
    """Roda uma tarefa no sandbox via cursor-agent (ou stub)."""
    t0 = time.monotonic()
    if stub:
        ok = True if stub_ok is None else stub_ok
        if stub_ok is None:
            ok = with_tool
        return {
            "ok": ok,
            "exit_code": 0 if ok else 1,
            "transcript": f"[stub {'COM' if with_tool else 'SEM'}] {prompt}\n{'done' if ok else 'fail'}",
            "duration_s": round(time.monotonic() - t0, 3),
            "stub": True,
        }

    mode = "COM a ferramenta registrada" if with_tool else "SEM a ferramenta (baseline)"
    tool_hint = ""
    if with_tool and tool_registration:
        kind = tool_registration.get("kind", "")
        path = tool_registration.get("path") or tool_registration.get("path_hint") or ""
        if kind == "vendor" and path:
            tool_hint = (
                f" A ferramenta esta em `{path}` (copia do vendor). "
                "Leia o README/docs ali e USE-A de fato para cumprir a tarefa "
                "(CLI local, script, skill ou lib). Nao responda DONE sem evidenciar o uso."
            )
        elif kind == "cli" and path:
            tool_hint = (
                f" A CLI `{path}` deve estar no PATH. Invoque-a explicitamente "
                "para cumprir a tarefa; nao invente sucesso."
            )
        elif kind == "mcp":
            tool_hint = (
                " Ha um servidor MCP em `.cursor/mcp.json`. Use as tools MCP "
                "disponiveis; nao responda DONE sem chama-las se a tarefa exigir."
            )
        elif path:
            tool_hint = f" Ferramenta registrada ({kind}): {path}."
    full_prompt = (
        f"Voce esta no sandbox em {sandbox}. Modo: {mode}.{tool_hint} "
        f"Turn cap ~{TURN_CAP}. Execute APENAS isto e pare:\n{prompt}\n"
        "Ao concluir, responda com DONE e cite o que fez. Se falhar, responda com FAIL e o motivo."
    )
    cmd = [CURSOR, "-p", "--force", "--model", CURSOR_MODEL, full_prompt]
    try:
        proc = run(cmd, cwd=sandbox, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("COD_AUTOLAB_RUN: agent failed: %s", exc)
        return {
            "ok": False,
            "exit_code": 1,
            "transcript": f"COD_AUTOLAB_RUN: {exc}",
            "duration_s": round(time.monotonic() - t0, 3),
        }
    transcript = (proc.stdout or "") + (proc.stderr or "")
    last_lines = transcript.splitlines()[-5:] if transcript else []
    said_fail = any("FAIL" in ln for ln in last_lines)
    ok = proc.returncode == 0 and not said_fail
    return {
        "ok": ok,
        "exit_code": proc.returncode if not said_fail else (proc.returncode or 1),
        "transcript": transcript[-8000:],
        "duration_s": round(time.monotonic() - t0, 3),
    }


def baseline_key(task: dict) -> str:
    import hashlib

    raw = json.dumps({"prompt": task.get("prompt"), "criterio": task.get("criterio")}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def load_baseline(cache_dir: Path, key: str) -> dict | None:
    path = cache_dir / f"{key}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save_baseline(cache_dir: Path, key: str, result: dict) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / f"{key}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
