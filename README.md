# Trinol Payment — Codex Prompt Guide V2

Implementation has started. See [local setup](docs/development.md),
[current phase status](docs/IMPLEMENTATION_PLAN.md), and
[security limitations](docs/security.md). The initial API supports accounts,
organizations, applications, personal receivers, idempotent orders, test hosted
checkout, account recovery, and signed device pairing/heartbeats. The Android
companion supports secure pairing and an encrypted offline test queue. Actual
payment ingestion and confirmation remain the next phases.

This package is the full implementation guide for Trinol Payment: a multi-tenant personal-MFS payment-confirmation and reconciliation platform centered on authorized Android device transaction signals.

## Start here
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
