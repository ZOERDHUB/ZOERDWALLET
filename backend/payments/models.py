import hashlib
import secrets
import uuid
from datetime import timedelta
from django.conf import settings
from django.db import models
from django.utils import timezone

class Credential(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=24, choices=[("session", "Session"), ("api", "API"), ("login", "Login secret"), ("verified", "Verified recovery email"), ("recovery_phrase", "Account recovery phrase")])
    digest = models.CharField(max_length=64, unique=True)
    prefix = models.CharField(max_length=16)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    @classmethod
    def issue(cls, owner, name, kind):
        raw = "zpay_" + secrets.token_urlsafe(32)
        credential = cls.objects.create(
            owner=owner, name=name, kind=kind,
            digest=hashlib.sha256(raw.encode()).hexdigest(), prefix=raw[:16],
            expires_at=timezone.now() + timedelta(hours=12) if kind == "session" else None,
        )
        return credential, raw

class PaymentRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    idempotency_key = models.CharField(max_length=128)
    reference = models.CharField(max_length=128)
    amount_zatoshis = models.PositiveBigIntegerField()
    ttl_seconds = models.PositiveIntegerField(default=1800)
    address = models.CharField(max_length=1024, null=True, blank=True, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "idempotency_key"], name="unique_owner_payment_key"),
            models.CheckConstraint(condition=models.Q(amount_zatoshis__gte=1, amount_zatoshis__lte=2100000000000000), name="valid_zcash_amount"),
            models.CheckConstraint(condition=models.Q(ttl_seconds__gte=60, ttl_seconds__lte=1800), name="valid_payment_ttl"),
        ]

    @property
    def status(self):
        # Settlement states will come from verified wallet observations, never client input.
        if self.address is None:
            return "provisioning"
        if timezone.now() >= self.expires_at:
            return "expired"
        return "awaiting_payment"

class WalletSync(models.Model):
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, primary_key=True)
    chain_height = models.PositiveIntegerField(null=True)
    synced_at = models.DateTimeField(null=True)
    last_attempt_at = models.DateTimeField(null=True)
    last_error = models.CharField(max_length=160, blank=True)
    total_zatoshis = models.PositiveBigIntegerField(default=0)
    spendable_zatoshis = models.PositiveBigIntegerField(default=0)
    pending_zatoshis = models.PositiveBigIntegerField(default=0)
    lease = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)

class Deposit(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    payment_request = models.ForeignKey(PaymentRequest, null=True, on_delete=models.PROTECT, related_name="deposits")
    txid = models.CharField(max_length=64)
    pool = models.PositiveSmallIntegerField()
    output_index = models.PositiveIntegerField()
    amount_zatoshis = models.PositiveBigIntegerField()
    memo = models.TextField(blank=True, default="")
    address = models.CharField(max_length=1024, null=True)
    mined_height = models.PositiveIntegerField()
    block_time = models.DateTimeField()
    active = models.BooleanField(default=True)
    first_seen_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "txid", "pool", "output_index"], name="unique_wallet_output")]
        ordering = ["-block_time", "-id"]


class SendRequest(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("broadcast", "Broadcast"),
        ("failed", "Failed"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    idempotency_key = models.CharField(max_length=128)
    recipient_address = models.CharField(max_length=1024)
    amount_zatoshis = models.PositiveBigIntegerField()
    memo = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")
    txids = models.JSONField(default=list)
    error = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "idempotency_key"], name="unique_owner_send_key"),
            models.CheckConstraint(
                condition=models.Q(amount_zatoshis__gte=1, amount_zatoshis__lte=2100000000000000),
                name="valid_send_amount",
            ),
        ]

class NfcCard(models.Model):
    """A card identifies an account; tapping it never authorizes a payment."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    alias = models.CharField(max_length=80)
    fingerprint = models.CharField(max_length=64, unique=True)
    pin_hash = models.CharField(max_length=256, blank=True, default="")
    failed_pin_attempts = models.PositiveSmallIntegerField(default=0)
    pin_locked_until = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=[("pending", "Pending"), ("active", "Active"), ("revoked", "Revoked")], default="pending")
    created_at = models.DateTimeField(auto_now_add=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)


class WalletAlias(models.Model):
    """Unique public handle; never a credential or a reusable Zcash address."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="wallet_aliases")
    handle = models.CharField(max_length=32, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class RecurringPayment(models.Model):
    """An approval-required schedule, never an unattended spending mandate."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="recurring_payments")
    recipient_alias = models.CharField(max_length=32)
    label = models.CharField(max_length=80)
    amount_zatoshis = models.PositiveBigIntegerField()
    frequency = models.CharField(max_length=10, choices=[("daily", "Daily"), ("weekly", "Weekly"), ("monthly", "Monthly")])
    next_run_at = models.DateTimeField()
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(amount_zatoshis__gte=1, amount_zatoshis__lte=2100000000000000), name="valid_recurring_amount"),
        ]
