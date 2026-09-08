Read `MASTER_PROMPT.md` and `docs/IMPLEMENTATION_PLAN.md` completely.

Inspect the current repository and `git status`. Run existing tests, lint and type checks first and fix regressions before adding new work.

Continue from the FIRST incomplete phase. Implement it completely, integrate it with previous phases, validate it, update `IMPLEMENTATION_PLAN.md` and `DECISIONS.md` where needed, inspect the diff, commit a logical completed change, push to `origin main`, then continue.

Do not stop after describing what should be done. Make the changes and validate them. Do not bypass Android/provider security restrictions; use the simulator/safe adapter when real access is unavailable.

If the current phase touches transaction verification, also read TRANSACTION_VERIFICATION_PHASE.md and REFERENCE_MATCHING.md. If it touches webhook payloads, read WEBHOOK_PRIVACY.md. If it touches integrations, read PLUGIN_ECOSYSTEM.md.
