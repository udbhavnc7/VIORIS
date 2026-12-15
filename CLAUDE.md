# CLAUDE.md — Project Context for Vioris

Read this before touching any code. This file is your persistent memory of what Vioris is — re-read it if you're ever unsure why a constraint exists.

## What I'm building

**Vioris** — a private, voice-first personal operating agent (a real-life JARVIS, not a chatbot). It wakes on a phrase or clap pattern, understands spoken requests, plans multi-step tasks, controls my laptop, reads/drafts across my accounts, and is remotely supervisable from my phone. It is NOT allowed to feel like "an app with an AI chat box bolted on" — the agent operates the computer and accounts directly, through a planned, permission-gated, verified action loop.

## The one rule everything else derives from

> **Vioris may observe broadly. It must act narrowly. It must never act invisibly.**

If you ever write code that lets a step execute (send/pay/delete/publish/install/shutdown) without going through the permission engine and producing an audit event, that's a bug regardless of how the feature request was phrased.

## The core loop (implement this shape everywhere)

```
Listen → Understand → Clarify → Plan → Risk-classify each step →
Show approval (if execute/critical) → Execute → Verify → Report →
Remember (only with permission)
```

## Permission tiers (non-negotiable, see docs/03-permissions-and-security.md for full detail)

| Tier | Meaning | Confirmation |
|---|---|---|
| Observe | Read-only, no state change | None |
| Prepare | Drafts/stages something, nothing external happens | Shown, not sent |
| Execute | Externally visible action | Explicit approval + diff card |
| Critical | Money, deletion, credentials, publishing, irreversible | Approval + second factor + cooldown |

A tool's risk tier is registered **statically** in a permission registry — never decided at runtime by the LLM. The LLM proposes plans; the permission engine is the sole source of truth on whether execution pauses.

## Full documentation (read the relevant one before starting each phase)

- `docs/01-prd-and-personas.md` — requirements, personas, acceptance criteria
- `docs/02-architecture.md` — modules, multi-agent design, data model, API surface, repo layout, stack
- `docs/03-permissions-and-security.md` — permission matrix, threat model, security requirements
- `docs/04-feature-catalog.md` — full feature backlog, tagged by risk tier
- `docs/05-roadmap-and-prompts.md` — phase-by-phase build plan (we build in this order, phase by phase, never skip ahead)
- `docs/06-ui-design-system.md` — Figma/Stitch design direction
- `docs/07-business-and-gtm.md` — business context (not needed for early build phases)
- `SECURITY.md` — non-negotiables + PR review checklist
- `CONTRIBUTING.md` — what every new tool/connector/agent must ship with

## Cost & access constraints (non-negotiable — read docs/08-free-stack-and-remote-access.md)

- **This must run at $0 ongoing cost.** No paid API tiers by default. Use local/open-source components (Ollama for the LLM, local Whisper, Piper TTS, openWakeWord) instead of hosted paid services. A free-tier hosted LLM (e.g., Gemini free tier) may be used only as an occasional fallback, never as the default path.
- **Everything runs on my laptop, not a rented cloud server.** There is no paid always-on hosting in this project.
- **Phone-to-laptop access uses Tailscale** (free private mesh network) — never a custom relay server, never an open inbound port on the laptop. If you're implementing anything under Phase 5 (Phone Control Center), target reachability over the Tailscale network, not the public internet.
- **No server-initiated phone calls in v1** — Twilio-style telephony costs money per minute. Delegated calling in v1 means drafting the script and handing off to the phone's native dialer, not an autonomous call.
- **Hosted LLM failover is opt-in** — the planner defaults to local Ollama. Groq/OpenRouter/Gemini free tiers are only chained in when `VIORIS_LLM_FALLBACKS=1`; an API key alone is not consent to send transcripts off the laptop.

## Tech stack (match my existing toolkit, don't introduce new frameworks without asking)

Backend/orchestration: FastAPI (Python) · Task queue: Celery + Redis · DB: PostgreSQL + pgvector (all self-hosted, local) · Mobile: Flutter · Browser automation: Playwright · LLM core: **local via Ollama**, free-tier hosted model as occasional fallback only · STT: Whisper (local) · TTS: Piper (local) · Wake word: openWakeWord (local) · Remote access: Tailscale · Realtime: WebSocket over the Tailscale private network

## Current build phase

The **working v1 local preview is complete**: phases 1–10 of `docs/05-roadmap-and-prompts.md` run end to end, plus the post-roadmap capabilities already shipped (proactive-call pipeline, plan explainability, kill-phrase preemption, and approved Gmail reactions/replies).

Current state, in short:

