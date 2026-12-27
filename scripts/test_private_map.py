#!/usr/bin/env python3
"""Tests for scripts/private_map.py, with GitHub and Supabase replaced by fakes."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import private_map  # noqa: E402

URL = "https://abcdefgh.supabase.co"
PUBLISHABLE = "sb_publishable_example"
SECRET = "sb_secret_example"
PRIVATE_ENV = {
    "REPOSITORY_PRIVATE": "true",
    "SUPABASE_URL": URL,
    "SUPABASE_PUBLISHABLE_KEY": PUBLISHABLE,
    "SUPABASE_SECRET_KEY": SECRET,
    "GITHUB_TOKEN": "ghs_example",
    "GITHUB_REPOSITORY": "example-org/operational-area-map",
    "PAGES_HOST": "map.example.org",
}


class FakeResponse:
    def __init__(self, status, body):
        self.status = status
        self._body = b"" if body is None else json.dumps(body).encode("utf-8")
        self.headers = {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    """Records requests and answers them from a list of (status, body) replies."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, request, timeout=None):
        body = json.loads(request.data) if request.data else None
        self.requests.append({
            "method": request.get_method(),
            "url": request.full_url,
            "headers": {name.lower(): value for name, value in request.header_items()},
            "body": body,
        })
        status, reply = self.replies.pop(0)
        if status >= 400:
            raise urllib.error.HTTPError(request.full_url, status, "error", {}, io.BytesIO(json.dumps(reply).encode()))
        return FakeResponse(status, reply)


def run_quietly(argv, environ):
    """Run a command without letting its ::error:: lines reach the build log."""
    with contextlib.redirect_stdout(io.StringIO()):
        return private_map.main(argv, environ)


def collaborators(start, count):
    return [{"id": start + i, "login": f"user{start + i}"} for i in range(count)]


class DeploymentModeTests(unittest.TestCase):
    def test_public_repository_without_supabase_is_public(self):
        self.assertEqual(private_map.deployment_mode({"REPOSITORY_PRIVATE": "false"}), "public")
        self.assertEqual(private_map.deployment_mode({"REPOSITORY_PRIVATE": " False "}), "public")

    def test_unknown_visibility_without_supabase_fails_closed(self):
        for value in (None, "", "maybe", "1"):
            env = {} if value is None else {"REPOSITORY_PRIVATE": value}
            with self.assertRaisesRegex(private_map.ConfigError, "Could not tell whether this repository is private"):
                private_map.deployment_mode(env)

    def test_complete_settings_do_not_need_the_visibility(self):
        env = {k: v for k, v in PRIVATE_ENV.items() if k != "REPOSITORY_PRIVATE"}
        self.assertEqual(private_map.deployment_mode(env), "private")

    def test_private_repository_without_supabase_fails_closed(self):
        with self.assertRaisesRegex(private_map.ConfigError, "would be published on public GitHub Pages"):
            private_map.deployment_mode({"REPOSITORY_PRIVATE": "true"})

    def test_complete_settings_make_a_private_map(self):
        self.assertEqual(private_map.deployment_mode(PRIVATE_ENV), "private")
        public_repo = dict(PRIVATE_ENV, REPOSITORY_PRIVATE="false")
        self.assertEqual(private_map.deployment_mode(public_repo), "private")

    def test_partial_settings_name_what_is_missing(self):
        for missing in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "SUPABASE_SECRET_KEY"):
            env = dict(PRIVATE_ENV, **{missing: "  "})
            with self.assertRaisesRegex(private_map.ConfigError, missing):
                private_map.deployment_mode(env)

    def test_rejects_a_url_that_is_not_the_project_url(self):
        for url in ("http://abcdefgh.supabase.co", "https://abcdefgh.supabase.co/rest/v1", "abcdefgh.supabase.co"):
            with self.assertRaisesRegex(private_map.ConfigError, "project URL"):
                private_map.deployment_mode(dict(PRIVATE_ENV, SUPABASE_URL=url))
        self.assertEqual(private_map.supabase_base_url(URL + "/"), URL)

    def test_refuses_a_private_map_on_the_shared_github_io_address(self):
        for host in ("example-org.github.io", "EXAMPLE-ORG.GITHUB.IO.", "github.io"):
            with self.assertRaisesRegex(private_map.ConfigError, "shares with every other Pages site"):
                private_map.deployment_mode(dict(PRIVATE_ENV, PAGES_HOST=host))
        with self.assertRaisesRegex(private_map.ConfigError, "Could not read the GitHub Pages address"):
            private_map.deployment_mode(dict(PRIVATE_ENV, PAGES_HOST=""))

    def test_shared_address_allowed_only_when_maintainers_say_so(self):
        env = dict(PRIVATE_ENV, PAGES_HOST="example-org.github.io", MAP_ALLOW_SHARED_ORIGIN="true")
        self.assertEqual(private_map.deployment_mode(env), "private")
        with self.assertRaises(private_map.ConfigError):
            private_map.deployment_mode(dict(env, MAP_ALLOW_SHARED_ORIGIN="yes"))

    def test_public_map_does_not_need_a_custom_domain(self):
        env = {"REPOSITORY_PRIVATE": "false", "PAGES_HOST": "utmverse.github.io"}
        self.assertEqual(private_map.deployment_mode(env), "public")

    def test_rejects_the_publishable_key_used_as_the_secret(self):
        with self.assertRaisesRegex(private_map.ConfigError, "different key"):
            private_map.deployment_mode(dict(PRIVATE_ENV, SUPABASE_SECRET_KEY=PUBLISHABLE))


