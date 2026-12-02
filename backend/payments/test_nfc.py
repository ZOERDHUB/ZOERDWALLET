"""Security-focused regression tests for the NFC identification boundary."""
from unittest.mock import patch
from rest_framework.throttling import ScopedRateThrottle
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase
from .models import Credential, NfcCard


@override_settings(SECURE_SSL_REDIRECT=False)
class CardApiTests(APITestCase):
    def setUp(self):
        throttle_patch = patch.object(
            ScopedRateThrottle,
            "THROTTLE_RATES",
            {**ScopedRateThrottle.THROTTLE_RATES, "auth": "10000/min"},
        )
        throttle_patch.start()
        self.addCleanup(throttle_patch.stop)
        self.owner = get_user_model().objects.create_user(username="cards-owner")
        self.other = get_user_model().objects.create_user(username="cards-other")
        _, self.owner_session = Credential.issue(self.owner, "session", "session")
        _, self.other_session = Credential.issue(self.other, "session", "session")
        _, self.login_secret = Credential.issue(self.owner, "login", "login")
        _, self.api_key = Credential.issue(self.owner, "api", "api")
        _, self.other_api_key = Credential.issue(self.other, "api", "api")
        self.authenticate(self.owner_session)

    def authenticate(self, token):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + token)

    def provision(self):
        return self.client.post("/api/v1/cards/", {"alias": "Office NFC", "login_key": self.login_secret}, format="json")

    def test_provisioning_requires_login_secret_and_returns_reference_once(self):
        self.assertEqual(self.client.post("/api/v1/cards/", {"alias": "test"}, format="json").status_code, 403)
        response = self.provision()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "pending")
        self.assertFalse(response.data["payments_enabled"])
        self.assertFalse(NfcCard.objects.get().fingerprint == response.data["provisioning_reference"])
        listed = self.client.get("/api/v1/cards/")
        self.assertNotIn("provisioning_reference", str(listed.data))

    def test_card_resolution_requires_active_card_and_merchant_key(self):
        issued = self.provision().data
        reference = issued["provisioning_reference"]
        self.authenticate(self.api_key)
        self.assertEqual(self.client.post("/api/v1/cards/resolve/", {"card_reference": reference}, format="json").status_code, 404)
        self.assertEqual(self.client.post("/api/v1/cards/", {"alias": "bad"}, format="json").status_code, 403)
        self.authenticate(self.owner_session)
        res = self.client.post(f"/api/v1/cards/{issued['id']}/activate/", {"provisioning_reference": reference, "login_key": self.login_secret, "pin": "271828"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.authenticate(self.api_key)
        resolved = self.client.post("/api/v1/cards/resolve/", {"card_reference": reference}, format="json")
        self.assertEqual(resolved.status_code, 200)
        self.assertFalse(resolved.data["payments_enabled"])
        self.authenticate(self.other_api_key)
        self.assertEqual(self.client.post("/api/v1/cards/resolve/", {"card_reference": reference}, format="json").status_code, 404)
        self.authenticate(self.owner_session)
        self.assertEqual(self.client.post(f"/api/v1/cards/{issued['id']}/revoke/", {"login_key": self.login_secret}, format="json").status_code, 200)
        self.authenticate(self.api_key)
        self.assertEqual(self.client.post("/api/v1/cards/resolve/", {"card_reference": reference}, format="json").status_code, 404)

    def test_cross_account_activation_rejected(self):
        issued = self.provision().data
        self.authenticate(self.other_session)
        resp = self.client.post(f"/api/v1/cards/{issued['id']}/activate/", {"provisioning_reference": issued['provisioning_reference'], "login_key": self.login_secret, "pin": "271828"}, format="json")
        self.assertIn(resp.status_code, (403, 404))

    def test_dashboard_token_cannot_resolve_card(self):
        response = self.client.post("/api/v1/cards/resolve/", {"card_reference": "zc_" + "a" * 43}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_pin_verification_and_lockout_never_authorize_a_send(self):
        issued = self.provision().data
        ref = issued["provisioning_reference"]
        self.client.post(f"/api/v1/cards/{issued['id']}/activate/", {
            "provisioning_reference": ref, "login_key": self.login_secret, "pin": "271828"
        }, format="json")
        self.authenticate(self.api_key)
        for _ in range(4):
            bad = self.client.post("/api/v1/cards/verify-pin/", {"card_reference": ref, "pin": "000000"}, format="json")
            self.assertEqual(bad.status_code, 403)
        locked = self.client.post("/api/v1/cards/verify-pin/", {"card_reference": ref, "pin": "000000"}, format="json")
        self.assertEqual(locked.status_code, 403)
        self.assertEqual(self.client.post("/api/v1/cards/verify-pin/", {"card_reference": ref, "pin": "271828"}, format="json").status_code, 429)
        card = NfcCard.objects.get()
        self.assertNotIn("271828", card.pin_hash)
        self.assertIsNotNone(card.pin_locked_until)

    def test_correct_pin_does_not_grant_payment_authority(self):
        issued = self.provision().data
        ref = issued["provisioning_reference"]
        activated = self.client.post(f"/api/v1/cards/{issued['id']}/activate/", {
            "provisioning_reference": ref, "login_key": self.login_secret, "pin": "271828"
        }, format="json")
        self.assertEqual(activated.status_code, 200)
        self.authenticate(self.api_key)
        verified = self.client.post("/api/v1/cards/verify-pin/", {"card_reference": ref, "pin": "271828"}, format="json")
        self.assertEqual(verified.status_code, 200)
        self.assertEqual(verified.data, {"pin_verified": True, "payments_enabled": False})
        self.assertEqual(self.client.post("/api/v1/sends/", {
            "recipient_address": "test", "amount_zatoshis": "100000",
        }, HTTP_IDEMPOTENCY_KEY="nfc-attempt", format="json").status_code, 403)

    def test_revoked_card_pin_is_unusable(self):
        issued = self.provision().data
        ref = issued["provisioning_reference"]
        self.client.post(f"/api/v1/cards/{issued['id']}/activate/", {
            "provisioning_reference": ref, "login_key": self.login_secret, "pin": "271828"
        }, format="json")
        self.client.post(f"/api/v1/cards/{issued['id']}/revoke/", {"login_key": self.login_secret}, format="json")
        self.authenticate(self.api_key)
        self.assertEqual(self.client.post("/api/v1/cards/verify-pin/", {"card_reference": ref, "pin": "271828"}, format="json").status_code, 403)
