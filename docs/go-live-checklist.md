# Go-live checklist

- Use managed PostgreSQL with encrypted backups and tested point-in-time recovery.
- Replace the Blueprint's disposable free plans with approved production plans.
- Store JWT, Fernet, SMTP, API-key and webhook secrets in the deployment secret
  manager; keep the Fernet key with the backup recovery material.
- Configure HTTPS API/web origins, a narrow HTTPS CORS allowlist, STARTTLS SMTP and
  trusted reverse-proxy source addresses.
- Apply all Alembic migrations before routing traffic; run `/ready` afterward.
- Run Ruff, mypy, pytest, npm audit, web builds, Android tests/lint/APK build and the
  disposable-environment k6 plan at the intended capacity.
- Confirm API-key scopes, expiration, rotation and revocation; rotate webhook secrets
  and verify exact-byte signatures and stable event-ID idempotency in the merchant.
- Verify encrypted-observation erasure and backup retention meet the organization's
  policy. Test restoration with the matching encryption key.
- Keep the simulator test-only. Keep live personal-MFS ingestion disabled until
  provider policy, Android permission/distribution rules, authorized message samples
  and physical-device parsing are approved and validated.
- Configure monitoring for readiness, worker dead letters, webhook failure, device
  availability, database capacity and backup failures.
- Run the disaster-recovery drill, record approved RPO/RTO, and verify the restored
  database with the matching Fernet key before deleting the isolated copy.
