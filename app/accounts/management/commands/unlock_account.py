"""Ručno otključavanje naloga (politika 4.6), npr. kada je nalog zaključan napadom.

    sudo -u frostbite /opt/frostbite/venv/bin/python manage.py unlock_account email@primjer.ba
"""
from django.core.management.base import BaseCommand, CommandError

from accounts.models import TrustedDevice, User
from audit.log import audit


class Command(BaseCommand):
    help = 'Otključava nalog i sve njegove uređaje (brojač neuspjelih prijava na nulu).'

    def add_arguments(self, parser):
        parser.add_argument('email')

    def handle(self, *args, **opts):
        user = User.objects.filter(email=opts['email'].strip().lower()).first()
        if user is None:
            raise CommandError('Nalog sa tim emailom ne postoji.')
        User.objects.filter(pk=user.pk).update(failed_login_count=0, locked_until=None)
        TrustedDevice.objects.filter(user=user).update(failed_login_count=0, locked_until=None)
        audit(None, 'NALOG_OTKLJUCAN', 'user', user.pk, user=user, details='manage.py unlock_account')
        self.stdout.write(self.style.SUCCESS(f'Nalog {user.email} je otključan.'))
