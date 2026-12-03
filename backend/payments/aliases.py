"""Public wallet aliases and approval-required recurring payment schedules.

Nothing here allocates payment addresses, reads another user's balance, or authorizes
an unattended ZEC send. Actual payment approval uses the existing send workflow.
"""
import re
import hashlib
from datetime import timedelta
from calendar import monthrange

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.throttling import ScopedRateThrottle

from .auth import DashboardOnly
from .models import WalletAlias, RecurringPayment, PaymentRequest
from .provider import allocate_address, WalletUnavailable

HANDLE = re.compile(r"^[a-z][a-z0-9_]{2,31}$")
FREQUENCIES = {"daily", "weekly", "monthly"}
MAX_AMOUNT = 2100000000000000


def normalize_handle(value):
    if not isinstance(value, str):
        return None
    value = value.strip().lower().removeprefix("@")
    return value if HANDLE.fullmatch(value) else None


def recurring_data(item):
    return {
        "id": str(item.id), "recipient_alias": item.recipient_alias,
        "label": item.label, "amount_zatoshis": str(item.amount_zatoshis),
        "frequency": item.frequency, "next_run_at": item.next_run_at.isoformat(),
        "enabled": item.enabled, "requires_approval": True,
        "created_at": item.created_at.isoformat(),
    }


def validate_schedule(body, owner, current=None):
    if not isinstance(body, dict):
        return None, "Invalid schedule."
    handle = normalize_handle(body.get("recipient_alias", current.recipient_alias if current else None))
    if not handle:
        return None, "Recipient alias must be 3–32 letters, digits or underscores and start with a letter."
    if not WalletAlias.objects.filter(handle=handle).exists():
        return None, "Recipient alias not found."
    label = body.get("label", current.label if current else "")
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 80:
        return None, "Label must be 1–80 characters."
    raw_amount = body.get("amount_zatoshis", str(current.amount_zatoshis) if current else "")
    if not isinstance(raw_amount, str) or not re.fullmatch(r"[1-9][0-9]{0,15}", raw_amount) or int(raw_amount) > MAX_AMOUNT:
        return None, "Amount must be a positive integer number of zatoshis."
    frequency = body.get("frequency", current.frequency if current else "")
    if frequency not in FREQUENCIES:
        return None, "Choose daily, weekly or monthly."
    raw_next = body.get("next_run_at", current.next_run_at.isoformat() if current else "")
    when = parse_datetime(raw_next) if isinstance(raw_next, str) else None
    if when is None or timezone.is_naive(when) or when <= timezone.now() or when > timezone.now() + timedelta(days=366 * 5):
        return None, "Next payment must be a timezone-aware future date within five years."
    enabled = body.get("enabled", current.enabled if current else True)
    if type(enabled) is not bool:
        return None, "Enabled must be true or false."
    return {
        "recipient_alias": handle, "label": label.strip(),
        "amount_zatoshis": int(raw_amount), "frequency": frequency,
        "next_run_at": when, "enabled": enabled,
    }, None


class AliasList(APIView):
    permission_classes = [DashboardOnly]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def get(self, request):
        return Response([
            {"id": str(item.id), "handle": item.handle, "created_at": item.created_at.isoformat()}
            for item in WalletAlias.objects.filter(owner=request.user).order_by("created_at")[:10]
        ])

    def post(self, request):
        handle = normalize_handle(request.data.get("handle"))
        if not handle:
            return Response({"detail": "Use 3–32 lowercase letters, numbers or underscores, starting with a letter."}, status=400)
        if WalletAlias.objects.filter(owner=request.user).count() >= 10:
            return Response({"detail": "Maximum of 10 aliases per account."}, status=409)
        try:
            with transaction.atomic():
                item = WalletAlias.objects.create(owner=request.user, handle=handle)
        except IntegrityError:
            return Response({"detail": "Alias unavailable."}, status=409)
        return Response({"id": str(item.id), "handle": item.handle, "created_at": item.created_at.isoformat()}, status=201)


