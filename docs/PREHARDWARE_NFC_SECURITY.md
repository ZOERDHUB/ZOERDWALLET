# NFC authentication: software scope and safety contract

Status: SOURCE PREPARED, NOT DEPLOYED OR INTEGRATION-TESTED. No card spending is enabled.

## Implemented by this change set
- An authenticated dashboard session **plus current merchant login secret** provisions a card and activates it with a 6-12 digit PIN.
- Provisioning references are opaque, generated with a cryptographic RNG and represented by an HMAC-SHA256 fingerprint in the database. Store the reference securely in suitable card data; do not use a public/manufacturer UID or an easily cloneable UID as the authentication factor.
- Card activation requires the original provisioning reference; a revoked card cannot reactivate.
- A merchant backend API key can resolve **only that merchant's** active card, and check PIN with a database-persisted five-failure/30-minute lockout. PINs are Django password-hashed, not logged or returned.
- Card references are account identifiers only. Even a correct PIN response never grants a signing capability, payment credential, debit permission, or transaction-approval token. The existing send API is restricted to authenticated dashboard sessions in this patch.

## NOT yet implemented; must be completed before financial NFC use
- A unique hardware reader/device trust anchor and cryptographically authenticated channel between a reader, trusted merchant service, and ZOERDWALLET.
- Reader enrollment/revocation, timestamped nonces, anti-replay, and device-level risk limits, based on the actual hardware vendor's capabilities.
- Card challenge-response using a secure element or equivalent cryptographic proof of possession; a static card reference can be copied and is **not** card authenticity.
- Transaction-bound step-up approval: bind merchant, account, destination, exact integer amount, currency/network, expiry and one-use nonce to a customer confirmation. Do not treat a prior PIN check as permission for any future debit.
- Per-card/account daily spend limits, two-person oversight for high-value transfers, immutable audit events and post-send reconciliation.
- Secure PIN entry path resistant to compromised terminal software and shoulder surfing; no PIN stored in browser localStorage or in reader logs.

## Testing before deployment
Run `python backend/manage.py test payments` on a disposable local database after applying the source patch and installing pinned dependencies. Run `python backend/manage.py makemigrations --check --dry-run`; run migration and reversal on a *disposable test DB*, never the live database. Verify collision/idempotency, foreign-merchant isolation, 5-attempt lockout and expiry using time-freezing tests, revoked-card rejection, and API-key cannot send. Hardware integration and real financial operations remain disabled until approved separately.

## Important
This is a preparatory software boundary. Hardware must never be allowed to present its raw UID as a spending permission. Testnet and real-wallet spend tests require a dedicated controlled environment and actual wallet nodes; do not begin by deleting the existing hosted environment.
