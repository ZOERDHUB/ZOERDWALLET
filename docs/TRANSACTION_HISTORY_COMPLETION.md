# Transaction history: verified scope and outstanding work

## Source verified 2026-12-01 (ZOERDHUB/ZOERDWALLET main at 65f5db3)

`backend/payments/ledger.py` combines mined deposit observations with Django's locally stored send journal. The dashboard `TransactionsPage.tsx` renders direction, amount, transaction ID, request/block timestamp, status, recipient, memo and network fee. `backend/payments/export.py` streams a CSV. Deposit confirmation count is computed from the most recent local scanned height. Incoming memos are persisted by `payments.sync`; outgoing memos are copied from `SendRequest`. These are genuine implemented features.

### Unsupported claims that must NOT be made

- A send marked `broadcast` is NOT confirmed mined or final. API outgoing transaction timestamps currently come from local request creation, not block time.
- Current API `fee_zatoshis` values are null and `fee_verified=false`. Do not show 0 ZEC or invent a fee. The dashboard correctly says `Not verified`.
- Desktop-only sends are not automatically reconciled into the Django merchant ledger.
- The latest complete local wallet scan is not a proof of globally current network tip. When `WalletSync` is stale, confirmation displays may be outdated.
- Received mined outputs can be reversed by chain reorganizations, and must remain in audit history; these are not automatically fiat-settled.

## Necessary implementation work for full history

1. Extend pinned Rust wallet-service to emit a normalized **wallet-owned outgoing transaction observation**: `merchant_id`, `txid`, signed status (created / submitted / mined / expired / replaced / uncertain), block height and time where verified, exact integer ZEC amount and observed network fee where the SDK truly reports it. The service must distinguish unconfirmed transaction construction costs from a verified miner fee. Never trust caller-supplied fee/status.
2. Persist observation identity + sync height with rollback semantics in Django, like current received `Deposit` records; reconcile Django `SendRequest` by wallet-service request ID and txid. Ensure out-of-band desktop sends are either ingested or explicitly excluded from merchant history.
3. Derive confirmation count from the observed tip and mined height and introduce a configurable settlement threshold. Do not equate `broadcast` or one observed block with fiat payout approval.
4. Keep fee unknown as `null` if the SDK cannot provide an authoritative amount. Unverified cost estimates must be separately labeled.
5. Record and show memos only when available, including shielded outputs, and protect against leakage across merchants.
6. Regression tests: incoming, outgoing, self-transfer, multi-output and memo-bearing transactions, empty memo, reorg/reappearance, failed/uncertain broadcast and concurrent replay. Test actual `zcash_client_sqlite` schema and a controlled testnet/lightwalletd instance. Verify UI, API and CSV consistency.

This feature is NOT marked complete. The included `test_history_semantics.py` protects existing truthful behavior while the service-side transaction observation implementation is still outstanding. A live Zcash test before production release is indispensable.
