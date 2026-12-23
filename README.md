# PURPOSE.AI

Approval-first purpose, goal, and progress manager for AI agents.
This starter implementation uses only Python's standard library and SQLite.

## What it does

- Drafts a mission, goals, action plan, and success metrics from a purpose.
- Keeps every new agent in `pending_approval` until a human approves it.
- Tracks progress reports from active agents.
- Accepts improvement proposals, but requires a separate human decision.
- Records decisions and changes in an audit log.
- Does **not** execute external actions, change permissions, or grant agents access to tools.

## Requirements

- Python 3.10+
- No third-party packages

## Run locally

```bash
python purpose_ai.py
```

The API listens on `http://127.0.0.1:8080`.

## Optional admin token

For a token-protected local instance:

```bash
# macOS/Linux
export PURPOSE_AI_ADMIN_TOKEN="replace-with-a-long-random-secret"
python purpose_ai.py
```

For Windows PowerShell:

```powershell
$env:PURPOSE_AI_ADMIN_TOKEN = "replace-with-a-long-random-secret"
python purpose_ai.py
```

Send the token as `X-Admin-Token` on every request. Do not expose this
development server directly to the public internet. For deployment, put it
behind HTTPS, a production reverse proxy, proper user authentication, rate
limits, backups, and access controls.

## API quick start

Create a draft:

```bash
curl -X POST http://127.0.0.1:8080/agents \
  -H "Content-Type: application/json" \
  -d '{"name":"Learning Assistant","purpose":"Help learners understand science concepts"}'
```

Copy the returned `agent.id`, then approve it:

```bash
curl -X POST http://127.0.0.1:8080/agents/AGENT_ID/approve \
  -H "Content-Type: application/json" \
  -d '{}'
```

List agents:

```bash
curl http://127.0.0.1:8080/agents
```

Report progress (only after approval):

```bash
curl -X POST http://127.0.0.1:8080/agents/AGENT_ID/progress \
  -H "Content-Type: application/json" \
  -d '{"summary":"Prepared a draft lesson outline","evidence":"lesson-outline-v1"}'
```

Propose an improvement:

```bash
curl -X POST http://127.0.0.1:8080/agents/AGENT_ID/proposals \
  -H "Content-Type: application/json" \
  -d '{"proposal":"Add a glossary to each lesson","rationale":"Progress feedback shows learners need clearer definitions"}'
```

Approve or reject a proposal:

```bash
curl -X POST http://127.0.0.1:8080/agents/AGENT_ID/proposal-decision \
  -H "Content-Type: application/json" \
  -d '{"proposal_id":"PROPOSAL_ID","decision":"approve"}'
```

Read one agent, its progress, and proposals:

```bash
curl http://127.0.0.1:8080/agents/AGENT_ID
```

Read recent audit events:

```bash
curl http://127.0.0.1:8080/audit
```

## API routes

| Method | Route | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/agents` | Create mission draft |
| GET | `/agents` | List agents |
| GET | `/agents/{id}` | Agent, progress, proposals |
| POST | `/agents/{id}/approve` | Human approves draft |
| POST | `/agents/{id}/reject` | Human rejects draft |
| POST | `/agents/{id}/progress` | Record progress report |
| POST | `/agents/{id}/proposals` | Submit improvement proposal |
| POST | `/agents/{id}/proposal-decision` | Human approves/rejects proposal |
| GET | `/audit` | Recent audit log |

## Architecture

`purpose_ai.py` contains a small HTTP API, a purpose-drafting engine,
SQLite persistence, approval gates, and audit events.

The `draft_agent()` function is deliberately a deterministic baseline.
To connect a language model later, replace only the drafting function with
a provider adapter that returns structured JSON. Keep the validation,
approval gates, and persistence outside the model. Treat model output as
untrusted input and validate every field.

## Safety and design guarantees

1. A newly created agent is not active until a human approves it.
2. Progress reports are accepted only for active agents.
3. Mission changes are proposals, not automatic updates.
4. Approving a proposal records authorization; it does not execute a change.
5. This starter has no shell, browser, email, payment, file-editing, or other
   external action tools.
6. The audit log records draft creation, approvals, rejections, progress,
   and improvement proposals.

## Important limitation

This is a working local backend prototype, not a deployed multi-user service
and not a conscious AI. It gives agents assigned objectives and a governance
workflow. It does not create subjective desires, self-awareness, or an
independent inner purpose.