class ConfigScriptTests(unittest.TestCase):
    def read_settings(self, script):
        prefix = "window.OAM_CONFIG = "
        start = script.index(prefix) + len(prefix)
        return json.loads(script[start:].rstrip().rstrip(";"))

    def test_public_config_names_only_the_repository(self):
        self.assertEqual(self.read_settings(private_map.config_script({}, "public")), {})
        script = private_map.config_script({"GITHUB_REPOSITORY": "example-org/operational-area-map"}, "public")
        self.assertEqual(self.read_settings(script), {"githubRepository": "example-org/operational-area-map"})

    def test_private_config_holds_only_public_settings(self):
        script = private_map.config_script(PRIVATE_ENV, "private")
        self.assertEqual(self.read_settings(script), {
            "githubRepository": "example-org/operational-area-map",
            "supabaseUrl": URL,
            "supabasePublishableKey": PUBLISHABLE,
        })
        self.assertNotIn(SECRET, script, "the secret key must never reach the pages")

    def test_write_config_uses_the_decided_mode_without_the_secret(self):
        env = {"MAP_ACCESS_MODE": "private", "SUPABASE_URL": URL, "SUPABASE_PUBLISHABLE_KEY": PUBLISHABLE,
               "GITHUB_REPOSITORY": "example-org/operational-area-map"}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "config.js")
            self.assertEqual(run_quietly(["private_map.py", "write-config", path], env), 0)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(self.read_settings(handle.read())["supabasePublishableKey"], PUBLISHABLE)
            for broken in ({"MAP_ACCESS_MODE": "bogus"}, {"MAP_ACCESS_MODE": "private"},
                           {"MAP_ACCESS_MODE": "public", "GITHUB_REPOSITORY": "not a repository"}):
                self.assertEqual(run_quietly(["private_map.py", "write-config", path], broken), 1, broken)

    def test_write_config_command(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "config.js")
            self.assertEqual(run_quietly(["private_map.py", "write-config", path], PRIVATE_ENV), 0)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(self.read_settings(handle.read())["supabaseUrl"], URL)
            self.assertEqual(run_quietly(["private_map.py", "write-config", path], {"REPOSITORY_PRIVATE": "true"}), 1)

    def test_check_mode_writes_the_step_output(self):
        with tempfile.TemporaryDirectory() as folder:
            output = os.path.join(folder, "output")
            self.assertEqual(run_quietly(["private_map.py", "check-mode"], dict(PRIVATE_ENV, GITHUB_OUTPUT=output)), 0)
            with open(output, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "mode=private\n")


