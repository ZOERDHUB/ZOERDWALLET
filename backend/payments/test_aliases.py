from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework.throttling import ScopedRateThrottle

from .models import Credential, WalletAlias, RecurringPayment


@override_settings(SECURE_SSL_REDIRECT=False)
class AliasRecurringTests(APITestCase):
    def setUp(self):
        throttle_patch = patch.object(ScopedRateThrottle, 'THROTTLE_RATES', {**ScopedRateThrottle.THROTTLE_RATES, 'auth': '10000/min'})
        throttle_patch.start()
        self.addCleanup(throttle_patch.stop)
        self.a = get_user_model().objects.create_user(username="alice-recurring")
        self.b = get_user_model().objects.create_user(username="bob-recurring")
        _, self.session_a = Credential.issue(self.a, "dashboard", "session")
        _, self.session_b = Credential.issue(self.b, "dashboard", "session")
        _, self.api_a = Credential.issue(self.a, "api", "api")
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + self.session_a)
        self.alias = WalletAlias.objects.create(owner=self.b, handle="bob_wallet")

    def future(self):
        return (timezone.now() + timedelta(days=2)).isoformat()

    def payload(self):
        return {"recipient_alias": "bob_wallet", "label": "Rent for Bob",
                "amount_zatoshis": "100000", "frequency": "monthly",
                "next_run_at": self.future(), "enabled": True}

    def test_alias_unique_and_login_only(self):
        response = self.client.post("/api/v1/aliases/", {"handle": "My_Pay"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["handle"], "my_pay")
        self.assertEqual(self.client.post("/api/v1/aliases/", {"handle": "bob_wallet"}, format="json").status_code, 409)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + self.api_a)
        self.assertEqual(self.client.get("/api/v1/aliases/").status_code, 403)

    def test_alias_resolution_does_not_disclose_wallet_credentials(self):
        response = self.client.post("/api/v1/aliases/resolve/", {"handle": "@bob_wallet"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["requires_fresh_request"])
        self.assertIsNone(response.data["payment_address"])
        self.assertNotIn("owner", response.data)

    def test_schedule_create_edit_delete_and_no_automatic_send(self):
        with patch("payments.provider.send_zec") as send:
            response = self.client.post("/api/v1/recurring-payments/", self.payload(), format="json")
            self.assertEqual(response.status_code, 201)
            self.assertTrue(response.data["requires_approval"])
            pk = response.data["id"]
            changed = {**self.payload(), "label": "Updated", "enabled": False}
            self.assertEqual(self.client.put(f"/api/v1/recurring-payments/{pk}/", changed, format="json").status_code, 200)
            self.assertEqual(self.client.get("/api/v1/recurring-payments/").data[0]["label"], "Updated")
            self.assertEqual(self.client.delete(f"/api/v1/recurring-payments/{pk}/").status_code, 204)
            self.assertEqual(RecurringPayment.objects.count(), 0)
            send.assert_not_called()

    def test_cross_account_schedule_isolation(self):
        response = self.client.post("/api/v1/recurring-payments/", self.payload(), format="json")
        pk = response.data["id"]
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + self.session_b)
        self.assertEqual(self.client.get("/api/v1/recurring-payments/").data, [])
        self.assertEqual(self.client.put(f"/api/v1/recurring-payments/{pk}/", self.payload(), format="json").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/v1/recurring-payments/{pk}/").status_code, 404)

    def test_alias_payment_allocates_recipient_owned_address_without_send(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + self.session_a)
        with patch("payments.aliases.allocate_address", return_value="u1testrecipientaddress"), patch("payments.provider.send_zec") as send:
            result = self.client.post(
                "/api/v1/aliases/pay/",
                {"recipient_alias": "bob_wallet", "amount_zatoshis": "100000"},
                HTTP_IDEMPOTENCY_KEY="alias-payment-test-0001", format="json",
            )
            self.assertEqual(result.status_code, 201)
            self.assertTrue(result.data["requires_explicit_send_approval"])
            self.assertEqual(result.data["amount_zatoshis"], "100000")
            from .models import PaymentRequest
            record = PaymentRequest.objects.get()
            self.assertEqual(record.owner_id, self.b.pk)
            self.assertEqual(record.address, "u1testrecipientaddress")
            self.assertLessEqual((record.expires_at - timezone.now()).total_seconds(), 1800)
            second = self.client.post(
                "/api/v1/aliases/pay/",
                {"recipient_alias": "bob_wallet", "amount_zatoshis": "100000"},
                HTTP_IDEMPOTENCY_KEY="alias-payment-test-0001", format="json",
            )
            self.assertEqual(second.status_code, 200)
            self.assertEqual(PaymentRequest.objects.count(), 1)
            send.assert_not_called()

    def test_schedule_rejects_invalid_amount_date_alias(self):
        for invalid in [
            {"amount_zatoshis": "0"},
            {"amount_zatoshis": "1.5"},
            {"recipient_alias": "unknown_recipient"},
            {"next_run_at": (timezone.now() - timedelta(days=1)).isoformat()},
        ]:
            payload = {**self.payload(), **invalid}
            self.assertEqual(self.client.post("/api/v1/recurring-payments/", payload, format="json").status_code, 400)
        self.assertEqual(RecurringPayment.objects.count(), 0)
