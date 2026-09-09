# Trinol Payment

Trinol Payment is a multi-tenant personal-MFS payment confirmation and reconciliation
platform built around authorized Android device transaction signals. It includes a
FastAPI/PostgreSQL API, Next.js checkout and operations dashboard, an Android
companion, deterministic matching, immutable payment history, signed webhooks, a
test simulator and the server-side `@payflux/sdk`.
Merchant integrations include PHP, Laravel, WordPress, and WooCommerce packages.

See [local setup](docs/development.md), [phase status](docs/IMPLEMENTATION_PLAN.md),
[developer API](docs/developer-api.md), [SDK examples](examples/README.md) and
[security boundaries](docs/security.md).
Deployment uses the reproducible [`render.yaml`](render.yaml) Blueprint and the
[go-live checklist](docs/go-live-checklist.md).

## Product specifications
1. `MASTER_PROMPT.md` — complete product/architecture specification.
2. `START_CODEX.md` — first Codex instruction.
3. `GIT_WORKFLOW.md` — incremental commits/pushes to `A-K-M-Asifuzzaman/Trinol_Payment`.
4. `CONTINUE_PHASE.md` — reusable continuation prompt.

## Critical specialist guides
- `ANDROID_PHASE.md` — secure Android companion/device bridge.
- `MATCHING_PHASE.md` — deterministic reconciliation and concurrency.
- `TRANSACTION_VERIFICATION_PHASE.md` — Verify → Reserve → Confirm/Consume.
- `REFERENCE_MATCHING.md` — transaction/reference-aware matching.
- `WEBHOOK_PRIVACY.md` — normalized signed events without raw-message leakage.
- `PLUGIN_ECOSYSTEM.md` — WooCommerce/WordPress/Laravel/WHMCS/Perfex roadmap.
- `SECURITY_REVIEW.md` — focused security review.
- `PRODUCTION_HARDENING.md` — go-live hardening.
- `COMPETITIVE_UPGRADE.md` — product-level upgrade rationale.
- `COMMANDS.md` — terminal/Codex commands.

## V2 upgrades
V2 strengthens transaction correctness and developer verification with:
- optional provider/payment references as first-class evidence
- `AVAILABLE -> RESERVED -> CONSUMED` transaction state
- atomic transaction reservation
- masked pre-confirmation responses
- irreversible one-time consumption
- reservation TTL/expiry
- automatic matcher sharing the same consume primitive
- enhanced concurrency tests
- normalized privacy-minimized webhooks
- callback-domain allowlists
- metadata limits
- thin plugin/module architecture over the public API

## Non-negotiable product boundary
P0 targets personal MFS receiving accounts and authorized device-observed transaction confirmations. It must not falsely claim official provider-server verification. Never implement OTP/PIN interception, private-app scraping, accessibility abuse or permission bypasses.
