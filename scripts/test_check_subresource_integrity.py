#!/usr/bin/env python3
"""Tests for scripts/check_subresource_integrity.py."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_subresource_integrity as sri  # noqa: E402

HASH = "sha384-cxOPjt7s7Iz04uaHJceBmS+qpjv2JkIHNVcuOrM+YHwZOmJGBXI00mdUXEq65HTH"


class HtmlTests(unittest.TestCase):
    def test_pinned_script_and_stylesheet_pass(self):
        page = (
            f'<link rel="stylesheet" href="https://unpkg.com/x.css" integrity="{HASH}" crossorigin="">'
            f'<script src="https://unpkg.com/x.js" integrity="{HASH}" crossorigin=""></script>'
        )
        self.assertEqual(sri.html_problems(page), [])

    def test_unpinned_third_party_files_fail(self):
        page = '<script src="https://unpkg.com/x.js"></script><link rel="stylesheet" href="//cdn.example/x.css">'
        self.assertEqual(sri.html_problems(page), [
            "https://unpkg.com/x.js has no integrity hash",
            "//cdn.example/x.css has no integrity hash",
        ])

    def test_hash_without_crossorigin_fails(self):
        page = f'<script src="https://unpkg.com/x.js" integrity="{HASH}"></script>'
        self.assertEqual(sri.html_problems(page), ["https://unpkg.com/x.js has an integrity hash but no crossorigin attribute"])

    def test_malformed_hash_fails(self):
        page = '<script src="https://unpkg.com/x.js" integrity="md5-abc" crossorigin=""></script>'
        self.assertEqual(sri.html_problems(page), ["https://unpkg.com/x.js has no integrity hash"])

    def test_reads_tags_the_way_a_browser_does(self):
        page = (
            "<script src='https://unpkg.com/single.js'></script>"
            "<script src=https://unpkg.com/unquoted.js></script>"
            '<SCRIPT SRC="https://unpkg.com/upper.js"></SCRIPT>'
            '<script data-src="local.js" src="https://unpkg.com/decoy.js"></script>'
            "<link rel='stylesheet preload' href='https://unpkg.com/single.css'>"
        )
        self.assertEqual(sri.html_problems(page), [
            "https://unpkg.com/single.js has no integrity hash",
            "https://unpkg.com/unquoted.js has no integrity hash",
            "https://unpkg.com/upper.js has no integrity hash",
            "https://unpkg.com/decoy.js has no integrity hash",
            "https://unpkg.com/single.css has no integrity hash",
        ])

    def test_the_first_of_a_repeated_attribute_counts(self):
        page = f'<script src="https://unpkg.com/x.js" integrity="" integrity="{HASH}" crossorigin></script>'
        self.assertEqual(sri.html_problems(page), ["https://unpkg.com/x.js has no integrity hash"])

    def test_markup_inside_a_script_is_not_a_tag(self):
        page = "<script>const html = '<script src=\"https://unpkg.com/inside.js\"><\\/script>';</script>"
        self.assertEqual(sri.html_problems(page), [])

    def test_preloaded_code_and_styles_must_be_pinned(self):
        page = (
            '<link rel="modulepreload" href="https://cdn.example/x.mjs">'
            '<link rel="preload" as="script" href="https://cdn.example/y.js">'
            '<link rel="preload" as="style" href="https://cdn.example/z.css">'
            '<link rel="preload" as="image" href="https://cdn.example/picture.png">'
        )
        self.assertEqual(sri.html_problems(page), [
            "https://cdn.example/x.mjs has no integrity hash",
            "https://cdn.example/y.js has no integrity hash",
            "https://cdn.example/z.css has no integrity hash",
        ])

    def test_own_files_and_other_links_are_ignored(self):
        page = (
            '<script src="config.js"></script><script src="auth.js"></script><script>inline()</script>'
            '<link rel="icon" href="https://example.com/favicon.ico"><a href="https://example.com">x</a>'
        )
        self.assertEqual(sri.html_problems(page), [])


class AuthScriptTests(unittest.TestCase):
    def test_pinned_supabase_passes(self):
        script = (
            "const SUPABASE_JS_URL = 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.121.0/dist/umd/supabase.js';\n"
            f"const SUPABASE_JS_INTEGRITY = '{HASH}';\n"
        )
        self.assertEqual(sri.auth_script_problems(script), [])

    def test_floating_version_or_missing_hash_fails(self):
        script = "const SUPABASE_JS_URL = 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/dist/umd/supabase.js';\n"
        self.assertEqual(sri.auth_script_problems(script), [
            "auth.js must load an exact supabase-js version (x.y.z) from jsDelivr",
            "auth.js must pin supabase-js with an integrity hash",
            "auth.js refers to another third-party script, https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/dist/umd/supabase.js, which is not pinned",
        ])

    def test_another_script_address_in_auth_js_is_flagged(self):
        script = (
            "const SUPABASE_JS_URL = 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.121.0/dist/umd/supabase.js';\n"
            f"const SUPABASE_JS_INTEGRITY = '{HASH}';\n"
            "loadScript('https://cdn.example/extra.js');\n"
        )
        self.assertEqual(sri.auth_script_problems(script), [
            "auth.js refers to another third-party script, https://cdn.example/extra.js, which is not pinned",
        ])

    def test_the_real_pages_and_auth_script_pass(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        paths = [os.path.join(root, name) for name in ("index.html", "submit.html", "auth.js")]
        for path in paths:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            problems = sri.auth_script_problems(text) if path.endswith(".js") else sri.html_problems(text)
            self.assertEqual(problems, [], path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