class AliasResolve(APIView):
    permission_classes = [DashboardOnly]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def post(self, request):
        handle = normalize_handle(request.data.get("handle"))
        if not handle:
            return Response({"detail": "Invalid alias."}, status=400)
        found = WalletAlias.objects.filter(handle=handle).exists()
        if not found:
            return Response({"detail": "Alias not found."}, status=404)
        # Never return a reusable receiving address or another user's internal ID.
        return Response({"handle": handle, "found": True, "currency": "ZEC",
                         "payment_address": None, "requires_fresh_request": True})


class RecurringList(APIView):
    permission_classes = [DashboardOnly]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def get(self, request):
        return Response([recurring_data(i) for i in RecurringPayment.objects.filter(owner=request.user).order_by("next_run_at")[:100]])

    def post(self, request):
        data, error = validate_schedule(request.data, request.user)
        if error:
            return Response({"detail": error}, status=400)
        if RecurringPayment.objects.filter(owner=request.user).count() >= 100:
            return Response({"detail": "Maximum of 100 recurring schedules."}, status=409)
        item = RecurringPayment.objects.create(owner=request.user, **data)
        return Response(recurring_data(item), status=201)


class RecurringDetail(APIView):
    permission_classes = [DashboardOnly]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def get_item(self, request, pk):
        return RecurringPayment.objects.filter(owner=request.user, pk=pk).first()

    def put(self, request, pk):
        item = self.get_item(request, pk)
        if item is None:
            return Response({"detail": "Schedule not found."}, status=404)
        data, error = validate_schedule(request.data, request.user, item)
        if error:
            return Response({"detail": error}, status=400)
        for key, value in data.items():
            setattr(item, key, value)
        item.save()
        return Response(recurring_data(item))

    def delete(self, request, pk):
        item = self.get_item(request, pk)
        if item is None:
            return Response({"detail": "Schedule not found."}, status=404)
        item.delete()
        return Response(status=204)


class AliasPayment(APIView):
    """Create a fresh, 30-minute request owned by the alias recipient.

    The sender must still use the normal explicitly confirmed send flow.
    A public alias never maps to a permanent deposit address.
    """
    permission_classes = [DashboardOnly]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def post(self, request):
        handle = normalize_handle(request.data.get("recipient_alias"))
        alias = WalletAlias.objects.select_related("owner").filter(handle=handle).first() if handle else None
        if alias is None:
            return Response({"detail": "Recipient alias not found."}, status=404)
        if alias.owner_id == request.user.pk:
            return Response({"detail": "Use an alias belonging to another account."}, status=400)
        raw_amount = request.data.get("amount_zatoshis")
        if not isinstance(raw_amount, str) or not re.fullmatch(r"[1-9][0-9]{0,15}", raw_amount) or int(raw_amount) > MAX_AMOUNT:
            return Response({"detail": "Enter a valid ZEC amount in zatoshis."}, status=400)
        raw_id = request.headers.get("Idempotency-Key", "")
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{8,128}", raw_id):
            return Response({"detail": "A unique Idempotency-Key is required."}, status=400)
        key = "alias:" + hashlib.sha256(f"{request.user.pk}:{alias.owner_id}:{raw_id}".encode()).hexdigest()
        amount = int(raw_amount)
        payment, created = PaymentRequest.objects.get_or_create(
            owner=alias.owner, idempotency_key=key,
            defaults={
                "reference": "Wallet alias payment", "amount_zatoshis": amount,
                "ttl_seconds": 1800,
            },
        )
        if payment.amount_zatoshis != amount:
            return Response({"detail": "Idempotency key was already used with a different amount."}, status=409)
        if payment.address is None:
            address = allocate_address(payment)
            try:
                with transaction.atomic():
                    PaymentRequest.objects.filter(
                        pk=payment.pk, address__isnull=True,
                    ).update(
                        address=address, expires_at=timezone.now() + timedelta(minutes=30),
                    )
            except IntegrityError:
                raise WalletUnavailable() from None
            payment.refresh_from_db()
            if payment.address != address:
                raise WalletUnavailable()
        if payment.expires_at is None or payment.expires_at <= timezone.now():
            return Response({"detail": "This payment request has expired. Start a new one."}, status=409)
        return Response({
            "recipient_alias": alias.handle,
            "address": payment.address,
            "amount_zatoshis": str(payment.amount_zatoshis),
            "expires_at": payment.expires_at.isoformat(),
            "currency": "ZEC", "requires_explicit_send_approval": True,
        }, status=201 if created else 200)
