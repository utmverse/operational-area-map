#!/usr/bin/env python3
"""Private deployment support: map data and access in Supabase.

A private deployment keeps the map data off GitHub Pages, where every file is
public, and serves it from Supabase to signed-in GitHub accounts that have
access to the repository. Without Supabase settings the map stays public, as
before.

Commands (settings come from the environment):

  check-mode            Decide between the public and the private build and
                        write mode=public|private to $GITHUB_OUTPUT. Fails when
                        the repository is private but Supabase is not set up,
                        so private data is never published on public Pages.
  write-config <path>   Write config.js for the pages: the repository, plus the
                        Supabase project URL and publishable key in private
                        mode. Uses MAP_ACCESS_MODE when the build has already
                        decided it, so this step never needs the secret key.
  publish <geojson>     Store the built map data in Supabase.
  sync-access           Replace the Supabase access list with the GitHub
                        accounts that currently have access to the repository.

Environment: REPOSITORY_PRIVATE, PAGES_HOST, MAP_ALLOW_SHARED_ORIGIN,
MAP_ACCESS_MODE, SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, SUPABASE_SECRET_KEY,
GITHUB_TOKEN, GITHUB_REPOSITORY, MAP_ACCESS_ALLOW_LARGE_REMOVAL, GITHUB_OUTPUT.
"""

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

MAP_DATA_ID = "current"
GITHUB_API = "https://api.github.com"
PAGE_SIZE = 100
# A sync may not remove more than this share of the list unless a maintainer
# confirms it, so a wrong but non-empty answer from GitHub cannot quietly lock
# most people out.
LARGE_REMOVAL_SHARE = 0.5
LARGE_REMOVAL_MINIMUM = 3
SETUP_GUIDE = "docs/private-access.md"
REPOSITORY_NAME = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class ConfigError(Exception):
    """A setting is missing or invalid; the message says how to fix it."""


def _env(environ, name):
    return (environ.get(name) or "").strip()


def deployment_mode(environ):
    """Return "public" or "private" for this build, or raise ConfigError."""
    url = _env(environ, "SUPABASE_URL")
    publishable = _env(environ, "SUPABASE_PUBLISHABLE_KEY")
    secret = _env(environ, "SUPABASE_SECRET_KEY")
    visibility = _env(environ, "REPOSITORY_PRIVATE").lower()

    if not (url or publishable or secret):
        # Without Supabase the data would go on public Pages, so publishing it
        # needs a definite answer that the repository is public.
        if visibility not in ("true", "false"):
            raise ConfigError(
                "Could not tell whether this repository is private (REPOSITORY_PRIVATE is "
                f"{visibility!r}, expected 'true' or 'false'), so the map data was not published."
            )
        if visibility == "true":
            raise ConfigError(
                "This repository is private, but Supabase is not set up, so the map "
                "data would be published on public GitHub Pages. Set the SUPABASE_URL "
                "and SUPABASE_PUBLISHABLE_KEY variables and the SUPABASE_SECRET_KEY "
                f"secret (see {SETUP_GUIDE})."
            )
        return "public"

    missing = [
        name
        for name, value in (
            ("SUPABASE_URL (variable)", url),
            ("SUPABASE_PUBLISHABLE_KEY (variable)", publishable),
            ("SUPABASE_SECRET_KEY (secret)", secret),
        )
        if not value
    ]
    if missing:
        raise ConfigError(
            "Supabase is only partly set up; missing " + ", ".join(missing) + f" (see {SETUP_GUIDE})."
        )
    supabase_base_url(url)
    if secret == publishable:
        raise ConfigError(
            "SUPABASE_SECRET_KEY is the same as SUPABASE_PUBLISHABLE_KEY; the secret key "
            f"is a different key (see {SETUP_GUIDE})."
        )
    check_private_site_address(environ)
    return "private"


def check_private_site_address(environ):
    """Refuse a private map on the shared ORG.github.io address.

    Every Pages site in an organization shares that address, and with it the
    browser storage where the map keeps sign-ins, so any of those sites could
    read them. A domain of the map's own avoids that; MAP_ALLOW_SHARED_ORIGIN
    accepts the shared address where only trusted maintainers can publish.
    """
    host = _env(environ, "PAGES_HOST").lower().rstrip(".")
    if not host:
        raise ConfigError(
            "Could not read the GitHub Pages address (PAGES_HOST is empty); check that Pages is "
            f"enabled with GitHub Actions as its source (see {SETUP_GUIDE})."
        )
    shared = host == "github.io" or host.endswith(".github.io")
    if shared and _env(environ, "MAP_ALLOW_SHARED_ORIGIN").lower() != "true":
        raise ConfigError(
            f"The private map would be served from {host}, an address it shares with every other "
            "Pages site in the organization, which could then read map users' sign-ins. Give it a "
            "custom domain, or, if only trusted maintainers can publish Pages sites in the "
            f"organization, set the MAP_ALLOW_SHARED_ORIGIN variable to true (see {SETUP_GUIDE})."
        )


