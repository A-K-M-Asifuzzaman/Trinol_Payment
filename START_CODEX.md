# Start Codex

You are working in the GitHub repository `A-K-M-Asifuzzaman/Trinol_Payment` on branch `main`.

Read `MASTER_PROMPT.md` completely before making implementation decisions.

Run first:
```bash
pwd
git status
git remote -v
git branch --show-current
git log --oneline -10
```

Then:
1. Inspect the repository.
2. Create `docs/IMPLEMENTATION_PLAN.md` and `docs/DECISIONS.md`.
3. Build the monorepo defined in MASTER_PROMPT.md.
4. Implement Phase 0 completely.
5. Run formatter, lint, type checks, tests/build checks.
6. Fix failures.
7. Update docs.
8. Inspect `git diff` and `git diff --check`.
9. Commit completed logical work.
10. Push to `origin main`.
11. Continue immediately to the next phase.

P0 is specifically personal-MFS-account transaction confirmation through authenticated authorized Android-device observations. Do not require official merchant APIs and do not call this official provider verification.

You may create/refactor files, install dependencies, write migrations/tests/CI/Docker/Android/Next.js/FastAPI code and run commands. Do not ask routine implementation questions. If real provider/device access is blocked, implement safe adapters and simulator and continue.

Do not stop after planning or scaffolding. Build and validate the working system phase-by-phase.

V2 priority: after signed transaction ingestion is stable, implement reference-aware normalization and the Verify → Reserve → Confirm/Consume subsystem before considering matching/payment confirmation production-complete. Read TRANSACTION_VERIFICATION_PHASE.md, REFERENCE_MATCHING.md and WEBHOOK_PRIVACY.md when those phases begin.
