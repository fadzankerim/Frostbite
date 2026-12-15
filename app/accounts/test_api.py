"""Testovi auth API-ja (/api/auth/). Svi zahtjevi idu sa uključenom CSRF provjerom,
kao iz pravog pregledača."""
import io
import json
import os
from datetime import timedelta
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from clubs.models import Club

from .forms import GENERIC_LOGIN_ERROR
from .models import TrustedDevice, User
from .services import REGISTER_DONE_MSG

PW = 'Snijeg-Na-Bjelasnici-42'


class ApiClientMixin:
    def setUp(self):
        self.c = Client(enforce_csrf_checks=True)
        self.token = None

    def csrf(self):
        r = self.c.get(reverse('api_auth:csrf'))
        self.assertEqual(r.status_code, 200)
        self.token = r.json()['csrfToken']
        return r

    def post(self, name, data=None, token=True):
        if token and self.token is None:
            self.csrf()
        headers = {'X-CSRFToken': self.token} if token else {}
        return self.c.post(reverse(name), json.dumps(data or {}), content_type='application/json',
                           headers=headers)

    def login(self, pw=PW, email='vodic@primjer.ba'):
        r = self.post('api_auth:login', {'email': email, 'password': pw})
        if r.status_code == 200:
            self.token = r.json()['csrfToken']      # Django mijenja token pri prijavi
        return r

    def me(self):
        return self.c.get(reverse('api_auth:me')).json()


class CsrfApiTests(ApiClientMixin, TestCase):
    def test_csrf_endpoint_sets_cookie_and_returns_token(self):
        r = self.csrf()
        self.assertIn('csrftoken', r.cookies)
        self.assertTrue(r.cookies['csrftoken']['httponly'])
        self.assertTrue(self.token)
        self.assertIn('no-store', r['Cache-Control'])

    def test_login_without_csrf_rejected(self):
        """Login CSRF: anonimni POST bez tokena mora biti odbijen."""
        User.objects.create_user('vodic@primjer.ba', PW, first_name='V', last_name='V')
        r = self.post('api_auth:login', {'email': 'vodic@primjer.ba', 'password': PW}, token=False)
        self.assertEqual(r.status_code, 403)
        self.assertIn('CSRF', r.json()['detail'])
        self.assertFalse(self.me()['authenticated'])

    def test_register_and_logout_without_csrf_rejected(self):
        self.assertEqual(self.post('api_auth:register', {}, token=False).status_code, 403)
        self.assertEqual(self.post('api_auth:logout', token=False).status_code, 403)

    def test_only_json_no_browsable_api(self):
        r = self.c.get(reverse('api_auth:me'), headers={'Accept': 'text/html'})
        self.assertEqual(r['Content-Type'], 'application/json')

    def test_form_encoded_body_rejected(self):
        self.csrf()
        r = self.c.post(reverse('api_auth:login'), {'email': 'a@b.ba', 'password': 'x'},
                        headers={'X-CSRFToken': self.token})
        self.assertEqual(r.status_code, 415)


