# Git Workflow for Codex

Remote: `https://github.com/A-K-M-Asifuzzaman/Trinol_Payment.git`
Branch: `main`

Before each phase:
```bash
git status
git log --oneline -10
git pull --ff-only origin main
```
Only pull when working tree state makes it safe.

After a completed phase:
```bash
# run project-specific formatter/lint/typecheck/tests first
git status
git diff --check
git diff
git add <intentional-files>
git commit -m "<conventional commit>"
git push origin main
```

Rules:
- Never force push.
- Never rewrite published history.
- Never use `git reset --hard` against user work.
- Never commit `.env`, credentials, API secrets, webhook secrets, private device keys or signing keys.
- Do not accumulate the entire product into one final commit.
- Prefer completed logical commits; use WIP only when genuinely necessary.

Suggested commits:
- `chore(repo): initialize Trinol Payment platform`
- `feat(auth): implement organization authentication`
- `feat(receivers): add personal MFS receiver accounts`
- `feat(orders): implement idempotent order lifecycle`
- `feat(checkout): add hosted payment checkout`
- `feat(devices): implement secure Android pairing`
- `feat(android): add companion device application`
- `feat(transactions): add signed transaction ingestion`
- `feat(matching): implement deterministic reconciliation engine`
- `feat(payments): add payment ledger and atomic confirmation`
- `feat(outbox): add transactional event outbox`
- `feat(webhooks): implement signed webhook delivery`
- `feat(dashboard): add merchant payment dashboard`
- `feat(reconciliation): add unmatched payment review`
- `feat(developers): add API keys and simulator`
- `test(security): add tenant and replay protection tests`
- `ci: add GitHub Actions validation`
- `docs(deployment): document production deployment`

Recommended V2 commits:
- feat(transactions): add reference-aware normalization
- feat(verification): add atomic transaction reservations
- feat(verification): add confirm and consume flow
- test(verification): harden transaction concurrency
- feat(integrations): add WooCommerce adapter
- docs(privacy): document normalized webhook policy
