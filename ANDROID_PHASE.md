# Android Specialist Prompt

Focus on the Android companion app in `MASTER_PROMPT.md`.

Critical constraints:
- Personal MFS accounts are the P0 target.
- Private device key remains in Android Keystore.
- Pairing uses short-lived QR/manual challenge and public-key registration.
- Critical transaction events are signed with timestamp + nonce + body hash.
- Offline events persist in Room and retry via WorkManager.
- Provider parsing uses isolated, versioned parsers and sanitized fixtures.
- Do not collect OTP, PIN, passwords, contacts, unrelated messages or entire inbox history.
- Do not implement permission bypasses or AccessibilityService abuse.
- Development must work with sanitized fixtures and simulator events even without real provider/device access.

Build screens: Welcome, Pair Device, QR Scanner, Pair Confirmation, Home, Recent Transactions, Upload Queue, Provider Status, Diagnostics, Privacy, Settings.

Diagnostics: connectivity, pairing, clock drift, background/battery restrictions, heartbeat, last upload, queue size, parser versions.

Implement parser/unit tests and Android build checks. Fix failures, update implementation docs, commit and push completed work.

## V2 additions
Extract provider/payment reference when and only when it is present in the legitimate provider transaction confirmation format. Treat it as optional normalized metadata and version parser behavior.

Do not upload raw source message by default. Prefer structured fields + source hash. Keep sanitized parser fixtures for reference-bearing and reference-free messages.
