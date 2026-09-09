# Security policy and current status

Report vulnerabilities privately to the repository owner. Do not include live API
keys, webhook secrets, access tokens, receiver numbers or raw transaction evidence
in an issue.

The application enforces tenant and application ownership in queries and composite
database constraints. Passwords use Argon2id; refresh credentials, API keys,
invitations and reservation tokens are stored as digests. Device requests use P-256
signatures with method/path/body binding, timestamps and single-use nonces. Payment
confirmation, immutable ledger writes and outbox creation commit atomically.

Receiver and normalized observation values are encrypted. Normal API, log, CSV and
webhook output is masked and excludes raw evidence. Encrypted observation payloads
are erased after `PAYFLUX_SENSITIVE_RETENTION_DAYS` (30 by default); canonical facts,
deduplication hashes and audit outcomes remain.

Production configuration fails closed without strong authentication/encryption
keys, HTTPS public/CORS origins and STARTTLS SMTP. Live checkout and device ingestion
remain disabled until authorized provider parsing is validated on physical devices.
Personal-MFS device observations are not official provider-server verification.
