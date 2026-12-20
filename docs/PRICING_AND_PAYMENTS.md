# Pricing and Payments

## Fare model

```
fare = max(min_fare, (base + per_km × distance + per_min × duration) × surge)
```

- **Estimate** uses routed distance/duration and the surge at request time; rider sees
  a range and the surge multiplier before confirming (price transparency + consent).
- **Final fare** uses actual GPS route distance/time, bounded by estimate tolerance
  rules; large deviations (detours) are flagged for review, not silently charged.

## Dynamic (surge) pricing

- Signal per H3 res-7 zone: `ratio = open_requests / idle_drivers`, rolling window.
- Multiplier is a **bounded, smoothed** function of ratio: clamped to zone
  `[surge_min, surge_max]` (e.g. 1.0–3.0), exponential smoothing to avoid oscillation,
  updated every ~30–60 s, with hysteresis so it doesn't flap.
- Surge also raises driver earnings share in the zone (supply incentive), and the
  driver heatmap shows where surge is active.
- Guardrails: surge caps during emergencies/events per policy and regulation; full
  audit log of multiplier inputs for dispute resolution.

## Payment flow

1. At request: validate payment method; optional pre-authorization hold for estimate.
2. At completion: **idempotent charge** keyed by trip id — retries, duplicate webhooks,
   and provider timeouts can never double-charge. Provider webhooks are verified
   (signature) and reconciled against `payments` rows.
3. Wallet balance applies first, remainder to card; cash trips record cash collection
   and driver commission debt.
4. **Refunds** are compensating `payments` rows, never edits; partial refunds supported.
5. **Driver payouts:** earnings accrue per trip (fare − commission + incentives);
   payout batches daily/weekly to bank/wallet with statements; payout failures retry
   with backoff and alert ops.

## Fraud checks in payments

- Velocity limits per card/device/account; stolen-card signals from provider risk APIs.
- Promo abuse: device fingerprint + phone + payment instrument deduplication.
- Chargeback handling: trip evidence bundle (route, timestamps, communications log)
  assembled automatically.
