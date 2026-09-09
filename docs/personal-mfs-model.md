# Personal MFS model

Trinol Payment reconciles structured transaction evidence observed on a merchant's
authorized Android device for a personal receiving account. It does not connect to
or impersonate an official provider API. A recent signed device heartbeat is
required before a receiver can be offered at checkout.

The device sends normalized facts such as provider, amount, sender maskable digits,
provider transaction/reference identifiers and occurrence time. It must never send
OTP, PIN, password, contacts, inbox history or private application data. The server
deduplicates strong identities, holds ambiguous or contradictory evidence for
review, and confirms money only through the shared atomic consume service.

Live ingestion stays disabled until the provider policy, Android permission and
distribution route, authorized samples, parser behavior and physical-device tests
are approved. Test applications use fixture parsers and the simulator only.
