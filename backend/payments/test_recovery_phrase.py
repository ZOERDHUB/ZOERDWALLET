from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase
from rest_framework.throttling import ScopedRateThrottle

from .models import Credential


@override_settings(SECURE_SSL_REDIRECT=False)
class RecoveryPhraseTests(APITestCase):
    def setUp(self):
        throttle_patch = patch.object(ScopedRateThrottle, 'THROTTLE_RATES', {**ScopedRateThrottle.THROTTLE_RATES, 'auth': '10000/min'})
        throttle_patch.start()
        self.addCleanup(throttle_patch.stop)
        self.user = get_user_model().objects.create_user(username="phrase-user")
        _, self.session = Credential.issue(self.user, "dashboard", "session")
        _, self.login_key = Credential.issue(self.user, "login", "login")
        _, self.api_key = Credential.issue(self.user, "client", "api")
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + self.session)

    def test_phrase_once_and_old_login_revocation(self):
        self.assertFalse(self.client.get("/api/v1/auth/recovery-phrase/").data["configured"])
        self.assertEqual(self.client.post("/api/v1/auth/recovery-phrase/", {"login_key": "invalid"}, format="json").status_code, 403)
        issued = self.client.post("/api/v1/auth/recovery-phrase/", {"login_key": self.login_key}, format="json")
        self.assertEqual(issued.status_code, 201)
        phrase = issued.data["recovery_phrase"]
        self.assertEqual(len(phrase.split()), 16)
        self.assertNotIn(phrase, str(self.client.get("/api/v1/auth/recovery-phrase/").data))
        self.client.credentials()
        recovered = self.client.post("/api/v1/auth/recover-with-phrase/", {"recovery_phrase": phrase}, format="json")
        self.assertEqual(recovered.status_code, 200)
        self.assertTrue(recovered.data["old_login_secret_revoked"])
        self.assertFalse(recovered.data["wallet_seed_recovery"])
        self.assertNotEqual(recovered.data["login_key"], self.login_key)
        self.assertEqual(self.client.post("/api/v1/auth/login/", {"login_key": self.login_key}, format="json").status_code, 401)
        self.assertEqual(self.client.post("/api/v1/auth/login/", {"login_key": recovered.data["login_key"]}, format="json").status_code, 200)
        self.assertEqual(self.client.post("/api/v1/auth/recover-with-phrase/", {"recovery_phrase": phrase}, format="json").status_code, 400)

    def test_api_key_cannot_issue_recovery_phrase(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + self.api_key)
        self.assertEqual(self.client.post("/api/v1/auth/recovery-phrase/", {"login_key": self.login_key}, format="json").status_code, 403)

    def test_new_phrase_revokes_old_one(self):
        first = self.client.post("/api/v1/auth/recovery-phrase/", {"login_key": self.login_key}, format="json")
        second = self.client.post("/api/v1/auth/recovery-phrase/", {"login_key": self.login_key}, format="json")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.client.credentials()
        self.assertEqual(self.client.post("/api/v1/auth/recover-with-phrase/", {
            "recovery_phrase": first.data["recovery_phrase"]
        }, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/v1/auth/recover-with-phrase/", {
            "recovery_phrase": second.data["recovery_phrase"]
        }, format="json").status_code, 200)
