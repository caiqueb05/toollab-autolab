"""Orquestra Tier 0 → COM vs SEM → result.json (+ Telegram opcional)."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

# permite `python scripts/evaluate.py` e `pytest` a partir da raiz
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import harness  # noqa: E402

logger = logging.getLogger(__name__)


def evaluate(
    tool_slug: str,
    categoria: str,
    tasks: list[dict],
    repo_url: str = "",
    *,
    sandbox: Path,
    cache_dir: Path,
    out_path: Path | None = None,
    stub_agent: bool = False,
    notify: bool = True,
) -> dict:
    """Roda a avaliacao completa. Escreve result.json em out_path (default: ./result.json)."""
    out_path = out_path or Path("result.json")
    result: dict = {
        "tool_slug": tool_slug,
        "categoria": categoria,
        "repo_url": repo_url,
        "tier0": None,
        "tasks": [],
        "verdict": "inconclusive",
    }

    harness.ensure_sandbox_git(sandbox)

    if not tasks:
        result["verdict"] = "skip_tasks"
        result["tier0"] = {
            "ok": False,
            "method": "tasks",
            "detail": "COD_AUTOLAB_RUN: lista de tasks vazia",
        }
        _write(out_path, result)
        if notify:
            _telegram(_format_report(result))
        return result

    install = harness.install_tool(categoria, tool_slug, repo_url)
    result["install"] = install
    if not install.get("ok", True):
        result["verdict"] = "skip_install"
        result["tier0"] = {"ok": False, "method": "install", "detail": install.get("detail", "")}
        _write(out_path, result)
        if notify:
            _telegram(_format_report(result))
        return result

    cat = (categoria or "").lower()
    # MCP: registrar ANTES do Tier 0 (list-tools precisa do mcp.json); limpar antes do SEM
    # cli/outro com vendor: copia tool/ no sandbox so no COM (register_tool)
    if cat == "mcp":
        harness.register_tool(categoria, tool_slug, repo_url, sandbox)

    t0 = harness.tier0(categoria, tool_slug, repo_url, sandbox=sandbox)
    result["tier0"] = t0
    if cat == "mcp":
        harness.git_clean(sandbox)  # remove mcp.json — SEM nao deve ver a ferramenta

    if not t0.get("ok"):
        result["verdict"] = "skip_tier0"
        _write(out_path, result)
        if notify:
            _telegram(_format_report(result))
        return result

    com_wins = sem_wins = ties = 0
    for task in tasks:
        key = harness.baseline_key(task)
        sem = harness.load_baseline(cache_dir, key)
        if sem is None:
            harness.git_clean(sandbox)
            sem_raw = harness.run_task(
                task.get("prompt", ""),
                sandbox,
                with_tool=False,
                stub=stub_agent,
            )
            sem = {
                "ok": harness.task_fulfilled(sem_raw, task),
                "exit_code": sem_raw["exit_code"],
                "duration_s": sem_raw["duration_s"],
                "transcript": sem_raw.get("transcript", "")[-2000:],
            }
            harness.save_baseline(cache_dir, key, sem)
            harness.git_clean(sandbox)

        reg = harness.register_tool(categoria, tool_slug, repo_url, sandbox)
        com_raw = harness.run_task(
            task.get("prompt", ""),
            sandbox,
            with_tool=True,
            tool_registration=reg,
            stub=stub_agent,
        )
        com = {
            "ok": harness.task_fulfilled(com_raw, task),
            "exit_code": com_raw["exit_code"],
            "duration_s": com_raw["duration_s"],
            "transcript": com_raw.get("transcript", "")[-2000:],
        }
        harness.git_clean(sandbox)

        if com["ok"] and not sem["ok"]:
            delta = "com_wins"
            com_wins += 1
        elif sem["ok"] and not com["ok"]:
            delta = "sem_wins"
            sem_wins += 1
        elif com["ok"] and sem["ok"]:
            delta = "both_ok"
            ties += 1
        else:
            delta = "both_fail"
            ties += 1

        result["tasks"].append(
            {
                "prompt": task.get("prompt"),
                "criterio": task.get("criterio"),
                "sem": sem,
                "com": com,
                "delta": delta,
            }
        )

    if com_wins > 0 and com_wins >= sem_wins:
        result["verdict"] = "helps"
    elif sem_wins > com_wins:
        result["verdict"] = "no_help"
    elif com_wins == 0 and sem_wins == 0 and any(t["delta"] == "both_ok" for t in result["tasks"]):
        result["verdict"] = "no_delta"
    else:
        result["verdict"] = "inconclusive"

    result["summary"] = {"com_wins": com_wins, "sem_wins": sem_wins, "ties": ties}
    _write(out_path, result)
    if notify:
        _telegram(_format_report(result))
    return result


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _format_report(result: dict) -> str:
    lines = [
        f"AutoLab: `{result.get('tool_slug')}` ({result.get('categoria')})",
        f"Veredito: *{result.get('verdict')}*",
    ]
    if result.get("tier0"):
        lines.append(f"Tier0: {result['tier0'].get('method')} ok={result['tier0'].get('ok')}")
    for i, t in enumerate(result.get("tasks") or [], 1):
        lines.append(
            f"{i}. {t.get('delta')}: SEM={'ok' if t['sem']['ok'] else 'fail'} "
            f"COM={'ok' if t['com']['ok'] else 'fail'} ({t.get('prompt', '')[:60]})"
        )
    return "\n".join(lines)


def _telegram(text: str) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        logger.info("Telegram skip: TELEGRAM_BOT_TOKEN/CHAT_ID ausente")
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = json.dumps({"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=15)
    except (urllib.error.URLError, TimeoutError) as exc:
        logger.warning("COD_AUTOLAB_RUN: telegram failed: %s", exc)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="AutoLab evaluate (COM vs SEM)")
    p.add_argument("--tool-slug", required=True)
    p.add_argument("--categoria", required=True)
    p.add_argument("--repo-url", default="")
    p.add_argument("--tasks", default="", help="JSON list of {prompt,criterio}")
    p.add_argument("--tasks-file", default="", help="arquivo com JSON de tasks (alternativa a --tasks)")
    p.add_argument("--sandbox", default="sandbox")
    p.add_argument("--cache-dir", default=".baseline-cache")
    p.add_argument("--out", default="result.json")
    p.add_argument("--stub-agent", action="store_true", help="nao chama cursor-agent (CI local)")
    p.add_argument("--no-notify", action="store_true")
    args = p.parse_args(argv)

    try:
        if args.tasks_file:
            raw = Path(args.tasks_file).read_text(encoding="utf-8")
        else:
            raw = args.tasks or "[]"
        tasks = json.loads(raw)
        if not isinstance(tasks, list):
            raise ValueError("tasks deve ser lista JSON")
    except (json.JSONDecodeError, ValueError, OSError) as exc:
        logger.error("COD_AUTOLAB_RUN: tasks invalidas: %s", exc)
        return 2

    evaluate(
        tool_slug=args.tool_slug,
        categoria=args.categoria,
        tasks=tasks,
        repo_url=args.repo_url,
        sandbox=Path(args.sandbox),
        cache_dir=Path(args.cache_dir),
        out_path=Path(args.out),
        stub_agent=args.stub_agent,
        notify=not args.no_notify,
    )
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    raise SystemExit(main())
