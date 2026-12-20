# Security

## Authentication and authorization

- Phone OTP + device binding for riders/drivers; short-lived JWT access tokens,
  rotating refresh tokens with reuse detection; admin SSO + MFA.
- RBAC scopes: rider, driver, ops, admin, support (least privilege, support sees masked
  phone numbers, proxied calls/SMS so real numbers are never exposed).
- Every trip/payment read checks ownership; ids are UUIDs, never sequential.

## Privacy

- Location is sensitive PII: encrypted in transit (TLS 1.3) and at rest; precise driver
  location shared with rider only during an active trip; history retention limited
  (see DATA_MODEL), access logged.
- Data minimization: analytics uses aggregated/anonymized location; exports are
  approval-gated and audited. Regional data-residency by city home region.

## Abuse and fraud

- **Fake GPS:** ingest validation (speed/jump/teleport), device attestation, emulator
  signals, route plausibility vs road network; flagged drivers lose dispatch priority
  pending review.
- **Collusion / fake trips:** rider-driver pair frequency, circular routes, payment
  instrument reuse across accounts.
- **Account abuse:** OTP rate limits, device fingerprinting, promo deduplication,
  velocity limits on requests/cancellations.
- **Safety:** pickup code, trip sharing with live link, emergency button with ops
  escalation, in-trip audio/recording only where legal and consented.

## Platform security

- Secrets in a managed vault, rotated; no secrets in code or images.
- Signed webhooks (payments), replay protection, idempotency everywhere money moves.
- Rate limiting + WAF at gateway; dependency and container scanning in CI; audit log
  (append-only) for admin/support actions and pricing changes.
- Pen tests and a responsible-disclosure program before scale launches.