def supabase_base_url(url):
    """Validate the project URL and return it without a trailing slash."""
    if not (url or "").strip():
        raise ConfigError(f"SUPABASE_URL is not set (see {SETUP_GUIDE}).")
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme != "https" or not parsed.netloc or parsed.path not in ("", "/") or parsed.query:
        raise ConfigError(
            f"SUPABASE_URL must be the project URL, like https://abcdefgh.supabase.co; got {url!r}."
        )
    return f"https://{parsed.netloc}"


def config_script(environ, mode):
    """Return the contents of config.js for the given mode.

    It always names the repository, so the submission tool can open Issues in it
    even when the site has its own domain instead of ORG.github.io/REPO.
    """
    settings = {}
    repository = _env(environ, "GITHUB_REPOSITORY")
    if repository:
        if not REPOSITORY_NAME.match(repository):
            raise ConfigError(f"GITHUB_REPOSITORY must look like owner/name; got {repository!r}.")
        settings["githubRepository"] = repository
    if mode == "private":
        publishable = _env(environ, "SUPABASE_PUBLISHABLE_KEY")
        if not publishable:
            raise ConfigError(f"SUPABASE_PUBLISHABLE_KEY is not set (see {SETUP_GUIDE}).")
        settings["supabaseUrl"] = supabase_base_url(_env(environ, "SUPABASE_URL"))
        settings["supabasePublishableKey"] = publishable
    elif mode != "public":
        raise ConfigError(f"Unknown map access mode {mode!r}; expected 'public' or 'private'.")
    return (
        "// Map access settings, written by the build. Empty settings mean a public map;\n"
        "// a Supabase project means visitors sign in with GitHub first.\n"
        f"window.OAM_CONFIG = {json.dumps(settings, indent=2)};\n"
    )


def _request(opener, method, url, headers, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with opener(request, timeout=60) as response:
            payload = response.read()
            return response.status, json.loads(payload) if payload else None, response.headers
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:500]
        return error.code, detail, error.headers


def _supabase_headers(secret):
    # The new sb_secret_ keys belong in the apikey header; a legacy service_role
    # key also needs to be the bearer token. Supabase accepts the same value in
    # both places for either kind of key.
    return {
        "apikey": secret,
        "Authorization": f"Bearer {secret}",
        "Content-Type": "application/json",
    }


def publish_map_data(environ, geojson_path, opener=urllib.request.urlopen):
    """Store the built FeatureCollection as the current map data."""
    base = supabase_base_url(_env(environ, "SUPABASE_URL"))
    secret = _env(environ, "SUPABASE_SECRET_KEY")
    if not secret:
        raise ConfigError(f"SUPABASE_SECRET_KEY is not set (see {SETUP_GUIDE}).")

    with open(geojson_path, "r", encoding="utf-8") as handle:
        geojson = json.load(handle)
    if not isinstance(geojson, dict) or geojson.get("type") != "FeatureCollection":
        raise ConfigError(f"{geojson_path} is not a GeoJSON FeatureCollection.")

    headers = _supabase_headers(secret)
    headers["Prefer"] = "resolution=merge-duplicates,return=minimal"
    row = {
        "id": MAP_DATA_ID,
        "geojson": geojson,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    status, detail, _ = _request(opener, "POST", f"{base}/rest/v1/map_data?on_conflict=id", headers, [row])
    if status not in (200, 201, 204):
        raise RuntimeError(
            f"Supabase did not accept the map data (HTTP {status}): {detail}. "
            f"Check that supabase/setup.sql has been run and the secret key is correct (see {SETUP_GUIDE})."
        )
    return len(geojson.get("features") or [])


def repository_accounts(environ, opener=urllib.request.urlopen):
    """List every GitHub account with access to the repository.

    This includes outside collaborators, organization members with access
    through a team or the organization's base permission, and organization
    owners.
    """
    token = _env(environ, "GITHUB_TOKEN")
    repository = _env(environ, "GITHUB_REPOSITORY")
    if not token or not repository:
        raise ConfigError("GITHUB_TOKEN and GITHUB_REPOSITORY must be set.")

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "operational-area-map-access-sync",
    }
    accounts = {}
    page = 1
    while True:
        url = f"{GITHUB_API}/repos/{repository}/collaborators?affiliation=all&per_page={PAGE_SIZE}&page={page}"
        status, payload, _ = _request(opener, "GET", url, headers)
        if status == 403 or status == 404:
            raise RuntimeError(
                f"GitHub refused to list the repository's collaborators (HTTP {status}): {payload}. "
                "If the workflow token cannot list them, add a fine-grained token with read access "
                f"to this repository's metadata as the MAP_ACCESS_GITHUB_TOKEN secret (see {SETUP_GUIDE})."
            )
        if status != 200 or not isinstance(payload, list):
            raise RuntimeError(f"Listing collaborators failed (HTTP {status}): {payload}")
        for account in payload:
            if isinstance(account, dict) and isinstance(account.get("id"), int) and account.get("login"):
                accounts[str(account["id"])] = account["login"]
        if len(payload) < PAGE_SIZE:
            break
        page += 1

    return [
        {"github_user_id": user_id, "github_login": login}
        for user_id, login in sorted(accounts.items(), key=lambda item: item[1].lower())
    ]


