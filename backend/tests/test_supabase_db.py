import asyncio
import unittest
from unittest.mock import patch

from backend.database import supabase_db


class _Response:
    def __init__(self, rows):
        self.rows = rows

    def raise_for_status(self):
        pass

    def json(self):
        return self.rows


class _AsyncClient:
    def __init__(self, response):
        self.response = response

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def delete(self, *args, **kwargs):
        return self.response


class DeleteAnalysisTests(unittest.TestCase):
    def _delete(self, rows):
        response = _Response(rows)
        with patch.object(supabase_db, "_get_headers", return_value={"apikey": "test"}), patch.object(
            supabase_db, "SUPABASE_URL", "https://example.supabase.co"
        ), patch.object(
            supabase_db.httpx, "AsyncClient", lambda: _AsyncClient(response)
        ):
            return asyncio.run(supabase_db.delete_analysis("analysis-id", "user-id"))

    def test_returns_true_when_a_row_is_deleted(self):
        self.assertTrue(self._delete([{"id": "analysis-id"}]))

    def test_returns_false_when_no_row_is_deleted(self):
        self.assertFalse(self._delete([]))


if __name__ == "__main__":
    unittest.main()
