"""Authenticated, conservative wallet-side confirmation evidence.

Not proof of independent global consensus: relies on the last successful full
lightwalletd-backed scan and its scanned height. Never handles payouts.
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Deposit, PaymentRequest, WalletSync


class PaymentFinality(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        # Only the merchant who created the request can inspect its evidence.
        payment = PaymentRequest.objects.filter(pk=pk, owner=request.user).first()
        if payment is None:
            return Response({"detail": "Not found."}, status=404)

        state = WalletSync.objects.filter(owner=request.user).first()
        fresh = bool(
            state and state.synced_at and state.chain_height is not None
            and not state.last_error
            and state.synced_at >= timezone.now() - timedelta(seconds=120)
        )
        evidence = []
        all_mined = 0
        # Read from verified local scan snapshots, never user-supplied transaction IDs.
        if fresh:
            deposits = Deposit.objects.filter(owner=request.user, payment_request=payment, active=True)
            for item in deposits.order_by('mined_height', 'txid', 'output_index'):
                depth = max(0, state.chain_height - item.mined_height + 1)
                if depth == 0:
                    continue
                all_mined += item.amount_zatoshis
                evidence.append({
                    "late": bool(payment.expires_at and item.block_time >= payment.expires_at),
                    "txid": item.txid,
                    "pool": item.pool,
                    "output_index": item.output_index,
                    "amount_zatoshis": str(item.amount_zatoshis),
                    "mined_height": item.mined_height,
                    "confirmations": depth,
                    "block_time": item.block_time.isoformat(),
                })
        # Ignore unconfirmed output observations if scan is stale.
        return Response({
            "id": str(payment.pk),
            "address": payment.address,
            "expected_zatoshis": str(payment.amount_zatoshis),
            "received_zatoshis": str(all_mined) if fresh else None,
            "chain_height": state.chain_height if fresh else None,
            "synced_at": state.synced_at.isoformat() if fresh else None,
            "fresh": fresh,
            "source": "wallet_scan",
            "network": "main",
            "settlement_enabled": False,
            "outputs": evidence if fresh else [],
        }, status=200)
