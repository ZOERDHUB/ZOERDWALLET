"""One-time account access recovery words. NOT a Zcash seed or spending key."""
import hashlib
import re
import secrets

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .auth import DashboardOnly
from .models import Credential
from .views import _issue_login_key, _issue_session

# 16 x 16 distinct pronounceable word combinations = 8 bits per word.
# 16 independently selected words encode 128 bits, using secrets.SystemRandom.
_START = ("amber", "birch", "cinder", "dawn", "ember", "frost", "glade", "harbor",
          "iris", "jade", "lunar", "maple", "north", "olive", "river", "silver")
_END = ("bloom", "crest", "field", "garden", "haven", "light", "meadow", "path",
        "ridge", "shore", "stone", "stream", "trail", "vale", "wind", "wood")


def _generate_phrase():
    return " ".join(secrets.choice(_START) + "-" + secrets.choice(_END) for _ in range(16))


def _normalized(value):
    if not isinstance(value, str) or len(value) > 512:
        return None
    phrase = " ".join(value.strip().lower().split())
    words = phrase.split(" ")
    if len(words) != 16 or any(
        not re.fullmatch(r"[a-z]+-[a-z]+", w)
        or w.split("-")[0] not in _START
        or w.split("-")[1] not in _END
        for w in words
    ):
        return None
    return phrase


def _login_verified(owner, raw):
    if not isinstance(raw, str) or not 32 <= len(raw) <= 256:
        return False
    return Credential.objects.filter(
        owner=owner, kind="login",
        digest=hashlib.sha256(raw.encode()).hexdigest(), revoked_at__isnull=True,
    ).exists()


class RecoveryPhraseSetup(APIView):
    permission_classes = [DashboardOnly]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def get(self, request):
        return Response({"configured": Credential.objects.filter(
            owner=request.user, kind="recovery_phrase", revoked_at__isnull=True,
        ).exists(), "recovers": "account_access_only", "wallet_seed_recovery": False})

    def post(self, request):
        if not _login_verified(request.user, request.data.get("login_key")):
            return Response({"detail": "Confirm your current login secret."}, status=403)
        phrase = _generate_phrase()
        digest = hashlib.sha256(phrase.encode()).hexdigest()
        with transaction.atomic():
            Credential.objects.filter(
                owner=request.user, kind="recovery_phrase", revoked_at__isnull=True,
            ).update(revoked_at=timezone.now())
            Credential.objects.create(
                owner=request.user, name="One-time account recovery",
                kind="recovery_phrase", digest=digest, prefix="account-recovery",
            )
        return Response({
            "recovery_phrase": phrase, "display_once": True,
            "recovers": "account_access_only", "wallet_seed_recovery": False,
        }, status=201)


class RecoverWithPhrase(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def post(self, request):
        phrase = _normalized(request.data.get("recovery_phrase"))
        if phrase is None:
            return Response({"detail": "Invalid or used recovery phrase."}, status=400)
        digest = hashlib.sha256(phrase.encode()).hexdigest()
        with transaction.atomic():
            credential = Credential.objects.select_for_update().select_related("owner").filter(
                kind="recovery_phrase", digest=digest, revoked_at__isnull=True,
            ).first()
            if credential is None or not credential.owner.is_active:
                return Response({"detail": "Invalid or used recovery phrase."}, status=400)
            # Lock account so concurrent recovery cannot issue multiple live login secrets.
            user = get_user_model().objects.select_for_update().get(pk=credential.owner_id)
            credential.revoked_at = timezone.now()
            credential.save(update_fields=["revoked_at"])
            raw_login = _issue_login_key(user)
            user.set_unusable_password()
            user.save(update_fields=["password"])
            Credential.objects.filter(owner=user, kind="session", revoked_at__isnull=True).update(
                revoked_at=timezone.now()
            )
            session = _issue_session(user)
        return Response({**session, "login_key": raw_login,
                         "old_login_secret_revoked": True,
                         "wallet_seed_recovery": False}, status=200)
