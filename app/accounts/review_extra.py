"""Obogaćeni testni podaci za recenzente (dopuna accounts.review).

Pregled traje dvije sedmice (20.12.2026 - 3.1.2027), a seed se pokreće ranije, pri postavljanju
servera. Zato se sve ture računaju relativno od trenutka pokretanja i pokrivaju širok raspon:
historija ~8 mjeseci unazad (analitika, izvještaji, bedževi) i ture do ~75 dana unaprijed. Tako je
javni prozor od 30 dana pun tokom cijelog pregleda, a buduće ture s prijavama jedna po jedna ulaze u
period u kojem vodič evidentira prisustvo i predaje izvještaj.

Dodatni članovi ("clan01" ...) NEMAJU upotrebljivu lozinku: ne mogu se prijaviti, pa ne nastaju
novi kredencijali koje treba čuvati. Služe samo da ture, članstva i analitika izgledaju kao u
stvarnom društvu. Audit zapisi se namjerno NE izmišljaju (evidencija mora biti vjerodostojna).
Sve je deterministično (fiksni seed za random), osim datuma koji zavise od dana pokretanja.
"""
import random
from datetime import date, timedelta

from django.db.models import F, Q
from django.utils import timezone

from clubs.models import Club, ClubAdmin, ClubGuide, ClubMembership, GuideInvitation
from tours.models import Tour, TourGuide, TourRegistration, TourReport

from .demo import ROUTES
from .models import User

HISTORY_DAYS = 240       # koliko unazad ide historija održanih tura
FUTURE_DAYS = 75         # koliko unaprijed idu planirane ture

FIRST_NAMES = ['Amar', 'Lana', 'Edin', 'Sara', 'Haris', 'Nina', 'Tarik', 'Ema', 'Adna', 'Jasmin', 'Iva', 'Dino',
               'Selma', 'Nermin', 'Ajla', 'Mario', 'Hana', 'Emir', 'Lamija', 'Damir', 'Merima', 'Ivan', 'Alma',
               'Kenan', 'Dalila', 'Senad', 'Maja', 'Benjamin', 'Azra', 'Nikola']
# izmišljena prezimena, da se ne mogu zamijeniti sa stvarnim osobama
LAST_NAMES = ['Vrhović', 'Stazić', 'Snježić', 'Kamenić', 'Borović', 'Gorić', 'Potočić', 'Klekić', 'Jelović',
              'Planić', 'Liskić', 'Grebenić', 'Kukić', 'Tisović', 'Vjetrić']
HEALTH = ['TESTNI PODATAK: dijabetes tip 1, nosi inzulin.', 'TESTNI PODATAK: alergija na ubode pčela.',
          'TESTNI PODATAK: operisano koljeno, sporiji silazak.', 'TESTNI PODATAK: visok krvni pritisak.']

# Približne trase (demo): od polazne tačke prema vrhu, [širina, dužina].
PEAKS = {
    'trebevic': ((43.8513, 18.4423), (43.8366, 18.4719)),
    'jahorina': ((43.7380, 18.5540), (43.7290, 18.5750)),
    'visocica': ((43.5900, 18.2050), (43.5620, 18.2310)),
    'romanija': ((43.9200, 18.7000), (43.9000, 18.7300)),
    'vranica': ((43.9300, 17.7700), (43.9520, 17.7380)),
    'konjuh': ((44.2400, 18.5400), (44.2650, 18.5750)),
    'vlasic': ((44.2700, 17.6300), (44.2860, 17.6550)),
    'cabulja': ((43.4900, 17.6400), (43.4640, 17.6690)),
    'velez': ((43.3100, 17.8900), (43.3300, 17.9200)),
    'maglic': ((43.3000, 18.7600), (43.2830, 18.7300)),
}

