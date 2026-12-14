"""Kolačić uređaja (OWASP "device cookies") protiv zloupotrebe zaključavanja naloga (F3).

Nakon uspješne prijave pregledač dobija nasumičan token u HttpOnly kolačiću. Kada se
kasnije prijavljuje sa tim kolačićem, ne važi zaključavanje NALOGA nego samo brojač tog
uređaja. Anonimni napadač može zaključati nalog samo za pregledače bez kolačića.
"""
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import TrustedDevice

MAX_DEVICES_PER_USER = 10


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _cookie_token(request):
    token = request.COOKIES.get(settings.DEVICE_COOKIE_NAME, '') if request is not None else ''
    return token if 20 <= len(token) <= 100 else ''


def device_for(request, user):
    """Prepoznat uređaj ovog korisnika iz kolačića zahtjeva, ili None."""
    token = _cookie_token(request)
    if not token:
        return None
    return TrustedDevice.objects.filter(
        user=user, token_hash=_hash(token),
        last_used_at__gte=timezone.now() - timedelta(seconds=settings.DEVICE_COOKIE_AGE),
    ).first()


def remember(request, response, user):
    """Poziva se poslije uspješne prijave: osvježi postojeći uređaj ili izda novi kolačić."""
    now = timezone.now()
    device = device_for(request, user)
    if device is not None:
        TrustedDevice.objects.filter(pk=device.pk).update(last_used_at=now, failed_login_count=0, locked_until=None)
        return
    token = secrets.token_urlsafe(32)
    TrustedDevice.objects.create(user=user, token_hash=_hash(token), created_at=now, last_used_at=now)
    old = TrustedDevice.objects.filter(user=user).order_by('-last_used_at').values_list('pk', flat=True)[MAX_DEVICES_PER_USER:]
    TrustedDevice.objects.filter(pk__in=list(old)).delete()
    response.set_cookie(
        settings.DEVICE_COOKIE_NAME, token, max_age=settings.DEVICE_COOKIE_AGE, path='/',
        secure=settings.SESSION_COOKIE_SECURE, httponly=True, samesite='Strict',
    )
