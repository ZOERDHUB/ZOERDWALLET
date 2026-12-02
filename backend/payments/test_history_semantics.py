"""Prevent misleading claims about confirmed sends and verified network fees."""
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from .models import Credential, SendRequest, WalletSync, Deposit

@override_settings(SECURE_SSL_REDIRECT=False)
class HistorySemanticsTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="history-semantics")
        _, key = Credential.issue(self.user, "dashboard", "session")
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + key)

    def test_sent_journal_does_not_invent_network_fee_or_confirmation(self):
        send = SendRequest.objects.create(owner=self.user, idempotency_key="sent-1", recipient_address="test", amount_zatoshis=12345, status="broadcast", txids=["a" * 64])
        res = self.client.get("/api/v1/transactions/")
        self.assertEqual(res.status_code, 200)
        item = next(r for r in res.data["results"] if r["id"] == str(send.id))
        self.assertEqual(item["timestamp_source"], "local_request")
        self.assertFalse(item["fee_verified"])
        self.assertIsNone(item["fee_zatoshis"])
        self.assertIsNone(item["confirmations"])
        self.assertEqual(item["status"], "broadcast")

    def test_received_chain_height_provides_observed_confirmations(self):
        WalletSync.objects.create(owner=self.user, chain_height=110, synced_at=timezone.now())
        Deposit.objects.create(owner=self.user, txid="b" * 64, pool=3, output_index=0,
            amount_zatoshis=500, mined_height=107, block_time=timezone.now(), active=True)
        res = self.client.get("/api/v1/transactions/")
        self.assertEqual(res.status_code, 200)
        item = next(r for r in res.data["results"] if r["direction"] == "received")
        self.assertEqual(item["confirmations"], 4)
        self.assertIsNone(item["fee_zatoshis"])
        self.assertFalse(item["fee_verified"])
