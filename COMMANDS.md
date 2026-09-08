# Commands

## Existing repository
```bash
git clone https://github.com/A-K-M-Asifuzzaman/Trinol_Payment.git
cd Trinol_Payment
git status
git remote -v
```

Copy this guide pack's files into the repository root, then:
```bash
git add MASTER_PROMPT.md START_CODEX.md GIT_WORKFLOW.md CONTINUE_PHASE.md ANDROID_PHASE.md MATCHING_PHASE.md SECURITY_REVIEW.md PRODUCTION_HARDENING.md
git commit -m "docs: add Codex build guide"
git push origin main
```

## Start Codex interactively
```bash
codex
```
Then tell it:
`Read MASTER_PROMPT.md and START_CODEX.md completely and execute them. Start implementation now.`

## Resume later
```bash
codex
```
Then paste the contents/instruction from `CONTINUE_PHASE.md`.

## Specialist phases
When Android begins, point Codex to `ANDROID_PHASE.md`.
When reconciliation begins, point Codex to `MATCHING_PHASE.md`.
Before release, use `SECURITY_REVIEW.md` and `PRODUCTION_HARDENING.md`.

## V2 phase invocation examples

Inside Codex:

`Read MASTER_PROMPT.md and TRANSACTION_VERIFICATION_PHASE.md. Implement the verify-reserve-confirm transaction subsystem completely, run migrations/tests/lint/type checks, fix failures, update the implementation plan, commit and push.`

`Read MASTER_PROMPT.md and PLUGIN_ECOSYSTEM.md. Implement the next P1 integration only after the public API/webhook contract is stable.`