class PublishTests(unittest.TestCase):
    def write_geojson(self, folder, data):
        path = os.path.join(folder, "map.geojson")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        return path

    def test_upserts_the_current_map(self):
        data = {"type": "FeatureCollection", "features": [{"type": "Feature"}, {"type": "Feature"}]}
        opener = FakeOpener((201, None))
        with tempfile.TemporaryDirectory() as folder:
            count = private_map.publish_map_data(PRIVATE_ENV, self.write_geojson(folder, data), opener)
        self.assertEqual(count, 2)
        request = opener.requests[0]
        self.assertEqual(request["method"], "POST")
        self.assertEqual(request["url"], f"{URL}/rest/v1/map_data?on_conflict=id")
        self.assertEqual(request["headers"]["apikey"], SECRET)
        self.assertEqual(request["headers"]["authorization"], f"Bearer {SECRET}")
        self.assertEqual(request["headers"]["prefer"], "resolution=merge-duplicates,return=minimal")
        self.assertEqual(len(request["body"]), 1)
        self.assertEqual(request["body"][0]["id"], "current")
        self.assertEqual(request["body"][0]["geojson"], data)

    def test_reports_a_refused_upload(self):
        opener = FakeOpener((404, {"message": "relation \"public.map_data\" does not exist"}))
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_geojson(folder, {"type": "FeatureCollection", "features": []})
            with self.assertRaisesRegex(RuntimeError, "setup.sql"):
                private_map.publish_map_data(PRIVATE_ENV, path, opener)

    def test_rejects_anything_but_a_feature_collection(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_geojson(folder, {"type": "Feature"})
            with self.assertRaisesRegex(private_map.ConfigError, "FeatureCollection"):
                private_map.publish_map_data(PRIVATE_ENV, path, FakeOpener())


class SyncAccessTests(unittest.TestCase):
    def test_lists_every_page_of_collaborators(self):
        opener = FakeOpener((200, collaborators(1, 100)), (200, collaborators(101, 3) + [{"id": 5, "login": "user5"}]))
        accounts = private_map.repository_accounts(PRIVATE_ENV, opener)
        self.assertEqual(len(accounts), 103, "duplicates are listed once")
        self.assertTrue(all(isinstance(a["github_user_id"], str) for a in accounts))
        first, second = opener.requests
        self.assertIn("/repos/example-org/operational-area-map/collaborators?affiliation=all&per_page=100&page=1", first["url"])
        self.assertTrue(second["url"].endswith("page=2"))
        self.assertEqual(first["headers"]["authorization"], "Bearer ghs_example")

    def test_replaces_the_access_list(self):
        opener = FakeOpener(
            (200, [{"id": 42, "login": "Octocat"}, {"id": 7, "login": "alice"}]),
            (200, [{"github_user_id": "7", "github_login": "alice"}, {"github_user_id": "9", "github_login": "zoe"}]),
            (200, 2),
        )
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            count, stored = private_map.sync_access(PRIVATE_ENV, opener)
        self.assertEqual((count, stored), (2, 2))
        self.assertIn("Adding 1: Octocat", output.getvalue())
        self.assertIn("Removing 1: zoe", output.getvalue())
        read = opener.requests[1]
        self.assertEqual((read["method"], read["url"]), ("GET", f"{URL}/rest/v1/map_access?select=github_user_id,github_login"))
        self.assertEqual(read["headers"]["apikey"], SECRET)
        rpc = opener.requests[2]
        self.assertEqual(rpc["url"], f"{URL}/rest/v1/rpc/replace_map_access")
        self.assertEqual(rpc["headers"]["apikey"], SECRET)
        self.assertEqual(rpc["body"], {"accounts": [
            {"github_user_id": "7", "github_login": "alice"},
            {"github_user_id": "42", "github_login": "Octocat"},
        ]})

    def test_never_clears_the_list_on_an_empty_answer(self):
        opener = FakeOpener((200, []))
        with self.assertRaisesRegex(RuntimeError, "left unchanged"):
            private_map.sync_access(PRIVATE_ENV, opener)
        self.assertEqual(len(opener.requests), 1, "Supabase must not be called")

    def test_explains_a_token_that_cannot_list_collaborators(self):
        opener = FakeOpener((403, {"message": "Resource not accessible by integration"}))
        with self.assertRaisesRegex(RuntimeError, "MAP_ACCESS_GITHUB_TOKEN"):
            private_map.sync_access(PRIVATE_ENV, opener)

    def test_reports_a_refused_sync(self):
        opener = FakeOpener((200, collaborators(1, 1)), (200, []), (401, {"message": "Invalid API key"}))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "did not accept the access list"):
            private_map.sync_access(PRIVATE_ENV, opener)

    def test_reports_an_unreadable_access_list(self):
        opener = FakeOpener((200, collaborators(1, 1)), (401, {"message": "Invalid API key"}))
        with self.assertRaisesRegex(RuntimeError, "Reading the current access list failed"):
            private_map.sync_access(PRIVATE_ENV, opener)

    def current_list(self, count):
        return [{"github_user_id": str(i), "github_login": f"user{i}"} for i in range(1, count + 1)]

    def test_refuses_to_remove_more_than_half_the_list(self):
        opener = FakeOpener((200, collaborators(1, 3)), (200, self.current_list(10)))
        with self.assertRaisesRegex(RuntimeError, "would remove 7 of the 10 accounts"):
            private_map.sync_access(PRIVATE_ENV, opener)
        self.assertEqual(len(opener.requests), 2, "the access list must not be replaced")

    def test_large_removal_goes_ahead_when_a_maintainer_confirms(self):
        opener = FakeOpener((200, collaborators(1, 3)), (200, self.current_list(10)), (200, 3))
        env = dict(PRIVATE_ENV, MAP_ACCESS_ALLOW_LARGE_REMOVAL="true")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(private_map.sync_access(env, opener), (3, 3))

    def test_small_lists_and_moderate_removals_need_no_confirmation(self):
        for current, kept in ((3, 1), (10, 5)):
            opener = FakeOpener((200, collaborators(1, kept)), (200, self.current_list(current)), (200, kept))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(private_map.sync_access(PRIVATE_ENV, opener), (kept, kept), (current, kept))

    def test_command_fails_cleanly_without_settings(self):
        self.assertEqual(run_quietly(["private_map.py", "sync-access"], {}), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
