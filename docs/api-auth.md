# API authentication

Merchant calls use an application API key in the `Authorization: Bearer` header.
Create separate `pf_test_` and `pf_live_` keys and grant only the scopes a service
uses. Keys inherit one organization, application and environment; callers cannot
override that scope with request data.

The plaintext key is returned once. Store it in a server-side secret manager, never
browser code, mobile apps, URLs or source control. Rotate by creating a replacement,
deploying it, confirming traffic in API logs and revoking the old key. Expired or
revoked keys fail with `API_KEY_INVALID`; insufficient scopes fail with
`API_KEY_SCOPE_REQUIRED`.
