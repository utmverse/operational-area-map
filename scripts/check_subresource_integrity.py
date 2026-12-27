#!/usr/bin/env python3
"""Fail when a page loads a third-party script or stylesheet without a hash.

In a private deployment the sign-in session lives in the visitor's browser, so
a tampered copy of a third-party file could read it, and the map data with it.
Subresource Integrity makes the browser refuse any copy whose hash does not
match the one in the page.

Usage: check_subresource_integrity.py <page.html | auth.js> ...
"""

import re
import sys
from html.parser import HTMLParser

HASH = re.compile(r"^sha(256|384|512)-[A-Za-z0-9+/]+={0,2}$")
PINNED_SUPABASE_URL = re.compile(
    r"SUPABASE_JS_URL\s*=\s*'https://cdn\.jsdelivr\.net/npm/@supabase/supabase-js@\d+\.\d+\.\d+/[^']+'"
)
SUPABASE_INTEGRITY = re.compile(r"SUPABASE_JS_INTEGRITY\s*=\s*'(sha(?:256|384|512)-[A-Za-z0-9+/]+={0,2})'")
SCRIPT_URL = re.compile(r"https?://[^\s'\"`<>]+?\.m?js\b", re.IGNORECASE)


class _TagCollector(HTMLParser):
    """Collects <script> and <link> tags the way a browser reads them: any
    quoting, case-insensitive names, and the first of any repeated attribute."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []

    def handle_starttag(self, tag, attrs):
        if tag not in ("script", "link"):
            return
        attributes = {}
        for name, value in attrs:
            attributes.setdefault(name.lower(), (value or "").strip())
        self.tags.append((tag, attributes))

    handle_startendtag = handle_starttag


def _loads_code_or_styles(attributes):
    """True for links that load a stylesheet or script: stylesheet, modulepreload,
    and preload links for scripts and styles."""
    rel = attributes.get("rel", "").lower().split()
    if "stylesheet" in rel or "modulepreload" in rel:
        return True
    return "preload" in rel and attributes.get("as", "").lower() in ("script", "style")


def html_problems(text):
    """List third-party scripts and stylesheets that are not pinned by a hash."""
    collector = _TagCollector()
    collector.feed(text)
    collector.close()
    problems = []
    for tag, attributes in collector.tags:
        url = attributes.get("src" if tag == "script" else "href", "")
        if not re.match(r"^(https?:)?//", url, re.IGNORECASE):
            continue
        if tag == "link" and not _loads_code_or_styles(attributes):
            continue
        if not HASH.match(attributes.get("integrity", "")):
            problems.append(f"{url} has no integrity hash")
        elif "crossorigin" not in attributes:
            problems.append(f"{url} has an integrity hash but no crossorigin attribute")
    return problems


def auth_script_problems(text):
    """Check that auth.js loads an exact Supabase version, pinned by a hash."""
    problems = []
    if not PINNED_SUPABASE_URL.search(text):
        problems.append("auth.js must load an exact supabase-js version (x.y.z) from jsDelivr")
    if not SUPABASE_INTEGRITY.search(text):
        problems.append("auth.js must pin supabase-js with an integrity hash")
    pinned = PINNED_SUPABASE_URL.search(text)
    pinned_url = pinned.group(0).split("'")[1] if pinned else None
    for url in sorted(set(SCRIPT_URL.findall(text))):
        if url != pinned_url:
            problems.append(f"auth.js refers to another third-party script, {url}, which is not pinned")
    return problems


def main(paths):
    if not paths:
        print(__doc__)
        return 2
    failures = 0
    for path in paths:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
        problems = auth_script_problems(text) if path.endswith(".js") else html_problems(text)
        for problem in problems:
            print(f"ERROR: {path}: {problem}")
        failures += len(problems)
    if failures:
        return 1
    print(f"Every third-party script and stylesheet is pinned by an integrity hash ({len(paths)} files checked).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