# (naziv, ključ trase, regija, težina, km, uspon m, sati)
D = Tour.Difficulty
CATALOG = {
    'alfa': [
        ('Bjelašnica: Opservatorija', 'bjelasnica', 'Bjelašnica', D.MEDIUM, 14, 900, 6),
        ('Treskavica: Pakleni zub', 'treskavica', 'Treskavica', D.HARD, 18, 1300, 8),
        ('Igman: Veliko polje', 'igman', 'Igman', D.EASY, 9, 300, 4),
        ('Trebević: Pećine', 'trebevic', 'Trebević', D.EASY, 9, 550, 4),
        ('Jahorina: Ogorjelica', 'jahorina', 'Jahorina', D.MEDIUM, 12, 750, 5),
        ('Visočica: Džamija', 'visocica', 'Visočica', D.MEDIUM, 15, 950, 7),
        ('Romanija: Crvene stijene', 'romanija', 'Romanija', D.MEDIUM, 13, 600, 6),
        ('Vranica: Nadkrstac', 'vranica', 'Vranica', D.HARD, 20, 1400, 9),
        ('Konjuh: Zelemika', 'konjuh', 'Konjuh', D.EASY, 11, 500, 5),
        ('Bjelašnica: Hranisava', 'bjelasnica', 'Bjelašnica', D.HARD, 17, 1200, 8),
    ],
    'beta': [
        ('Prenj: Zelena glava', 'prenj', 'Prenj', D.VERY_HARD, 22, 1700, 10),
        ('Prenj: Otiš', 'prenj', 'Prenj', D.HARD, 16, 1300, 8),
        ('Čvrsnica: Pločno', 'cvrsnica', 'Čvrsnica', D.HARD, 19, 1400, 9),
        ('Čabulja: Velika Vlajna', 'cabulja', 'Čabulja', D.MEDIUM, 14, 1000, 7),
        ('Velež: Botin', 'velez', 'Velež', D.MEDIUM, 12, 900, 6),
        ('Maglić: sa Mratinja', 'maglic', 'Maglić', D.VERY_HARD, 18, 1500, 10),
        ('Vlašić: Paljenik', 'vlasic', 'Vlašić', D.EASY, 10, 450, 4),
        ('Velež: Fortica', 'velez', 'Velež', D.EASY, 8, 400, 3),
    ],
}

REPORTS = [
    'Tura protekla bez poteškoća. Vrijeme sunčano, staze suhe, svi učesnici stigli do vrha.',
    'Magla na grebenu od podneva, vratili smo se zaobilaznom markiranom stazom. Bez povreda.',
    'Snijeg do koljena iznad 1500 m, korištene dereze na posljednjoj dionici. Grupa disciplinovana.',
    'Jedan učesnik uganuo zglob na silasku; previjen na licu mjesta, nastavio uz pratnju. Ostalo uredno.',
    'Odličan tempo, pauza za ručak kod izvora. Preporuka: ponoviti turu u proljeće.',
    'Kiša u prvom dijelu ture, poslije razvedravanje. Dvoje učesnika se vratilo ranije uz dogovor.',
    'Tura kraća za sat vremena zbog jakog vjetra na vrhu. Svi sigurno spušteni do polazne tačke.',
    'Prvi put na turi troje novih članova, dobro su se snašli. Staza dobro markirana.',
]
EQUIPMENT = ['Planinarske cipele, voda, kabanica.', 'Cipele, štapovi, 2 l vode, topla odjeća.',
             'Zimska oprema: dereze, gamaše, termos, rezervne rukavice.', 'Lagana obuća, voda, užina.']
MEETING = {'alfa': ['Sarajevo, parking kod Vijećnice', 'Ilidža, okretište tramvaja', 'Žičara Trebević'],
           'beta': ['Mostar, autobuska stanica', 'Konjic, autobuska stanica', 'Jablanica, parking kod mosta']}


def _route(rng, key):
    if key in ROUTES:
        return ROUTES[key]
    (lat0, lng0), (lat1, lng1) = PEAKS[key]
    n = 8
    return [[round(lat0 + (lat1 - lat0) * i / (n - 1) + (rng.uniform(-0.002, 0.002) if 0 < i < n - 1 else 0), 4),
             round(lng0 + (lng1 - lng0) * i / (n - 1) + (rng.uniform(-0.002, 0.002) if 0 < i < n - 1 else 0), 4)]
            for i in range(n)]


def season_end(today):
    """Članarina važi do kraja sezone: ako je kraj godine blizu (pregled preko Nove godine), do kraja iduće."""
    return date((today + timedelta(days=60)).year, 12, 31)