class LoginApiTests(ApiClientMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user('vodic@primjer.ba', PW, first_name='Vedo', last_name='Vodić')

    def test_login_ok(self):
        old_token = self.csrf().json()['csrfToken']
        r = self.login()
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body['authenticated'])
        self.assertEqual(body['user']['email'], 'vodic@primjer.ba')
        self.assertNotIn('password', json.dumps(body))
        # Django mijenja CSRF token pri prijavi; novi se vraća frontendu
        self.assertNotEqual(body['csrfToken'], old_token)
        self.assertTrue(r.cookies['sessionid']['httponly'])
        self.assertTrue(AuditLog.objects.filter(action='LOGIN_USPJEH', user=self.user).exists())
        self.assertTrue(self.me()['authenticated'])

    def test_email_case_insensitive(self):
        self.assertEqual(self.login(email='VODIC@Primjer.ba').status_code, 200)

    def test_generic_error_for_wrong_password_and_unknown_user(self):
        a = self.login('pogresna-lozinka-123')
        b = self.login(email='nepostoji@primjer.ba')
        self.assertEqual(a.status_code, 400)
        self.assertEqual(a.json(), b.json())
        self.assertEqual(a.json(), {'detail': GENERIC_LOGIN_ERROR})

    def test_missing_fields(self):
        r = self.post('api_auth:login', {})
        self.assertEqual(r.status_code, 400)
        self.assertIn('detail', r.json())

    @override_settings(LOCKOUT_MAX_ATTEMPTS=5, LOCKOUT_MINUTES=15)
    def test_lockout_after_five_failures(self):
        for _ in range(5):
            self.login('pogresna-lozinka-123')
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_locked())
        r = self.login()
        self.assertEqual(r.json(), {'detail': GENERIC_LOGIN_ERROR})
        self.assertFalse(self.me()['authenticated'])

    def test_success_resets_counter(self):
        for _ in range(3):
            self.login('pogresna-lozinka-123')
        self.user.refresh_from_db()
        self.assertEqual(self.user.failed_login_count, 3)
        self.login()
        self.user.refresh_from_db()
        self.assertEqual(self.user.failed_login_count, 0)

    def test_lock_expires(self):
        User.objects.filter(pk=self.user.pk).update(locked_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.login().status_code, 200)

    def test_blocked_user_cannot_login_and_session_dies(self):
        self.login()
        self.assertTrue(self.me()['authenticated'])
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertFalse(self.me()['authenticated'])
        self.assertEqual(self.login().json(), {'detail': GENERIC_LOGIN_ERROR})

    def test_new_session_on_login(self):
        """Fiksacija sesije: ID sesije se mijenja pri prijavi."""
        self.c.get(reverse('api_auth:csrf'))
        s = self.c.session
        s['x'] = 1
        s.save()
        before = self.c.cookies['sessionid'].value
        self.login()
        self.assertNotEqual(self.c.cookies['sessionid'].value, before)

    def test_logout(self):
        self.login()
        r = self.post('api_auth:logout')
        self.assertEqual(r.status_code, 204)
        self.assertFalse(self.me()['authenticated'])
        self.assertTrue(AuditLog.objects.filter(action='ODJAVA', user=self.user).exists())

    def test_old_csrf_token_rejected_after_login(self):
        old = self.csrf().json()['csrfToken']
        self.login()
        self.token = old
        self.assertEqual(self.post('api_auth:logout').status_code, 403)

    def test_logout_requires_post(self):
        self.login()
        self.assertEqual(self.c.get(reverse('api_auth:logout')).status_code, 405)
        self.assertTrue(self.me()['authenticated'])

    def test_password_change_kills_api_session(self):
        self.login()
        u = User.objects.get(pk=self.user.pk)
        u.set_password('Novo-Ljeto-Na-Prenju-77')
        u.save()
        self.assertFalse(self.me()['authenticated'])


