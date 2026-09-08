# Codex Guide — Reference-Aware Matching

Add `provider_reference` / `payment_reference` as optional normalized evidence.

Never assume a reference is globally unique. Scope by tenant/application/provider/receiver/time and combine with amount/sender when necessary.

Matching priority where data exists:
- canonical transaction ID uniqueness
- tenant + receiver ownership
- exact provider reference
- exact amount
- sender match
- eligible order state
- time proximity

Contradictory evidence must not be hidden by a high score. Ambiguity goes to manual review.

Generate short public-safe checkout references only when the provider/payment UX supports reference entry. Do not encode phone numbers, internal DB IDs or secrets.

Add collision and ambiguity tests.