- 51 statically registered tools across Observe / Prepare / Execute / Critical; the registry is the sole authority on risk.
- The loop runs locally: plan → static classification → diff card → approval → execute → verify → hash-chained audit.
- Demo connectors are the default runtime. Real Gmail is opt-in and read-only by default; Gmail write scopes (`gmail.modify`, `gmail.send`) are requested explicitly and only used by the separate `GmailWriteConnector`. Real Google Calendar is opt-in (`--calendar`), scoped to `calendar.readonly`, and exposed through gateway `/v1/calendar/*` routes; it has no write path. Calendar OAuth client credentials resolve through `packages/shared/oauth_credentials.py` (env wins, gitignored `<service>_credentials.json` fallback, corrupt file fails closed), shared with Gmail and the launcher.
- Gmail `react` and `send_reply` are **Execute** tier with approval-ledger verification and idempotent replay. React maps to reversible label changes; reply sends an RFC822 message. In demo mode both refuse honestly instead of claiming delivery.
- Proactive calls compose their digest from connected connectors via `DialogueOrchestrator`. The old scripted driving demo is opt-in (`{"demo": true}`) and demo contacts are no longer seeded by default.
- User-defined call triggers (`time` at HH:MM, `task_completed` by request substring) live in `VIORIS_DATA_DIR/call_triggers.json`. `due()` is pure; `mark_fired()` runs only after a call is created, and a trigger consumes only itself — never the daily digest slot.
- A ring pushes a full-screen in-app call to the paired phone (`apps/mobile_app/lib/call_screen.dart`). It is text-first and uses the same gateway session as the web console; `POST /v1/call/{id}/end` closes it and clears call-scoped trust/context.
- Contacts and people memories carry a `relationship` field. `Contact.matches()` normalises "my wife"/"the spouse" (with synonym groups) at 0.9 — above name substrings (0.8), below explicit aliases (0.95). `priority` now round-trips through save/load, and "tell my wife …" resolves to the right contact without an alias.
- The permission engine has a call-session trust envelope (10k): the pipeline registers `dialogue.trust` when a call starts and clears it on end; `PermissionEngine.classify()` returns `verified_call_session` when Execute actions can proceed in a voiceprint-verified session. Critical tools still report `requires_second_factor=True` and are re-confirmed per action.
- A confirmed call action (`message` → `system.send_message`, `react` → `gmail.react`, `reply` → `gmail.send_reply`) is queued through the task runner as an explicit step; the task runner re-classifies it and Execute-tier steps stop at the approval gate. The spoken response says "waiting for your approval" — a call confirmation never auto-approves or claims delivery. Unmapped action types are refused honestly (`send_mail` says there is no send-new-mail tool, only replies). Gmail has no emoji reactions, so only 👍 → `acknowledge` and ❤️ → `star` are prepared; other emoji and emails without a message id are refused without changing anything. Email replies require explicit email/mail wording plus the digest item's thread id, return address, and subject; a bare "reply to Disha" keeps the messaging path. The pipeline tracks the pending approval id, so a spoken or button "approve"/"no" resolves that exact approval; Critical tools still require their second factor and a 403/409 is reported back, never bypassed.
- 10b bidirectional call audio (Phase 8.5): phone → gateway WS `call_audio` (base64 PCM16), gateway → phone `voice_response` + `tts` (base64 PCM16) via Piper (`packages/shared/tts.py`), gateway → planner via `packages/shared/stt.py` (WhisperSTT, moved to packages/shared, re-exported by apps/desktop_agent).
- `MigrationRunner` (Phase 9.2) executes migrations through asyncpg against Postgres (`VIORIS_DB_URL`), with `run_pending()` applying all pending versions; the in-memory stub path remains for tests without a DB.
- Background step execution (Phase 9.1) is opt-in via `VIORIS_TASK_QUEUE=celery`: `services/task_runner/app/background.py` enqueues a Celery task over local Redis and the worker (`celery -A services.task_runner.app.background:celery_app worker`) drains runnable steps through the same `TaskManager`. The worker re-checks the frozen registry and approval ledger; a queued step never approves itself. The default `inline` mode is unchanged and needs no broker.

Do not add a new capability without going through the permission registry, audit events, and tests. When in doubt about ordering, follow `docs/05-roadmap-and-prompts.md`; the remaining work is incremental capability depth, not new phases.

## Working style

- One capability per prompt/session — don't bundle multiple phases into one change.
- Every new tool ships with: input schema, output schema, static risk classification, audit events, failure behavior, and tests (see `CONTRIBUTING.md`).
- Prefer compact, direct implementations over over-engineered abstractions — but never compact at the expense of the permission/audit layer.
- If a request would make a tool bypass the permission engine "just this once for convenience," stop and flag it instead of implementing it.