class DeviceCookieTests(ApiClientMixin, TestCase):
    """F3: anonimni napadač ne može vlasnika držati zaključanim - prepoznat uređaj ima svoj brojač."""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user('vodic@primjer.ba', PW, first_name='Vedo', last_name='Vodić')

    def attacker_locks_account(self):
        attacker = Client(enforce_csrf_checks=True)
        token = attacker.get(reverse('api_auth:csrf')).json()['csrfToken']
        for _ in range(5):
            attacker.post(reverse('api_auth:login'), json.dumps({'email': 'vodic@primjer.ba', 'password': 'pogresna-lozinka-123'}),
                          content_type='application/json', headers={'X-CSRFToken': token})
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_locked())

    def test_login_sets_httponly_device_cookie_and_stores_only_hash(self):
        r = self.login()
        cookie = r.cookies['fbdevice']
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Strict')
        dev = TrustedDevice.objects.get(user=self.user)
        self.assertNotEqual(dev.token_hash, cookie.value)

    @override_settings(LOCKOUT_MAX_ATTEMPTS=5, LOCKOUT_MINUTES=15)
    def test_known_device_ignores_account_lockout(self):
        self.login()
        self.post('api_auth:logout')
        self.attacker_locks_account()
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(TrustedDevice.objects.filter(user=self.user).count(), 1)   # isti uređaj, bez novog

    @override_settings(LOCKOUT_MAX_ATTEMPTS=5, LOCKOUT_MINUTES=15)
    def test_known_device_has_its_own_lockout(self):
        self.login()
        self.post('api_auth:logout')
        for _ in range(5):
            self.login('pogresna-lozinka-123')
        self.assertEqual(self.login().json(), {'detail': GENERIC_LOGIN_ERROR})
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_locked())          # nalog nije zaključan za ostale uređaje

    def test_cookie_of_other_user_does_not_help(self):
        User.objects.create_user('drugi@primjer.ba', PW, first_name='D', last_name='D')
        self.login(email='drugi@primjer.ba')
        self.post('api_auth:logout')
        self.attacker_locks_account()
        self.assertEqual(self.login().json(), {'detail': GENERIC_LOGIN_ERROR})

    def test_blocked_user_with_device_cannot_login(self):
        self.login()
        self.post('api_auth:logout')
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.login().json(), {'detail': GENERIC_LOGIN_ERROR})

    def test_unlock_command(self):
        self.attacker_locks_account()
        call_command('unlock_account', 'VODIC@primjer.ba', stdout=io.StringIO())
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_locked())
        self.assertTrue(AuditLog.objects.filter(action='NALOG_OTKLJUCAN', user=self.user).exists())


class ProfileStaleSaveTests(ApiClientMixin, TestCase):
    """F4: spremanje profila piše samo polja profila, pa ne može poništiti blokadu naloga."""

    def test_profile_save_does_not_restore_is_active(self):
        from rest_framework.test import APIRequestFactory, force_authenticate
        from .api import ProfileView
        user = User.objects.create_user('p@primjer.ba', PW, first_name='P', last_name='P')
        stale = User.objects.get(pk=user.pk)                       # učitan prije blokade
        User.objects.filter(pk=user.pk).update(is_active=False)    # admin blokira
        req = APIRequestFactory().put('/api/me/profile/', {'firstName': 'Novo', 'lastName': 'P'}, format='json')
        force_authenticate(req, user=stale)
        self.assertEqual(ProfileView.as_view()(req).status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.first_name, 'Novo')
        self.assertFalse(user.is_active)


class MeApiTests(ApiClientMixin, TestCase):
    def test_anonymous(self):
        self.assertEqual(self.me(), {'authenticated': False, 'user': None})

    def test_roles(self):
        admin = User.objects.create_user('admin@primjer.ba', PW, first_name='A', last_name='A')
        club = Club.objects.create(name='PD A', city='X', status=Club.Status.APPROVED, created_by=admin)
        club.admins.create(user=admin)
        self.c.force_login(admin)
        self.assertEqual(self.me()['user']['roles'], {'systemAdmin': False, 'clubAdmin': True, 'guide': False})
        # suspendovano društvo ne daje ulogu
        Club.objects.filter(pk=club.pk).update(status=Club.Status.SUSPENDED)
        self.assertFalse(self.me()['user']['roles']['clubAdmin'])

    def test_sensitive_fields_not_exposed(self):
        u = User.objects.create_user('p@primjer.ba', PW, first_name='P', last_name='P',
                                     health_notes='dijabetes')
        self.c.force_login(u)
        body = json.dumps(self.me())
        for leaked in ('dijabetes', 'password', 'failed_login', 'locked'):
            self.assertNotIn(leaked, body)


