# toollab-autolab

Executor efêmero do **AutoLab** — avaliação automática de ferramentas de IA
descobertas pelo bot [`toollab-bot`](https://github.com/caiqueb05/toollab-bot).

Disparado via `workflow_dispatch` (`evaluate.yml`). Cada job:

1. usa o `sandbox/` (Python + pytest);
2. **Tier 0** (sem LLM): `--help` / `mcp list-tools` / ping — filtra lixo de graça;
3. **Tier 1**: `cursor-agent` roda cada tarefa **SEM** (baseline cacheado) e **COM** a ferramenta;
4. grava `result.json` (artifact) e notifica no Telegram se secrets existirem.

## Secrets (Settings → Secrets and variables → Actions)

| Secret | Uso |
|--------|-----|
| `CURSOR_API_KEY` | driver Tier 1 (obrigatório p/ avaliação real) |
| `CLAUDE_CODE_OAUTH_TOKEN` | fallback Claude (assinatura; opcional) |
| `TELEGRAM_BOT_TOKEN` | relatório final |
| `TELEGRAM_CHAT_ID` | chat do relatório |

```bash
gh secret set CURSOR_API_KEY -R caiqueb05/toollab-autolab
gh secret set CLAUDE_CODE_OAUTH_TOKEN -R caiqueb05/toollab-autolab
gh secret set TELEGRAM_BOT_TOKEN -R caiqueb05/toollab-autolab
gh secret set TELEGRAM_CHAT_ID -R caiqueb05/toollab-autolab
```

Sem `CURSOR_API_KEY`, o workflow roda com `--stub-agent` (valida o pipeline, sem custo).

## Local

```bash
pip install -r requirements-dev.txt
pytest -q
python scripts/evaluate.py --tool-slug demo --categoria cli \
  --tasks '[{"prompt":"adicione docstring em greet","criterio":"docstring presente"}]' \
  --stub-agent --no-notify
```

## Layout

```
sandbox/                 # projeto-alvo do agente
scripts/harness.py       # Tier 0 + cursor-agent + git clean
scripts/evaluate.py      # orquestração → result.json
.github/workflows/evaluate.yml
```
