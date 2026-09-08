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

## Email verification and password reset architecture

Email delivery is not configured in this initial build. Password reset and verified
email claims are deliberately unavailable. The next recovery increment must add
purpose-bound, hashed, expiring, single-use user-action tokens, encrypted delivery
outbox content, a configured email worker, generic non-enumerating request responses,
and atomic password update/session revocation on reset. No debug token may appear
in ordinary API responses or logs. This remains a deployment blocker for public
self-service accounts, recorded in the implementation plan.