class RegisterApiTests(ApiClientMixin, TestCase):
    def register(self, **over):
        data = {'email': 'ana@primjer.ba', 'firstName': 'Ana', 'lastName': 'Anić', 'phone': '',
                'password': PW, 'passwordConfirm': PW}
        data.update(over)
        return self.post('api_auth:register', data)

    def test_register_creates_hiker(self):
        r = self.register()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json(), {'detail': REGISTER_DONE_MSG})
        u = User.objects.get(email='ana@primjer.ba')
        self.assertTrue(u.check_password(PW))
        self.assertFalse(u.is_system_admin)
        self.assertFalse(self.me()['authenticated'])     # registracija ne prijavljuje

    def test_duplicate_email_gives_same_response(self):
        first = self.register()
        second = self.register(firstName='Neko', email='ANA@primjer.ba')
        self.assertEqual((first.status_code, first.json()), (second.status_code, second.json()))
        self.assertEqual(User.objects.get().first_name, 'Ana')
        self.assertTrue(AuditLog.objects.filter(action='REGISTRACIJA_DUPLIKAT').exists())

    def test_validation_errors_use_api_field_names(self):
        r = self.register(password='kratka1', passwordConfirm='kratka1', firstName='')
        self.assertEqual(r.status_code, 400)
        errors = r.json()['errors']
        self.assertIn('password', errors)
        self.assertIn('firstName', errors)

    def test_password_mismatch(self):
        r = self.register(passwordConfirm=PW + 'x')
        self.assertIn('passwordConfirm', r.json()['errors'])
        self.assertEqual(User.objects.count(), 0)

    def test_cannot_register_as_system_admin(self):
        self.register(is_system_admin=True, isSystemAdmin=True, is_active=True)
        self.assertFalse(User.objects.get().is_system_admin)



class SeedE2ETests(TestCase):
    """seed_e2e smije raditi samo u izolovanom E2E okruženju (nikad nad pravom bazom)."""

    def test_refuses_without_env(self):
        env = {k: v for k, v in os.environ.items() if k != 'FROSTBITE_E2E'}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaisesMessage(CommandError, 'FROSTBITE_E2E=1'):
                call_command('seed_e2e')

    def test_refuses_non_e2e_database(self):
        with mock.patch.dict(os.environ, {'FROSTBITE_E2E': '1'}):
            with self.assertRaisesMessage(CommandError, '_e2e'):
                call_command('seed_e2e')
        self.assertFalse(User.objects.exists())


