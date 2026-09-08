# Authentication and organization access

Registration atomically creates a user, organization, owner membership and session.
Passwords use Argon2id. JWT access tokens last 15 minutes and are checked against
database session state on each request. Set PAYFLUX_JWT_SECRET to at least 32 random
characters; authentication fails closed with AUTH_NOT_CONFIGURED when absent.

Refresh secrets are shown once and stored only as SHA-256 hashes. Rotation marks the
old session used and creates a new session in its family. Reuse revokes the entire
family, including its access tokens. User row locks serialize refresh and logout.
Clients must serialize refresh calls; concurrent use of an old token intentionally
revokes that family. Logout-all revokes every currently issued session.

Bearer access tokens belong in memory or a secure server session. The future web
client must keep refresh tokens in HttpOnly Secure cookies behind its server-side
API layer, with origin/CSRF checks; never use localStorage for refresh tokens.

Organization IDs in URLs are selectors, never authorization. Every request derives
the authenticated user and checks membership before accessing scoped resources.
Applications are either test or live. Unknown capabilities fail closed.

Invitations expire in 48 hours, use hashed single-use secrets and bind to the target
email. The authorized inviter receives the token once for manual delivery to that
email. Accepting an invitation does not overwrite an existing membership's role.

Auth rate limits use PostgreSQL atomic counters (20 attempts per direct peer per
minute). Configure trusted reverse proxies before enabling forwarded IP handling.
All bodies are bounded at 64 KiB; invalid values are not echoed in errors.

## Email verification and password reset

POST `/api/v1/auth/reset/request` or `/verify/request` with an email address.
Both return the same 202 response for eligible, missing and recently requested
accounts. Requests are rate limited, with a two-minute per-account cooldown.
The worker emails a code; it never appears in an ordinary API response or log.
POST `/reset/confirm` with token/password, or `/verify/confirm` with token.
Codes are purpose-bound, hashed, single-use and expire after 30 minutes.
Reset revokes all sessions and outstanding reset codes atomically. Login, refresh,
reset and session revocation serialize on the user row. `/me` reports email_verified.

Run `python -m payflux.email_worker` with the SMTP settings in `.env.example`.
The transactional email queue encrypts destination and content with the data key.
Workers use PostgreSQL SKIP LOCKED and bounded SMTP timeouts, retry transient
failures with backoff, discard expired/used actions, and erase delivered content.
Delivery is at least once: a crash after SMTP acceptance may resend the same code;
the code remains consumable once. STARTTLS with certificate validation is required
except for a localhost mail sink. No external email was sent during validation.
A real SMTP service and its sender-domain configuration remain deployment inputs.
