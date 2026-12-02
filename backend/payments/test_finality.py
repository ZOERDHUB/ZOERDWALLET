from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Credential, Deposit, PaymentRequest, WalletSync


class FinalityEvidenceTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(username='finality-owner')
        self.other = get_user_model().objects.create_user(username='finality-other')
        self.payment = PaymentRequest.objects.create(
            owner=self.owner, idempotency_key='one', reference='order-finality',
            amount_zatoshis=100000000, address='u1finalitytest',
            expires_at=timezone.now() + timedelta(minutes=5),
        )
        self.state = WalletSync.objects.create(
            owner=self.owner, chain_height=110,
            synced_at=timezone.now(), total_zatoshis=100000000,
            spendable_zatoshis=100000000, pending_zatoshis=0,
        )
        self.deposit = Deposit.objects.create(
            owner=self.owner, payment_request=self.payment,
            txid='a'*64, pool=3, output_index=0,
            amount_zatoshis=100000000, mined_height=101,
            block_time=timezone.now(), address='u1finalitytest', active=True,
        )
        _, token = Credential.issue(self.owner, 'merchant', 'api')
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + token)
        self.url = f'/api/v1/payment-requests/{self.payment.pk}/finality/'

    def test_fresh_wallet_receipt_includes_actual_depth(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['fresh'])
        self.assertFalse(response.data['settlement_enabled'])
        self.assertEqual(response.data['received_zatoshis'], '100000000')
        self.assertEqual(response.data['outputs'][0]['confirmations'], 10)
        self.assertFalse(response.data['outputs'][0]['late'])

    def test_stale_scan_never_exposes_evidence_as_fresh(self):
        WalletSync.objects.filter(owner=self.owner).update(
            synced_at=timezone.now() - timedelta(minutes=10))
        response = self.client.get(self.url)
        self.assertFalse(response.data['fresh'])
        self.assertEqual(response.data['outputs'], [])
        self.assertIsNone(response.data['received_zatoshis'])

    def test_reversed_output_is_not_evidence(self):
        self.deposit.active = False
        self.deposit.save(update_fields=['active'])
        response = self.client.get(self.url)
        self.assertEqual(response.data['received_zatoshis'], '0')
        self.assertEqual(response.data['outputs'], [])

    def test_other_merchant_cannot_read_finality(self):
        _, token = Credential.issue(self.other, 'other', 'api')
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + token)
        self.assertEqual(self.client.get(self.url).status_code, 404)
