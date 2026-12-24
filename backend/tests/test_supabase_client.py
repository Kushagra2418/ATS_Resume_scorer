import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from frontend.services import supabase_client


class SupabaseClientAuthTests(unittest.TestCase):
    def setUp(self):
        supabase_client._fetch_auth_settings.clear()

    def test_humanize_known_errors(self):
        cases = [
            ("Invalid login credentials", "Wrong email or password"),
            ("Email not confirmed", "Email not confirmed yet"),
            ("User already registered", "already exists"),
            ("Password should be at least 6 characters", "minimum 6 characters"),
            ("Unable to validate email address: invalid format", "valid email"),
            ("Signups not allowed for this instance", "disabled"),
            ("Unsupported provider: provider is not enabled", "not enabled"),
            ("[Errno -2] Name or service not known", "Could not reach Supabase Auth"),
            ("email rate limit exceeded", "rate limit reached"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertIn(expected, supabase_client._humanize(Exception(raw)))

    def test_sign_in_validates_empty_and_invalid_inputs(self):
        with patch.object(supabase_client, "_missing_config", return_value=None):
            self.assertIn("enter your email", supabase_client.sign_in_with_password("", "secret")["error"])
            self.assertIn("valid email", supabase_client.sign_in_with_password("bad-email", "secret")["error"])
            self.assertIn("enter your password", supabase_client.sign_in_with_password("a@b.com", "")["error"])

    def test_sign_up_validates_short_password(self):
        with patch.object(supabase_client, "_missing_config", return_value=None):
            res = supabase_client.sign_up_with_password("a@b.com", "123")
            self.assertIn("minimum 6 characters", res["error"])

    def test_sign_up_creates_confirmed_user_via_backend_and_signs_in(self):
        backend_resp = MagicMock(status_code=201)
        backend_resp.json.return_value = {"user_id": "u1", "email": "new@example.com"}
        session = {
            "access_token": "acc",
            "refresh_token": "ref",
            "user_id": "u1",
            "email": "new@example.com",
        }
        with patch.object(supabase_client, "_missing_config", return_value=None), patch.object(
            supabase_client.httpx, "post", return_value=backend_resp
        ) as mock_post, patch.object(
            supabase_client, "sign_in_with_password", return_value=session
        ) as mock_signin:
            res = supabase_client.sign_up_with_password("  New@Example.com ", "secret123")
            self.assertEqual(res, session)
            mock_post.assert_called_once()
            self.assertEqual(
                mock_post.call_args.kwargs["json"],
                {"email": "new@example.com", "password": "secret123"},
            )
            mock_signin.assert_called_once_with("new@example.com", "secret123")

    def test_sign_up_returns_backend_conflict_error(self):
        backend_resp = MagicMock(status_code=409)
        backend_resp.json.return_value = {"detail": "An account with this email already exists — try signing in."}
        with patch.object(supabase_client, "_missing_config", return_value=None), patch.object(
            supabase_client.httpx, "post", return_value=backend_resp
        ):
            res = supabase_client.sign_up_with_password("dup@example.com", "secret123")
            self.assertIn("already exists", res["error"])

    def test_sign_up_falls_back_when_backend_lacks_service_key(self):
        backend_resp = MagicMock(status_code=503)
        fake_client = MagicMock()
        fake_client.auth.sign_up.return_value = SimpleNamespace(
            session=None,
            user=SimpleNamespace(id="u1", email="dup@example.com", identities=[]),
        )
        with patch.object(supabase_client, "_missing_config", return_value=None), patch.object(
            supabase_client.httpx, "post", return_value=backend_resp
        ), patch.object(
            supabase_client, "get_client", return_value=fake_client
        ):
            res = supabase_client.sign_up_with_password("DUP@Example.com", "secret123")
            self.assertIn("already exists", res["error"])

    def test_google_oauth_url_blocked_when_provider_disabled(self):
        fake_resp = MagicMock(status_code=200)
        fake_resp.json.return_value = {"external": {"google": False, "email": True}}
        with patch.object(supabase_client, "_missing_config", return_value=None), patch.object(
            supabase_client, "SUPABASE_URL", "https://example.supabase.co"
        ), patch.object(
            supabase_client, "SUPABASE_ANON_KEY", "anon"
        ), patch.object(
            supabase_client.httpx, "get", return_value=fake_resp
        ):
            res = supabase_client.google_oauth_url()
            self.assertIn("not enabled", res["error"])

    def test_google_oauth_url_returns_url_when_provider_enabled(self):
        fake_resp = MagicMock(status_code=200)
        fake_resp.json.return_value = {"external": {"google": True, "email": True}}
        fake_client = MagicMock()
        fake_client.auth.sign_in_with_oauth.return_value = SimpleNamespace(url="https://auth.example.com/google")
        with patch.object(supabase_client, "_missing_config", return_value=None), patch.object(
            supabase_client, "SUPABASE_URL", "https://example.supabase.co"
        ), patch.object(
            supabase_client, "SUPABASE_ANON_KEY", "anon"
        ), patch.object(
            supabase_client.httpx, "get", return_value=fake_resp
        ), patch.object(
            supabase_client, "get_client", return_value=fake_client
        ):
            res = supabase_client.google_oauth_url()
            self.assertEqual(res, {"url": "https://auth.example.com/google"})

    def test_reset_password_and_resend_confirmation(self):
        fake_client = MagicMock()
        with patch.object(supabase_client, "_missing_config", return_value=None), patch.object(
            supabase_client, "get_client", return_value=fake_client
        ):
            self.assertEqual(
                supabase_client.reset_password_for_email(" Test@Example.com "),
                {"sent": True, "email": "test@example.com"},
            )
            fake_client.auth.reset_password_for_email.assert_called_once()
            self.assertEqual(
                supabase_client.resend_confirmation_email(" Test@Example.com "),
                {"sent": True, "email": "test@example.com"},
            )
            fake_client.auth.resend.assert_called_once()

    def test_update_password_uses_bearer_token(self):
        fake_resp = MagicMock(status_code=200)
        with patch.object(supabase_client, "_missing_config", return_value=None), patch.object(
            supabase_client, "SUPABASE_URL", "https://example.supabase.co"
        ), patch.object(
            supabase_client, "SUPABASE_ANON_KEY", "anon"
        ), patch.object(
            supabase_client.httpx, "put", return_value=fake_resp
        ) as mock_put:
            res = supabase_client.update_password("tok123", "newpass123")
            self.assertEqual(res, {"updated": True})
            self.assertEqual(
                mock_put.call_args.kwargs["headers"]["Authorization"],
                "Bearer tok123",
            )


if __name__ == "__main__":
    unittest.main()
