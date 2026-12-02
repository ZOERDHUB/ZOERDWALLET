# ZOERDWALLET NFC card identification: implementation scope

This change introduces **account-linked card identification**, **not card-authorized spending**.

## API (all responses report `payments_enabled: false`)

- `GET /api/v1/cards/`: merchant dashboard session only, list own cards. Returns no card identifier.
- `POST /api/v1/cards/`: dashboard session and current merchant login secret; input `alias`, `login_key`. Generates an opaque `zc_...` provisioning reference returned **once**. Status `pending`.
- `POST /api/v1/cards/{id}/activate/`: dashboard session and login secret; input `provisioning_reference`, `login_key`. Validates the reference against the stored HMAC, then marks `active`.
- `POST /api/v1/cards/{id}/revoke/`: dashboard session and login secret. Revocation is terminal; replacement requires a new card.
- `POST /api/v1/cards/resolve/`: merchant-scoped server-side **API key only**. Input `card_reference`; returns card ID/alias and identification status only for own active cards. Do **not** call from a public ATM browser, store the API key in hardware, or expose card references in logs.

## Security properties

- Backend generates high-entropy random references. Card identifiers are not wallet seeds, private keys, login keys, or withdrawal authority.
- Only a keyed HMAC digest of the reference is persisted; the one-time reference is displayed at provisioning and should be written to suitable NFC hardware using an authenticated issuer workflow.
- HMAC is keyed with Django's existing `SECRET_KEY`. Rotating that key without a controlled migration will invalidate issued cards. Plan a separate card-pepper/key-rotation mechanism before production issuance.
- Card activation is owner-authenticated but **does not cryptographically attest to a genuine physical card**. The hardware supplier must specify card technology, anti-cloning features, and reader threat model.
- No PIN verification endpoint or debit endpoint is implemented. A secure PIN/second-factor, anti-replay challenge, limits, device authentication, transaction signing policy, rate limiting by card/reader, and dispute handling require separate design and tests.
- Existing wallet spending endpoints are unchanged. No source of funds is touched by this feature.

## Required tests

```
python backend/manage.py check
python backend/manage.py makemigrations --check --dry-run
python backend/manage.py migrate --noinput  # disposable local database only
python backend/manage.py test payments.test_nfc -v 2
python backend/manage.py test payments -v 2
```

**Do not enable live NFC debits or deploy this change based only on syntax checks.** These changes must be reviewed, tested with Django and the actual NFC hardware, then integrated behind the existing production security boundary.

## Spending permission hardening

The pre-existing `POST /api/v1/sends/` could be reached by either a dashboard session
or an integration API key. This change restricts the `Sends` view to `DashboardOnly`.
An API key used by Private Bill for payment request creation must **not** become
an unrestricted way to spend the merchant's wallet funds. This may break integrations
that relied on API-key-initiated sends: migrate them to a distinct, authenticated,
transaction-specific spending authorisation flow after review, not by removing this guard.

Regression test: `python backend/manage.py test payments.test_send_permissions -v 2`.