class SeedReviewTests(TestCase):
    """seed_review: nalozi i podaci iz politike 5.2, jake jedinstvene lozinke, samo nad praznom bazom."""

    def run_seed(self, *args):
        out = io.StringIO()
        call_command('seed_review', *args, stdout=out)
        return out.getvalue()

    def test_requires_confirmation_and_empty_database(self):
        with self.assertRaisesMessage(CommandError, '--potvrdi'):
            self.run_seed()
        User.objects.create_system_admin('postojeci@frostbite.ba', 'Snijeg-Na-Bjelasnici-42', first_name='S', last_name='A')
        self.run_seed('--potvrdi')                                   # postojeći sistemski admin je dozvoljen
        with self.assertRaisesMessage(CommandError, 'praznom bazom'):
            self.run_seed('--potvrdi')

    def test_accounts_roles_and_tours_from_policy(self):
        from clubs.models import ClubAdmin, ClubGuide
        from tours.models import Tour
        from accounts.permissions import admin_clubs, guide_clubs
        out = self.run_seed('--potvrdi')
        everyone = User.objects.filter(email__endswith='@frostbite.test')
        # dodatni članovi (popuna podataka) nemaju upotrebljivu lozinku i nisu nalozi za recenzente
        self.assertTrue(all(not u.has_usable_password() for u in everyone if u.email.startswith('clan')))
        users = User.objects.filter(pk__in=[u.pk for u in everyone if u.has_usable_password()])
        self.assertEqual(users.filter(is_system_admin=True).count(), 1)
        approved = Club.objects.filter(status=Club.Status.APPROVED)
        self.assertEqual(approved.count(), 2)
        self.assertEqual(ClubAdmin.objects.filter(club__in=approved).values('user').distinct().count(), 2)
        for club in approved:
            self.assertEqual(ClubGuide.objects.filter(club=club, is_active=True).count(), 2)
        hikers = [u for u in users if not u.is_system_admin and not admin_clubs(u).exists() and not guide_clubs(u).exists()]
        self.assertEqual(len(hikers), 3)
        self.assertEqual(set(Tour.objects.values_list('status', flat=True)), {s for s, _ in Tour.Status.choices})
        self.assertTrue(Club.objects.filter(status=Club.Status.PENDING).exists())

        # lozinke: ispisane, jedinstvene, rade za prijavu, nisu u evidenciji
        pairs = [line.split()[:2] for line in out.splitlines() if '@frostbite.test' in line]
        self.assertEqual(len(pairs), users.count())
        self.assertEqual(len({pw for _, pw in pairs}), len(pairs))
        for email, pw in pairs:
            self.assertGreaterEqual(len(pw), 16)
            self.assertTrue(User.objects.get(email=email).check_password(pw))
        details = ' '.join(AuditLog.objects.values_list('details', flat=True))
        for _, pw in pairs:
            self.assertNotIn(pw, details)

    def test_separate_set_per_group(self):
        """--grupe: svaka grupa recenzenata ima vlastite naloge i društva, sa različitim lozinkama."""
        from clubs.models import ClubAdmin
        out = self.run_seed('--potvrdi', '--grupe', 'g11', 'nastavnik')
        for tag in ('g11', 'nastavnik'):
            self.assertIn(f'=== Grupa: {tag} ===', out)
            self.assertTrue(User.objects.get(email=f'sistem.{tag}@frostbite.test').is_system_admin)
            alfa = Club.objects.get(name=f'PD Alfa ({tag.upper()})', status=Club.Status.APPROVED)
            self.assertEqual(ClubAdmin.objects.get(club=alfa).user.email, f'admin.alfa.{tag}@frostbite.test')
        self.assertFalse(User.objects.filter(email='sistem@frostbite.test').exists())
        pairs = [line.split()[:2] for line in out.splitlines() if '@frostbite.test' in line]
        self.assertEqual(len(pairs), 20)
        self.assertEqual(len({pw for _, pw in pairs}), 20)
        self.assertIn('(G11)', out)

    def test_group_tags_validated_and_all_or_nothing(self):
        for bad in (['G11'], ['g-11'], ['g11', 'g11'], ['1g']):
            with self.assertRaises(CommandError):
                self.run_seed('--potvrdi', '--grupe', *bad)
        self.assertFalse(User.objects.exists())
        self.assertFalse(Club.objects.exists())

    def test_data_lasts_through_review_period(self):
        """Seed se pokreće prije pregleda (20.12-3.1): javnih tura ima kroz sve dane pregleda,
        članarine ne ističu usred njega, a postoji historija za analitiku."""
        from datetime import date, timedelta
        from unittest import mock
        from django.utils import timezone
        from clubs.models import ClubMembership
        from tours.models import Tour, TourReport
        from tours.queries import public_tours
        self.run_seed('--potvrdi')
        now = timezone.now()
        for days in range(0, 22):
            with mock.patch('django.utils.timezone.now', return_value=now + timedelta(days=days)):
                self.assertGreaterEqual(public_tours().count(), 8, f'dan +{days}')
        valid = ClubMembership.objects.filter(status=ClubMembership.Status.APPROVED).values_list('valid_until', flat=True)
        self.assertTrue(all(v >= timezone.localdate() + timedelta(days=21) for v in valid))
        self.assertGreaterEqual(Tour.objects.filter(status=Tour.Status.DONE).count(), 20)
        self.assertGreaterEqual(TourReport.objects.count(), 20)
        for r in TourReport.objects.select_related('tour'):
            self.assertEqual(r.attendees_count, r.tour.registrations.filter(attendance='PRISUSTVOVAO').count())
        self.assertIsInstance(valid[0], date)
