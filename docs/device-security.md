# Device identity and signed heartbeats

The implemented bridge authenticates authorized device observations. It does not
verify transactions against provider servers. Android collection and transaction
ingestion are separate upcoming phases; the local simulator currently sends only
signed health signals.

An owner/admin with devices.manage creates a five-minute pairing session for an
organization-owned receiver. The response contains a pairing ID, random token,
challenge and configured API URL. Encode this JSON in the future Android QR/manual
pairing UI. Store only the token's SHA-256 hash. Pairing is single-use, row-locked,
and rechecks that the receiver has not been disabled.

Android must generate P-256 ECDSA keys in Android Keystore; private keys never leave
the device. For local tests, scripts/demo_checkout.py generates ephemeral in-memory
keys. Public keys are base64 DER SubjectPublicKeyInfo; signatures are base64 ASN.1
DER ECDSA signatures using SHA-256. Installation IDs, device UUIDs and key
fingerprints cannot be reused to create a second identity.

Pairing signs the following UTF-8 text with LF separators and **no trailing LF**:

```text
payflux-pair-v1
{pairing_id}
{challenge}
{installation_id}
{device_uuid}
{lowercase_sha256_of_canonical_public_key_DER}
```

Heartbeat POST /api/v1/devices/heartbeat includes X-Device-ID, X-Device-Timestamp
(Unix seconds), X-Device-Nonce (16–64 URL-safe characters), X-Device-Signature.
It signs exact raw-body bytes through this envelope, again without trailing LF:

```text
payflux-device-v1
POST
/api/v1/devices/heartbeat
{device_id}
{timestamp}
{nonce}
{lowercase_sha256_of_raw_body}
```

Do not reserialize JSON after signing. Method/path binding prevents reuse at a
different endpoint. Signed endpoints must not introduce unsigned query parameters
with business meaning. Reject revoked identities, signatures outside the configured
300-second clock window, malformed keys and reused nonces. The device row lock
serializes revocation/heartbeat; nonce uniqueness is enforced by PostgreSQL. Old
nonces are removed only after twice the acceptance window has elapsed.

The heartbeat reports bounded queue depth, app/parser versions and background
readiness. A successful ready heartbeat activates pending receivers. Routing also
requires a ready, non-revoked device seen within 120 seconds; ACTIVE receiver status
alone is insufficient. GET /api/v1/devices/time permits clock diagnostics.

Current rate limits aggregate by direct peer: 120 device requests/minute. Production
proxy-aware limits and fleet scaling remain part of hardening. Do not blindly trust
client-supplied forwarded headers. The API example starts with proxy headers disabled.
