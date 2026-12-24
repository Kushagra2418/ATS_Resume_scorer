import asyncio
import unittest
from unittest.mock import patch

from backend.database import supabase_db


class _Response:
    def __init__(self, rows, status_code=200, text=""):
        self.rows = rows
        self.status_code = status_code
        self.text = text

    def raise_for_status(self):
        pass

    def json(self):
        return self.rows


class _AsyncClient:
    def __init__(self, response, capture=None):
        self.response = response
        self.capture = capture

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def delete(self, *args, **kwargs):
        return self.response

    async def post(self, *args, **kwargs):
        if self.capture is not None:
            self.capture["args"] = args
            self.capture["kwargs"] = kwargs
        return self.response


class DeleteAnalysisTests(unittest.TestCase):
    def _delete(self, rows):
        response = _Response(rows)
        with patch.object(supabase_db, "_get_headers", return_value={"apikey": "test"}), patch.object(
            supabase_db, "SUPABASE_URL", "https://example.supabase.co"
        ), patch.object(
            supabase_db.httpx, "AsyncClient", lambda *a, **kw: _AsyncClient(response)
        ):
            return asyncio.run(supabase_db.delete_analysis("analysis-id", "user-id"))

    def test_returns_true_when_a_row_is_deleted(self):
        self.assertTrue(self._delete([{"id": "analysis-id"}]))

    def test_returns_false_when_no_row_is_deleted(self):
        self.assertFalse(self._delete([]))


class CreateConfirmedUserTests(unittest.TestCase):
    def test_creates_confirmed_user_with_email_confirm_true(self):
        capture = {}
        response = _Response({"id": "user-123", "email": "new@example.com"}, status_code=200)
        with patch.object(supabase_db, "_get_headers", return_value={"apikey": "service"}), patch.object(
            supabase_db, "SUPABASE_URL", "https://example.supabase.co"
        ), patch.object(
            supabase_db.httpx, "AsyncClient", lambda *a, **kw: _AsyncClient(response, capture)
        ):
            res = asyncio.run(supabase_db.create_confirmed_user("new@example.com", "secret123"))
        self.assertEqual(res, {"user_id": "user-123", "email": "new@example.com"})
        self.assertEqual(capture["kwargs"]["json"]["email_confirm"], True)
        self.assertTrue(capture["args"][0].endswith("/auth/v1/admin/users"))

    def test_returns_409_when_email_already_exists(self):
        response = _Response(
            {"error_code": "email_exists", "msg": "A user with this email address has already been registered"},
            status_code=422,
        )
        with patch.object(supabase_db, "_get_headers", return_value={"apikey": "service"}), patch.object(
            supabase_db, "SUPABASE_URL", "https://example.supabase.co"
        ), patch.object(
            supabase_db.httpx, "AsyncClient", lambda *a, **kw: _AsyncClient(response)
        ):
            res = asyncio.run(supabase_db.create_confirmed_user("dup@example.com", "secret123"))
        self.assertEqual(res["status_code"], 409)
        self.assertIn("already exists", res["error"])

    def test_returns_503_when_service_key_missing(self):
        with patch.object(supabase_db, "_get_headers", return_value=None):
            res = asyncio.run(supabase_db.create_confirmed_user("a@b.com", "secret123"))
        self.assertEqual(res["status_code"], 503)


if __name__ == "__main__":
    unittest.main()