def sync_access(environ, opener=urllib.request.urlopen):
    """Replace the Supabase access list with the repository's current accounts."""
    base = supabase_base_url(_env(environ, "SUPABASE_URL"))
    secret = _env(environ, "SUPABASE_SECRET_KEY")
    if not secret:
        raise ConfigError(f"SUPABASE_SECRET_KEY is not set (see {SETUP_GUIDE}).")

    accounts = repository_accounts(environ, opener)
    if not accounts:
        # A repository always has at least an owner or admin, so an empty list
        # means GitHub's answer is wrong; clearing everyone's access would be worse.
        raise RuntimeError("GitHub returned no accounts with access; the access list was left unchanged.")

    status, current, _ = _request(
        opener, "GET", f"{base}/rest/v1/map_access?select=github_user_id,github_login", _supabase_headers(secret)
    )
    if status != 200 or not isinstance(current, list):
        raise RuntimeError(
            f"Reading the current access list failed (HTTP {status}): {current}. "
            f"Check that supabase/setup.sql has been run and the secret key is correct (see {SETUP_GUIDE})."
        )
    current_logins = {row.get("github_user_id"): row.get("github_login") for row in current if isinstance(row, dict)}
    new_logins = {account["github_user_id"]: account["github_login"] for account in accounts}
    removed = sorted((current_logins[i] for i in current_logins if i not in new_logins), key=str.lower)
    added = sorted((new_logins[i] for i in new_logins if i not in current_logins), key=str.lower)

    large = len(current_logins) > LARGE_REMOVAL_MINIMUM and len(removed) > len(current_logins) * LARGE_REMOVAL_SHARE
    if large and _env(environ, "MAP_ACCESS_ALLOW_LARGE_REMOVAL").lower() != "true":
        raise RuntimeError(
            f"This sync would remove {len(removed)} of the {len(current_logins)} accounts on the access list, "
            "so it was not applied in case GitHub's answer is incomplete. If the removals are intended, run "
            "Sync Map Access by hand with 'Allow removing more than half the list' ticked."
        )
    print(f"Adding {len(added)}: {', '.join(added) or 'none'}")
    print(f"Removing {len(removed)}: {', '.join(removed) or 'none'}")

    status, payload, _ = _request(
        opener, "POST", f"{base}/rest/v1/rpc/replace_map_access", _supabase_headers(secret), {"accounts": accounts}
    )
    if status != 200:
        raise RuntimeError(
            f"Supabase did not accept the access list (HTTP {status}): {payload}. "
            f"Check that supabase/setup.sql has been run and the secret key is correct (see {SETUP_GUIDE})."
        )
    return len(accounts), payload


def _write_output(environ, name, value):
    output = _env(environ, "GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(f"{name}={value}\n")


def main(argv, environ=os.environ):
    if len(argv) < 2:
        print(__doc__)
        return 2
    command = argv[1]
    try:
        if command == "check-mode":
            mode = deployment_mode(environ)
            _write_output(environ, "mode", mode)
            print(f"Map access mode: {mode}")
        elif command == "write-config" and len(argv) == 3:
            mode = _env(environ, "MAP_ACCESS_MODE") or deployment_mode(environ)
            with open(argv[2], "w", encoding="utf-8") as handle:
                handle.write(config_script(environ, mode))
            print(f"Wrote {argv[2]} for the {mode} map.")
        elif command == "publish" and len(argv) == 3:
            count = publish_map_data(environ, argv[2])
            print(f"Published {count} operational areas to Supabase.")
        elif command == "sync-access":
            count, stored = sync_access(environ)
            print(f"Synced {count} GitHub accounts with access to the repository (access list now holds {stored}).")
        else:
            print(__doc__)
            return 2
    except (ConfigError, RuntimeError, OSError, ValueError) as error:
        print(f"::error::{error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
