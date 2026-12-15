"""Nalozi i testni podaci za recenzente (politika 5.2). Pokreće se JEDNOM na serveru, nad bazom bez
korisničkih podataka (dozvoljeni su samo već kreirani sistemski admini):

    sudo frostbite-manage seed_review --potvrdi
    sudo frostbite-manage seed_review --potvrdi --grupe g11 g12 g13 g14 g15 nastavnik

Sa --grupe svaka grupa recenzenata (i nastavnik) dobija vlastiti komplet naloga i društava
(npr. sistem.g11@frostbite.test, PD Alfa (G11)), pa grupe ne smetaju jedna drugoj.

Ispisuje email, ulogu i lozinku svakog naloga. Lozinke su nasumične i nigdje se ne čuvaju (u bazi je
samo hash), pa ispis odmah sačuvajte na sigurno mjesto van servera i predajte recenzentima.
"""
import re

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from accounts.review import ACCOUNTS, club_label, create_review_data, email_for
from audit.log import audit
from clubs.models import Club

TAG_RE = re.compile(r'^[a-z][a-z0-9]{0,11}$')


class Command(BaseCommand):
    help = 'Kreira naloge i testne podatke za recenzente (jednom, nad praznom bazom).'

    def add_arguments(self, parser):
        parser.add_argument('--potvrdi', action='store_true',
                            help='Potvrda da se podaci kreiraju (bez nje komanda ništa ne radi).')
        parser.add_argument('--grupe', nargs='+', metavar='OZNAKA', default=[],
                            help='Odvojen komplet naloga za svaku grupu, npr. --grupe g11 g12 nastavnik.')

    def handle(self, *args, **opts):
        if not opts['potvrdi']:
            raise CommandError('Dodajte --potvrdi. Komanda kreira naloge i testne podatke za recenzente.')
        tags = opts['grupe'] or ['']
        bad = [t for t in tags if t and not TAG_RE.match(t)]
        if bad:
            raise CommandError(f'Neispravna oznaka grupe: {bad[0]} (mala slova i cifre, počinje slovom, najviše 12 znakova).')
        if len(set(tags)) != len(tags):
            raise CommandError('Oznake grupa se ponavljaju.')
        if User.objects.filter(is_system_admin=False).exists() or Club.objects.exists():
            raise CommandError('Baza već ima korisnike ili društva. seed_review radi samo nad praznom bazom '
                               '(dozvoljeni su samo ranije kreirani sistemski admini).')
        taken = User.objects.filter(email__in=[email_for(a[0], t) for t in tags for a in ACCOUNTS])
        if taken.exists():
            raise CommandError(f'Nalog već postoji: {taken.first().email}')

        with transaction.atomic():                       # sve grupe ili nijedna
            sets = [(t, create_review_data(t)) for t in tags]
            total = sum(len(rows) for _, rows in sets)
            audit(None, 'RECENZENTI_KREIRANI', 'user', '',
                  details=f'nalozi={total}' + (f' grupe={",".join(tags)}' if opts['grupe'] else ''))
        call_command('badges_backfill', stdout=self.stdout)

        self.stdout.write('')
        self.stdout.write(self.style.WARNING('Lozinke se prikazuju SAMO SADA i nigdje se ne čuvaju. '
                                             'Sačuvajte ih van servera.'))
        for tag, rows in sets:
            width = max(len(e) for e, _, _ in rows)
            self.stdout.write('')
            if tag:
                self.stdout.write(f'=== Grupa: {tag} ===')
            self.stdout.write(f'{"Email":<{width}}  {"Lozinka":<20}  Uloga')
            for email, role, pw in rows:
                self.stdout.write(f'{email:<{width}}  {pw:<20}  {role}')
        label = ', '.join(club_label(t) for t in tags)
        self.stdout.write('')
        self.stdout.write(self.style.SUCCESS(
            f'Kreirano naloga: {total} (kompleta: {len(sets)}: {label}). U svakom kompletu: PD Alfa i PD Beta; '
            'PD Gama čeka odobrenje.'))
