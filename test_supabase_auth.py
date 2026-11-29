import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from x10web.store import Store
from x10web.supabase_auth import SupabaseAuth


class _Response:
    status_code = 200
    content = b"{}"

    def json(self):
        return {
            "id": "d9428888-122b-11e1-b85c-61cd3cbb3210",
            "email": "student@example.com",
            "user_metadata": {
                "full_name": "Sinh Vien X10",
                "avatar_url": "https://example.com/avatar.png",
            },
        }


class TestSupabaseAuth(unittest.TestCase):
    def test_verify_uses_auth_user_endpoint_and_short_cache(self):
        auth = SupabaseAuth("https://project.supabase.co", "sb_publishable_test")
        with patch("x10web.supabase_auth.requests.get", return_value=_Response()) as request:
            first = auth.verify("a.b.c")
            second = auth.verify("a.b.c")
        self.assertEqual(first.sub, "d9428888-122b-11e1-b85c-61cd3cbb3210")
        self.assertEqual(second.email, "student@example.com")
        self.assertEqual(request.call_count, 1)
        self.assertNotIn("a.b.c", json.dumps(auth.public_config()))

    def test_supabase_identity_reuses_prior_google_user(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "web.sqlite", source="DEMO")
            _, google = store.login_google("google-sub", "student@example.com", "Old Name")
            supabase = store.supabase_identity(
                "d9428888-122b-11e1-b85c-61cd3cbb3210",
                "student@example.com",
                "New Name",
                "https://example.com/avatar.png",
            )
            again = store.supabase_identity(
                "d9428888-122b-11e1-b85c-61cd3cbb3210",
                "student@example.com",
                "New Name",
            )
            self.assertEqual(supabase["user_id"], google["user_id"])
            self.assertEqual(again["user_id"], google["user_id"])
            self.assertEqual(again["auth_provider"], "supabase")

    def test_rejects_unsafe_url_and_malformed_token(self):
        with self.assertRaises(ValueError):
            SupabaseAuth("http://project.supabase.co", "key")
        auth = SupabaseAuth("https://project.supabase.co", "key")
        with self.assertRaises(PermissionError):
            auth.verify("not-a-jwt")


if __name__ == "__main__":
    unittest.main()
