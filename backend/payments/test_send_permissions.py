"""A leaked merchant integration API key must not authorize a Zcash withdrawal."""
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase
from .models import Credential, SendRequest

@override_settings(SECURE_SSL_REDIRECT=False)
class ApiKeySpendingBoundaryTests(APITestCase):
    def test_server_integration_key_cannot_spend_zec(self):
        owner = get_user_model().objects.create_user(username="api-key-no-spend")
        _, key = Credential.issue(owner, "Private Bill integration", "api")
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + key)
        with patch("payments.views.send_zec") as wallet_send:
            response = self.client.post(
                "/api/v1/sends/",
                {"recipient_address": "not-a-real-destination", "amount_zatoshis": "1"},
                format="json", HTTP_IDEMPOTENCY_KEY="no-spend-from-integration-key",
            )
        self.assertEqual(response.status_code, 403)
        wallet_send.assert_not_called()
        self.assertEqual(SendRequest.objects.count(), 0)
