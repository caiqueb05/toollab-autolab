# sesc-toollab-autolab

Executor efêmero do **AutoLab** — a avaliação automática de ferramentas de IA
descoberta pelo bot [sesc-ia-instagram-bot](https://github.com/caiqueb05/sesc-ia-instagram-bot).

Disparado pelo bot via `workflow_dispatch`. Cada job roda num runner
descartável do GitHub Actions (isolamento por design; nada sensível do time
entra aqui) e:

1. clona um repo-sandbox realista;
2. instala a ferramenta sob avaliação;
3. registra a ferramenta num **agente real** (`cursor-agent`) — MCP / API / CLI;
4. roda tarefas de dev geradas pelo modelo **M7**, COM e SEM a ferramenta;
5. mede o delta (tarefa cumprida?, turns, latência) → veredito automático;
6. reporta no Telegram e devolve `result.json` (alimenta o M7).

Custo marginal ~zero: compute grátis (repo público), driver na assinatura
Cursor, Claude API desligado por padrão. Ver `specs/002-autolab-modelo/` no
repo principal.

> **Em construção.** Estrutura do harness chega pela feature 002 (fase 4).
