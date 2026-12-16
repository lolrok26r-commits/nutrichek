"""The sync server (offline): registration with a mailed code, sign-in, reset and limits."""
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from server.app import App  # noqa: E402
from server.config import Config  # noqa: E402
from server.store import Store  # noqa: E402


def call(app, method, path, payload=None, token=None, ip="10.0.0.1", raw=None):
    body = raw if raw is not None else (json.dumps(payload).encode("utf-8") if payload is not None else b"{}")
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": "",
        "CONTENT_LENGTH": str(len(body)) if method != "GET" else "0",
        "wsgi.input": io.BytesIO(body),
        "REMOTE_ADDR": ip,
    }
    if token:
        environ["HTTP_AUTHORIZATION"] = "Bearer " + token
    seen = {}

    def start(status, headers):
        seen["status"] = int(status.split()[0])
        seen["headers"] = dict(headers)

    out = b"".join(app(environ, start))
    return seen["status"], json.loads(out.decode("utf-8"))


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mail_path = os.path.join(self.tmp.name, "dev-mail.log")
        self.config = Config(db_path=os.path.join(self.tmp.name, "server.db"), dev_mail_path=self.mail_path,
                             rate_max=100)
        self.store = Store(self.config.db_path, code_ttl=900, token_ttl=3600, max_attempts=5,
                           rate_window=600, rate_max=100)
        self.app = App(self.config, store=self.store)
        self.ip = 0

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def _ip(self):
        self.ip += 1
        return "10.0.1.%d" % self.ip

    def code(self, purpose="verify"):
        with open(self.mail_path, encoding="utf-8") as fh:
            records = [json.loads(line) for line in fh if line.strip()]
        return [r for r in records if r["purpose"] == purpose][-1]["code"]

    def register(self, email="anna@example.com", password="secret123", name="Анна", ip=None):
        return call(self.app, "POST", "/api/register", {"email": email, "password": password, "name": name},
                    ip=ip or self._ip())

    def verified(self, email="anna@example.com", password="secret123"):
        self.register(email, password)
        status, data = call(self.app, "POST", "/api/verify", {"email": email, "code": self.code()},
                            ip=self._ip())
        self.assertEqual(status, 200, data)
        return data["token"]

    # ---- main flow ----------------------------------------------------
    def test_register_then_verify_then_use_the_token(self):
        status, data = self.register()
        self.assertEqual(status, 200)
        self.assertTrue(data["need_code"])
        self.assertEqual(len(self.code()), 6)

        status, data = call(self.app, "POST", "/api/verify", {"email": "anna@example.com", "code": "000000"},
                            ip=self._ip())
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "bad_code")

        status, data = call(self.app, "POST", "/api/verify", {"email": "anna@example.com", "code": self.code()},
                            ip=self._ip())
        self.assertEqual(status, 200, data)
        token = data["token"]
        self.assertTrue(data["user"]["verified"])

        status, data = call(self.app, "GET", "/api/me", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(data["user"]["email"], "anna@example.com")
        self.assertEqual(data["user"]["name"], "Анна")

        self.assertEqual(call(self.app, "POST", "/api/logout", token=token)[0], 200)
        self.assertEqual(call(self.app, "GET", "/api/me", token=token)[0], 401)

    def test_login_after_verification(self):
        self.verified()
        status, data = call(self.app, "POST", "/api/login", {"email": "anna@example.com", "password": "secret123"},
                            ip=self._ip())
        self.assertEqual(status, 200, data)
        self.assertTrue(data["token"])
        status, data = call(self.app, "POST", "/api/login", {"email": "anna@example.com", "password": "wrongpass"},
                            ip=self._ip())
        self.assertEqual(status, 401)
        self.assertEqual(data["code"], "bad_credentials")

    def test_an_unverified_address_gets_a_new_code_on_login(self):
        self.register(password="secret123")
        status, data = call(self.app, "POST", "/api/login", {"email": "anna@example.com", "password": "secret123"},
                            ip=self._ip())
        self.assertEqual(status, 403)
        self.assertEqual(data["code"], "need_verify")
        self.assertEqual(len(self.code()), 6)

    def test_the_same_address_cannot_be_registered_twice_after_verification(self):
        self.verified()
        status, data = self.register(email="ANNA@example.com")
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "email_taken")

    def test_registration_can_be_restarted_before_verification(self):
        self.register(password="secret123")
        first = self.code()
        status, data = self.register(password="newsecret1", name="Анна П.")
        self.assertEqual(status, 200, data)
        self.assertNotEqual(self.code(), first)                 # the old code is gone
        status, data = call(self.app, "POST", "/api/verify", {"email": "anna@example.com", "code": first},
                            ip=self._ip())
        self.assertEqual(status, 400)
        status, data = call(self.app, "POST", "/api/verify", {"email": "anna@example.com", "code": self.code()},
                            ip=self._ip())
        self.assertEqual(status, 200, data)

    def test_reset_password_signs_other_devices_out(self):
        old_token = self.verified()
        status, data = call(self.app, "POST", "/api/reset/request", {"email": "anna@example.com"}, ip=self._ip())
        self.assertEqual(status, 200)
        status, data = call(self.app, "POST", "/api/reset/confirm",
                            {"email": "anna@example.com", "code": self.code("reset"), "password": "brandnew12"},
                            ip=self._ip())
        self.assertEqual(status, 200, data)
        self.assertEqual(call(self.app, "GET", "/api/me", token=old_token)[0], 401)     # revoked
        status, data = call(self.app, "POST", "/api/login",
                            {"email": "anna@example.com", "password": "brandnew12"}, ip=self._ip())
        self.assertEqual(status, 200, data)

    def test_reset_never_reveals_whether_the_address_exists(self):
        a = call(self.app, "POST", "/api/reset/request", {"email": "nobody@example.com"}, ip=self._ip())
        self.verified()
        b = call(self.app, "POST", "/api/reset/request", {"email": "anna@example.com"}, ip=self._ip())
        self.assertEqual(a[0], 200)
        self.assertEqual(b[0], 200)
        self.assertEqual(a[1]["need_code"], b[1]["need_code"])

    # ---- limits and errors --------------------------------------------
    def test_a_code_dies_after_too_many_wrong_attempts(self):
        self.register()
        good = self.code()
        for _ in range(5):
            status, data = call(self.app, "POST", "/api/verify",
                                {"email": "anna@example.com", "code": "999999"}, ip=self._ip())
            self.assertEqual(status, 400)
        status, data = call(self.app, "POST", "/api/verify", {"email": "anna@example.com", "code": good},
                            ip=self._ip())
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "too_many_attempts")

    def test_an_expired_code_is_refused(self):
        self.register()
        self.store.code_ttl = -1
        self.register(password="secret123")                     # a fresh code that is already expired
        status, data = call(self.app, "POST", "/api/verify", {"email": "anna@example.com", "code": self.code()},
                            ip=self._ip())
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "code_expired")

    def test_an_expired_token_is_refused(self):
        token = self.verified()
        self.store.token_ttl = -1
        # a token issued now with a negative lifetime is already dead
        dead = self.store.issue_token(self.store.user_by_email("anna@example.com")["id"])
        self.assertEqual(call(self.app, "GET", "/api/me", token=dead)[0], 401)
        self.assertEqual(call(self.app, "GET", "/api/me", token=token)[0], 200)

    def test_rate_limit_per_address(self):
        self.store.rate_max = 2
        for _ in range(2):
            self.assertEqual(self.register(ip="10.9.9.9")[0], 200)
        status, data = self.register(ip="10.9.9.9")
        self.assertEqual(status, 429)
        self.assertEqual(data["code"], "rate_limit")

    def test_validation(self):
        status, data = self.register(email="not-an-email")
        self.assertEqual((status, data["code"]), (400, "invalid_email"))
        status, data = self.register(password="short")
        self.assertEqual((status, data["code"]), (400, "weak_password"))
        status, data = call(self.app, "POST", "/api/verify", {"email": "anna@example.com", "code": "12"},
                            ip=self._ip())
        self.assertEqual((status, data["code"]), (400, "bad_code"))
        status, data = call(self.app, "POST", "/api/login", raw=b"{not json", ip=self._ip())
        self.assertEqual((status, data["code"]), (400, "bad_json"))

    def test_unknown_address_and_health(self):
        self.assertEqual(call(self.app, "GET", "/api/nothing")[0], 404)
        status, data = call(self.app, "GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["service"], "nutrichek-sync")
        self.assertEqual(data["mail"], "dev")

    def test_health_says_smtp_when_it_is_configured(self):
        self.config.smtp_host = "smtp.example.com"
        self.config.smtp_user = "mailer"
        self.assertEqual(call(self.app, "GET", "/health")[1]["mail"], "smtp")


if __name__ == "__main__":
    unittest.main()
