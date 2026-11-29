import time
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from core.security import client_ip

PASSWORD = "a-long-correct-password"


class ClientIpTests(TestCase):
    def req(self, xff=None, remote="10.0.0.1"):
        extra = {"REMOTE_ADDR": remote}
        if xff is not None:
            extra["HTTP_X_FORWARDED_FOR"] = xff
        return RequestFactory().get("/", **extra)

    @override_settings(TRUSTED_PROXY_HOPS=1)
    def test_heroku_takes_entry_appended_by_router(self):
        self.assertEqual(client_ip(self.req("203.0.113.7")), "203.0.113.7")
        # Anything the client sent itself is to the left and ignored.
        self.assertEqual(client_ip(self.req("6.6.6.6, 7.7.7.7, 203.0.113.7")), "203.0.113.7")
        self.assertEqual(client_ip(self.req(None)), "10.0.0.1")

    @override_settings(TRUSTED_PROXY_HOPS=2)
    def test_two_proxies(self):
        self.assertEqual(client_ip(self.req("6.6.6.6, 203.0.113.7, 172.70.1.1")), "203.0.113.7")
        self.assertEqual(client_ip(self.req("203.0.113.7")), "10.0.0.1")  # too few entries: don't trust it

    @override_settings(TRUSTED_PROXY_HOPS=0)
    def test_local_uses_remote_addr(self):
        self.assertEqual(client_ip(self.req("6.6.6.6")), "10.0.0.1")


@override_settings(AXES_ENABLED=True, AXES_FAILURE_LIMIT=5, TRUSTED_PROXY_HOPS=1)
class LoginLockoutTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("ju", password=PASSWORD)

    def attempt(self, password, username="ju", ip="203.0.113.7", spoof=None, url=None):
        xff = f"{spoof}, {ip}" if spoof else ip
        return self.client.post(url or reverse("login"), {"username": username, "password": password},
                                HTTP_X_FORWARDED_FOR=xff)

    def fail(self, n, **kwargs):
        for _ in range(n):
            self.attempt("wrong", **kwargs)

    def test_locks_after_limit_even_with_correct_password(self):
        self.fail(4)
        self.assertEqual(self.attempt("wrong").status_code, 429)  # the 5th failure triggers the lockout
        response = self.attempt(PASSWORD)
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Muitas tentativas de login", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_success_before_limit_resets_counter(self):
        self.fail(4)
        self.assertEqual(self.attempt(PASSWORD).status_code, 302)
        self.client.logout()
        self.fail(4)
        self.assertEqual(self.attempt(PASSWORD).status_code, 302)

    def test_lock_is_per_username_and_ip(self):
        self.fail(5)
        # Same user from another IP, and another username from the same IP, are not blocked.
        self.assertEqual(self.attempt(PASSWORD, ip="198.51.100.9").status_code, 302)
        self.client.logout()
        self.assertEqual(self.attempt("x", username="other").status_code, 200)

    def test_spoofed_forwarded_for_does_not_evade_lockout(self):
        for i in range(5):
            self.attempt("wrong", spoof=f"10.9.9.{i}")
        self.assertEqual(self.attempt(PASSWORD, spoof="10.9.9.99").status_code, 429)

    def test_admin_login_is_protected_too(self):
        url = reverse("admin:login")
        self.fail(5, url=url)
        self.assertEqual(self.attempt(PASSWORD, url=url).status_code, 429)
        # Failures are shared across both login pages.
        self.assertEqual(self.attempt(PASSWORD).status_code, 429)

    def test_lock_expires_after_cooloff(self):
        with override_settings(AXES_COOLOFF_TIME=timedelta(seconds=1)):
            self.fail(5)
            self.assertEqual(self.attempt(PASSWORD).status_code, 429)
            time.sleep(1.5)
            self.assertEqual(self.attempt(PASSWORD).status_code, 302)

    def test_default_cooloff_is_30_minutes(self):
        from django.conf import settings
        self.assertEqual(settings.AXES_COOLOFF_TIME, timedelta(minutes=30))

    def test_axes_reset_unlocks(self):
        self.fail(5)
        call_command("axes_reset", stdout=StringIO())
        self.assertEqual(self.attempt(PASSWORD).status_code, 302)
