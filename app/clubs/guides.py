"""Pozivnice za vodiče društva (F22, ispravka nalaza F1).

- Admin društva poziva po emailu; pozivnica se pravi uvijek, pa ni odgovor ni lista pozivnica
  ne otkrivaju da li nalog sa tim emailom postoji niti čije je to ime.
- Vodič postaje tek vlasnik naloga koji pozivnicu prihvati (pristanak).
- Admin društva ne može biti vodič svog društva: vodič vidi kontakt i zdravstvene podatke
  učesnika, a admin po politici ne smije (F27).
"""
from datetime import timedelta

from django.db import transaction
from django.http import Http404
from django.utils import timezone

from audit.log import audit

from .models import Club, ClubAdmin, ClubGuide, GuideInvitation

INVITATION_DAYS = 14
MAX_PENDING_INVITATIONS = 30


class InvitationError(Exception):
    pass


def is_admin_of(club, user):
    return ClubAdmin.objects.filter(club=club, user=user).exists()


def _valid():
    return GuideInvitation.objects.filter(created_at__gte=timezone.now() - timedelta(days=INVITATION_DAYS))


def expires_at(inv):
    return inv.created_at + timedelta(days=INVITATION_DAYS)


def pending_for_club(club):
    return _valid().filter(club=club).order_by('-created_at')


def invite(request, club, email, license_number):
    if ClubAdmin.objects.filter(club=club, user__email=email).exists():
        raise InvitationError('Admin društva ne može biti vodič svog društva.')
    with transaction.atomic():
        GuideInvitation.objects.filter(club=club, created_at__lt=timezone.now() - timedelta(days=INVITATION_DAYS)).delete()
        exists = GuideInvitation.objects.filter(club=club, email=email).exists()
        if not exists and GuideInvitation.objects.filter(club=club).count() >= MAX_PENDING_INVITATIONS:
            raise InvitationError(f'Društvo može imati najviše {MAX_PENDING_INVITATIONS} pozivnica na čekanju.')
        inv, _ = GuideInvitation.objects.update_or_create(
            club=club, email=email,
            defaults={'license_number': license_number, 'invited_by': request.user, 'created_at': timezone.now()})
    audit(request, 'VODIC_POZVAN', 'guide_invitation', inv.pk, details=f'drustvo={club.pk}')
    return inv


def cancel(request, club, pk):
    inv = GuideInvitation.objects.filter(club=club, pk=pk).first()
    if inv is None:
        raise Http404
    inv.delete()
    audit(request, 'POZIVNICA_POVUCENA', 'guide_invitation', pk, details=f'drustvo={club.pk}')


def pending_for_user(user):
    return (_valid().filter(email=user.email, club__status=Club.Status.APPROVED)
            .select_related('club').order_by('-created_at'))


def _own(user, pk):
    """Pozivnica prijavljenog korisnika; tuđa, istekla ili nepostojeća daje 404."""
    inv = pending_for_user(user).filter(pk=pk).first()
    if inv is None:
        raise Http404
    return inv


def accept(request, user, pk):
    with transaction.atomic():
        inv = _own(user, pk)
        club = inv.club
        if user.is_system_admin or is_admin_of(club, user):
            raise InvitationError('Admin društva ne može biti vodič svog društva.')
        g, created = ClubGuide.objects.get_or_create(club=club, user=user,
                                                     defaults={'license_number': inv.license_number})
        if not created:
            g.is_active = True
            g.license_number = inv.license_number or g.license_number
            g.save(update_fields=['is_active', 'license_number'])
        inv.delete()
    audit(request, 'VODIC_DODAN', 'club_guide', g.pk, details=f'drustvo={club.pk}; prihvaćena pozivnica')
    return club


def decline(request, user, pk):
    inv = _own(user, pk)
    club_pk = inv.club_id
    inv.delete()
    audit(request, 'POZIVNICA_ODBIJENA', 'guide_invitation', pk, details=f'drustvo={club_pk}')