def enrich(users, alfa, beta, rng=None, tag=''):
    """Dodaje članove, historiju i buduće ture za PD Alfa i PD Beta, te suspendovano i odbijeno društvo.
    `users` je rječnik naloga iz accounts.review (ključ -> User); `tag` je oznaka grupe recenzenata."""
    from .review import club_label, email_for     # accounts.review uvozi ovaj modul
    rng = rng or random.Random(2026)
    now = timezone.now().replace(minute=0, second=0, microsecond=0)
    today = timezone.localdate()
    valid = season_end(today)
    S, R, A = Tour.Status, TourRegistration.Status, TourRegistration.Attendance

    # --- dodatni članovi (bez lozinke) ---
    extra = []
    for i, first in enumerate(FIRST_NAMES, start=1):
        kw = {'date_joined': now - timedelta(days=rng.randint(2, HISTORY_DAYS + 30))}
        if rng.random() < 0.7:
            kw.update(phone=f'06{rng.randint(0, 6)} {rng.randint(100, 999)} {rng.randint(100, 999)}',
                      emergency_contact_name=f'Testni kontakt {i:02d}',
                      emergency_contact_phone=f'06{rng.randint(0, 6)} {rng.randint(100, 999)} {rng.randint(100, 999)}')
        if i % 8 == 0:
            kw['health_notes'] = HEALTH[(i // 8) % len(HEALTH)]
        u = User.objects.create_user(email_for(f'clan{i:02d}', tag), None, first_name=first,
                                     last_name=LAST_NAMES[i % len(LAST_NAMES)], **kw)
        extra.append(u)
    extra[-1].is_active = False                              # jedan blokiran nalog (KPI sistemskog admina)
    extra[-1].save(update_fields=['is_active'])
    active = extra[:-1]

    for c in (alfa, beta):
        c.created_at = now - timedelta(days=HISTORY_DAYS + 120)
        c.save(update_fields=['created_at'])

    # --- članstva: većina odobrena, dio zahtjeva čeka, dio odbijen ili istekao ---
    def membership(club, user, status, ago, decided_by):
        created = now - timedelta(days=ago)
        ClubMembership.objects.create(
            club=club, user=user, status=status, created_at=created,
            valid_until=valid if status == ClubMembership.Status.APPROVED
            else date(today.year - 1, 12, 31) if status == ClubMembership.Status.EXPIRED else None,
            decided_by=None if status == ClubMembership.Status.REQUESTED else decided_by,
            decided_at=None if status == ClubMembership.Status.REQUESTED else created + timedelta(days=1))

    MS = ClubMembership.Status
    members = {alfa: [users['planinar1']], beta: [users['planinar3']]}
    for i, u in enumerate(active):
        # 0-15 Alfa, 12-25 Beta (preklapanje 12-15: članovi oba društva), ostatak bez članstva
        for club, lo, hi in ((alfa, 0, 15), (beta, 12, 25)):
            if lo <= i <= hi:
                membership(club, u, MS.APPROVED, rng.randint(20, HISTORY_DAYS), club.created_by)
                members[club].append(u)
    for club, idx in ((alfa, [16, 17, 18, 19]), (beta, [26, 27, 0])):
        for i in idx:                                         # zahtjevi koji čekaju adminovu odluku
            membership(club, active[i], MS.REQUESTED, rng.randint(1, 6), None)
    membership(alfa, active[20], MS.REJECTED, 40, alfa.created_by)
    membership(beta, active[21], MS.REJECTED, 25, beta.created_by)
    for club, i in ((alfa, 22), (alfa, 23), (beta, 27)):            # istekla (beta 27 ponovo traži članstvo)
        membership(club, active[i], MS.EXPIRED, 400, club.created_by)

    # --- neaktivan vodič i pozivnice (F22) ---
    ClubGuide.objects.create(club=alfa, user=active[16], license_number='TEST-A9', is_active=False,
                             added_at=now - timedelta(days=200))
    GuideInvitation.objects.create(club=beta, email=users['planinar1'].email, license_number='TEST-B3',
                                   invited_by=beta.created_by)
    GuideInvitation.objects.create(club=alfa, email=email_for('novi.vodic', tag), license_number='TEST-A3',
                                   invited_by=alfa.created_by)

    # --- suspendovano i odbijeno društvo (pregled sistemskog admina) ---
    delta = Club.objects.create(name=f'PD Delta {club_label(tag)}', city='Zenica', status=Club.Status.SUSPENDED,
                                created_by=active[25], created_at=now - timedelta(days=300),
                                description='Suspendovano testno društvo (istorija ostaje sačuvana).')
    ClubAdmin.objects.create(club=delta, user=active[25])
    Club.objects.create(name=f'PD Epsilon {club_label(tag)}', city='Bihać', status=Club.Status.REJECTED,
                        created_by=active[26], created_at=now - timedelta(days=50),
                        description='Odbijen zahtjev za registraciju (testni podatak).')

    guides = {alfa: [users['vodic1.alfa'], users['vodic2.alfa']],
              beta: [users['vodic1.beta'], users['vodic2.beta']]}
    keys = {alfa: 'alfa', beta: 'beta'}
    counter = {alfa: 0, beta: 0}

    def make_tour(club, days, status, name=None, maxp=None, members_only=False):
        cat = CATALOG[keys[club]]
        nm, route, region, diff, km, elev, hours = cat[counter[club] % len(cat)]
        counter[club] += 1
        start = (now + timedelta(days=days)).replace(hour=rng.choice([6, 7, 8]))
        return Tour.objects.create(
            club=club, name=name or nm, start_at=start, registration_deadline=start - timedelta(days=1),
            status=status, meeting_point=rng.choice(MEETING[keys[club]]), difficulty=diff, length_km=km,
            elevation_gain_m=elev, duration_h=hours, max_participants=maxp or rng.choice([8, 10, 12, 15, 20]),
            price=rng.choice([0, 5, 10, 15, 20, 30]), region=region, members_only=members_only,
            description=f'{nm}. Testna tura za recenziju, trasa je približna.',
            required_equipment=rng.choice(EQUIPMENT), route=_route(rng, route),
            created_by=club.created_by, created_at=min(now, start - timedelta(days=rng.randint(10, 40))))

    def register(tour, people, fill, attendance=False):
        """Prijavi dio ljudi; preko kapaciteta idu na listu čekanja. Vraća prijavljene."""
        led = set(tour.guide_assignments.values_list('user_id', flat=True))
        pool = [p for p in people if p.pk not in led]
        n = min(len(pool), max(1, round(tour.max_participants * fill)))
        chosen = rng.sample(pool, n)
        regs = []
        for i, p in enumerate(chosen):
            created = min(now, tour.start_at - timedelta(days=rng.randint(2, 14), hours=rng.randint(0, 23)))
            status = R.REGISTERED if i < tour.max_participants else R.WAITLIST
            if status == R.REGISTERED and rng.random() < 0.06:
                status = R.CANCELLED                          # poneko se odjavio
            att = ''
            if attendance and status == R.REGISTERED:
                att = A.PRESENT if rng.random() < 0.88 else A.ABSENT
            regs.append(TourRegistration.objects.create(tour=tour, user=p, status=status, attendance=att,
                                                        created_at=created))
        return regs

    def assign(tour, guide, status=TourGuide.Status.APPROVED):
        TourGuide.objects.create(tour=tour, user=guide, status=status,
                                 created_at=min(now, tour.created_at + timedelta(days=1)),
                                 decided_at=None if status == TourGuide.Status.APPLIED else
                                 min(now, tour.created_at + timedelta(days=2)))

    reviewers = [users['planinar1'], users['planinar2'], users['planinar3']]   # njihove buduće prijave: niže
    for club in (alfa, beta):
        people = members[club] + [u for u in active if u not in members[club]][:6]   # i poneki nečlan

        # historija: održane ture sa prisustvom i izvještajem, ponegdje otkazana
        day = -HISTORY_DAYS + rng.randint(0, 6)
        while day <= -9:
            if rng.random() < 0.1:
                t = make_tour(club, day, S.CANCELLED)
                register(t, people, 0.3)
            else:
                t = make_tour(club, day, S.DONE)
                g = rng.choice(guides[club])
                assign(t, g)
                regs = register(t, people, rng.uniform(0.5, 1.1), attendance=True)
                present = sum(1 for r in regs if r.attendance == A.PRESENT)
                TourReport.objects.create(tour=t, guide=g, text=rng.choice(REPORTS), attendees_count=present,
                                          created_at=t.start_at + timedelta(hours=t.duration_h + 2))
            day += rng.randint(7, 14)

        # nedavne ture (posljednjih 7 dana): vodič još može evidentirati prisustvo i predati izvještaj
        for d in (-5, -2):
            t = make_tour(club, d, S.CLOSED)
            assign(t, guides[club][0 if d == -5 else 1])
            register(t, people, rng.uniform(0.6, 1.0))

        # buduće ture: gusto kroz cijeli period pregleda i poslije njega
        day, i = 1, 0
        while day <= FUTURE_DAYS:
            i += 1
            if day > 45 and i % 5 == 0:
                make_tour(club, day, S.DRAFT)                             # nacrt, daleko unaprijed
            elif i % 11 == 0:
                t = make_tour(club, day, S.CANCELLED)
                register(t, people, 0.4)
            else:
                status = S.CLOSED if day <= 3 and i % 2 else S.PUBLISHED
                full = i % 6 == 0
                t = make_tour(club, day, status, maxp=6 if full else None, members_only=(i % 4 == 0))
                if i % 7 == 0:                                            # bez vodiča: vodiči se mogu prijaviti
                    if i % 2:
                        assign(t, guides[club][1], TourGuide.Status.APPLIED)
                else:
                    assign(t, guides[club][i % 2])
                    if i % 9 == 0:
                        assign(t, guides[club][(i + 1) % 2], TourGuide.Status.REJECTED)
                pool = [p for p in (members[club] if t.members_only else people) if p not in reviewers]
                register(t, pool, 1.4 if full else rng.uniform(0.2, 0.9))
            day += rng.randint(2, 5)

    # novogodišnja tura, ako Nova godina pada u period planiranih tura
    ny = date(today.year + 1, 1, 1)
    if 1 <= (ny - today).days <= FUTURE_DAYS:
        start_days = (ny - today).days
        t = make_tour(alfa, start_days, S.PUBLISHED, name='Novogodišnji uspon na Trebević', maxp=40)
        assign(t, guides[alfa][0])
        register(t, [u for u in members[alfa] + active[16:24] if u not in reviewers], 0.7)

    # historija suspendovanog društva (bez vodiča i prijava, samo da istorija postoji)
    for d in (-200, -150, -90):
        start = (now + timedelta(days=d)).replace(hour=7)
        Tour.objects.create(club=delta, name='Delta: Smetovi', start_at=start,
                            registration_deadline=start - timedelta(days=1), status=S.DONE,
                            meeting_point='Zenica, autobuska stanica', difficulty=D.EASY, length_km=10,
                            elevation_gain_m=500, duration_h=5, max_participants=15, region='Smetovi',
                            created_by=active[25])

    # lične ture recenzenata planinara: po jedna prijava u svakoj sedmici pregleda
    _reviewer_registrations(users, alfa, beta, now)


def _reviewer_registrations(users, alfa, beta, now):
    """Planinar1 (član Alfa), planinar2 (bez članstva) i planinar3 (član Beta) dobijaju prijave na
    buduće ture raspoređene kroz period pregleda, da u svakom trenutku imaju nadolazeće ture."""
    R = TourRegistration.Status
    plan = [('planinar1', [alfa, beta], [alfa]), ('planinar2', [alfa, beta], []), ('planinar3', [beta], [beta])]
    for key, clubs, member_of in plan:
        user = users[key]
        qs = (Tour.objects.filter(club__in=clubs, status=Tour.Status.PUBLISHED, start_at__gt=now + timedelta(days=2))
              .filter(Q(members_only=False) | Q(club__in=member_of))
              .exclude(registrations__user=user).order_by('start_at'))
        booked = [r.tour.start_at for r in TourRegistration.objects.filter(user=user, tour__start_at__gt=now)
                  .exclude(status=R.CANCELLED).select_related('tour')]
        for t in qs:
            if any(abs((t.start_at - d).days) < 5 for d in booked):    # najviše otprilike jedna tura sedmično
                continue
            taken = t.registrations.filter(status=R.REGISTERED).count()
            TourRegistration.objects.create(tour=t, user=user,
                                            status=R.REGISTERED if taken < t.max_participants else R.WAITLIST,
                                            created_at=now - timedelta(days=1))
            booked.append(t.start_at)

    # planinar1 i planinar3 imaju i istoriju održanih tura (bedževi, lična statistika)
    for key, club in (('planinar1', alfa), ('planinar3', beta)):
        for t in Tour.objects.filter(club=club, status=Tour.Status.DONE).exclude(registrations__user=users[key])[::3]:
            TourRegistration.objects.create(tour=t, user=users[key], attendance=TourRegistration.Attendance.PRESENT,
                                            created_at=t.start_at - timedelta(days=3))
            TourReport.objects.filter(tour=t).update(attendees_count=F('attendees_count') + 1)
