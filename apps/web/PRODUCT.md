# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Inferred from `MASTER_PROMPT.md`: Bangladesh-focused merchants and their finance,
support, development, and operations staff use Trinol Payment to reconcile
authorized device-observed personal MFS transactions with pending orders.

## Product Purpose

Inferred: detect permitted personal-MFS transaction confirmations, reconcile them
deterministically, preserve ambiguous and unmatched payments for review, and notify
merchant systems only after one canonical payment is confirmed.

## Positioning

Inferred: transaction evidence comes from an authorized Android companion and is
signed, deduplicated, matched, reserved, and consumed exactly once. The product does
not claim direct official provider-server verification.

## Operating Context

Inferred: operators monitor pending, matched, unmatched, late, duplicate, and review
queues; inspect reason codes and candidate orders; manually match or reject evidence;
annotate decisions; and reverse an incorrect manual association without deleting
history.

## Capabilities and Constraints

Inferred: multi-tenant test/live isolation, integer BDT amounts, masked customer
data, role-based access, immutable history, signed ingestion, PostgreSQL concurrency,
and explicit `AVAILABLE → RESERVED → CONSUMED` transaction state are mandatory.
Live provider parsing stays gated until authorized physical-device validation.

## Brand Commitments

The existing product name is Trinol Payment. Copy must use “transaction detected,”
“device-observed transaction,” “reconciled,” “matched,” and “payment confirmed.”
Never request or imply access to an MFS PIN or OTP.

## Evidence on Hand

The repository contains the master product brief, phase guides, a working FastAPI
backend, a signed Android companion, and an existing compact checkout interface.
There are no customer logos, testimonials, performance claims, or production
provider endorsements to display.

## Product Principles

- Preserve every legitimate unmatched or late transaction for reconciliation.
- Prefer deterministic evidence and show why a decision was made.
- Enforce money and tenant invariants in PostgreSQL.
- Reveal only the customer data needed for the current task.
- Describe device-observed evidence accurately.

## Accessibility & Inclusion

Inferred: keyboard operation, visible focus, semantic controls, responsive layouts,
and readable status cues that do not depend on color alone are required.
