"""NFC identification lifecycle. A card is NEVER a payment authorization factor by itself.

Only dashboard sessions can provision/activate/revoke a card. Merchant API credentials
may resolve their own activated cards but cannot modify them or spend ZEC.
"""
import hashlib
import hmac
import re
import secrets

from django.conf import settings
from datetime import timedelta
from django.contrib.auth.hashers import check_password, make_password
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .auth import DashboardOnly
from .models import Credential, NfcCard


def _fingerprint(reference):
    # Database stores only a keyed digest. Card data is an opaque random ID, not
    # a wallet key, mnemonic, balance, login token, or financial authorization.
    if not isinstance(reference, str) or not re.fullmatch(r"zc_[A-Za-z0-9_-]{40,90}", reference):
        return None
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        ("zoerd-nfc-card-v1:" + reference).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _confirm_login(owner, key):
    if not isinstance(key, str) or not 32 <= len(key) <= 256:
        return False
    digest = hashlib.sha256(key.encode()).hexdigest()
    return Credential.objects.filter(
        owner=owner, kind="login", digest=digest, revoked_at__isnull=True
    ).exists()


def _public(card):
    return {
        "id": str(card.id), "alias": card.alias,
        "status": card.status, "created_at": card.created_at.isoformat(),
        "activated_at": card.activated_at.isoformat() if card.activated_at else None,
        "revoked_at": card.revoked_at.isoformat() if card.revoked_at else None,
        "pin_configured": bool(card.pin_hash),
        "payments_enabled": False,
    }


class Cards(APIView):
    permission_classes = [DashboardOnly]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def get(self, request):
        return Response([_public(card) for card in NfcCard.objects.filter(owner=request.user).order_by("-created_at")[:100]])

    def post(self, request):
        alias = request.data.get("alias")
        if not isinstance(alias, str) or not 1 <= len(alias.strip()) <= 80:
            return Response({"detail": "Provide a card alias of 1–80 characters."}, status=400)
        if not _confirm_login(request.user, request.data.get("login_key")):
            return Response({"detail": "A valid merchant login secret is required."}, status=403)
        # Generated server-side; never trust supplied card UID or an NFC manufacturer's serial.
        for _ in range(3):
            reference = "zc_" + secrets.token_urlsafe(32)
            try:
                card = NfcCard.objects.create(owner=request.user, alias=alias.strip(), fingerprint=_fingerprint(reference))
                return Response({**_public(card), "provisioning_reference": reference}, status=201)
            except IntegrityError:
                continue
        return Response({"detail": "Unable to allocate a card identifier."}, status=503)


class CardActivate(APIView):
    permission_classes = [DashboardOnly]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def post(self, request, pk):
        if not _confirm_login(request.user, request.data.get("login_key")):
            return Response({"detail": "A valid merchant login secret is required."}, status=403)
        pin = request.data.get("pin")
        if not isinstance(pin, str) or not re.fullmatch(r"[0-9]{6,12}", pin):
            return Response({"detail": "A 6–12 digit card PIN is required for activation."}, status=400)
        fingerprint = _fingerprint(request.data.get("provisioning_reference"))
        if not fingerprint:
            return Response({"detail": "Invalid card provisioning reference."}, status=400)
        with transaction.atomic():
            card = get_object_or_404(NfcCard.objects.select_for_update(), pk=pk, owner=request.user)
            if card.status != "pending" or not hmac.compare_digest(card.fingerprint, fingerprint):
                return Response({"detail": "Card cannot be activated with this reference."}, status=409)
            card.pin_hash = make_password(pin)
            card.failed_pin_attempts = 0
            card.pin_locked_until = None
            card.status = "active"
            card.activated_at = timezone.now()
            card.save(update_fields=["status", "activated_at", "pin_hash", "failed_pin_attempts", "pin_locked_until"])
        return Response(_public(card))


class CardRevoke(APIView):
    permission_classes = [DashboardOnly]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def post(self, request, pk):
        if not _confirm_login(request.user, request.data.get("login_key")):
            return Response({"detail": "A valid merchant login secret is required."}, status=403)
        with transaction.atomic():
            card = get_object_or_404(NfcCard.objects.select_for_update(), pk=pk, owner=request.user)
            if card.status != "revoked":
                card.status = "revoked"
                card.revoked_at = timezone.now()
                card.save(update_fields=["status", "revoked_at"])
        return Response(_public(card))


class CardResolve(APIView):
    """Read-only identification for a merchant's trusted server, not the ATM browser.

    API keys are scoped to one merchant; response never includes balance, keys, or
    send permissions. Clients MUST perform an independent authorization ceremony.
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def post(self, request):
        if not request.auth or request.auth.kind != "api":
            return Response({"detail": "A server-side merchant API key is required."}, status=403)
        fingerprint = _fingerprint(request.data.get("card_reference"))
        if not fingerprint:
            return Response({"detail": "Invalid card reference."}, status=400)
        card = NfcCard.objects.filter(owner=request.user, fingerprint=fingerprint, status="active").first()
        if card is None:
            # Do not reveal whether the card belongs to a different merchant.
            return Response({"detail": "Card not available."}, status=404)
        return Response({"card_id": str(card.id), "alias": card.alias, "identified": True, "payments_enabled": False})


class CardVerifyPin(APIView):
    """Check a PIN, but NEVER issue a payment authorisation or bearer credential.

    The reader backend must authenticate using the owner's scoped API key. Rate
    limits are persisted on the card row, independent of Django's per-process
    throttling. A successful check is NOT a debit approval or device attestation.
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def post(self, request):
        if not request.auth or request.auth.kind != "api":
            return Response({"detail": "A server-side merchant API key is required."}, status=403)
        fingerprint = _fingerprint(request.data.get("card_reference"))
        pin = request.data.get("pin")
        if not fingerprint or not isinstance(pin, str) or not re.fullmatch(r"[0-9]{6,12}", pin):
            return Response({"detail": "Card identification failed."}, status=403)
        with transaction.atomic():
            card = NfcCard.objects.select_for_update().filter(
                owner=request.user, fingerprint=fingerprint, status="active"
            ).first()
            if card is None or not card.pin_hash:
                return Response({"detail": "Card identification failed."}, status=403)
            now = timezone.now()
            if card.pin_locked_until and now < card.pin_locked_until:
                return Response({"detail": "Card PIN temporarily locked."}, status=429)
            # Don't reset the failure counter just because a lockout elapsed;
            # successful PIN entry is the only way to reset the counter.
            if not check_password(pin, card.pin_hash):
                card.failed_pin_attempts += 1
                if card.failed_pin_attempts >= 5:
                    card.failed_pin_attempts = 0
                    card.pin_locked_until = now + timedelta(minutes=30)
                card.save(update_fields=["failed_pin_attempts", "pin_locked_until"])
                return Response({"detail": "Card identification failed."}, status=403)
            card.failed_pin_attempts = 0
            card.pin_locked_until = None
            card.save(update_fields=["failed_pin_attempts", "pin_locked_until"])
        # No JWT, session, spending capability or replayable authorization proof.
        return Response({"pin_verified": True, "payments_enabled": False})
