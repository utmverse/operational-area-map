# Private deployment: GitHub sign-in with Supabase

This guide is for maintainers setting up the map in a **private repository**. GitHub Pages sites are public even when the repository is private (unless you use GitHub Enterprise Cloud), so a private deployment keeps the map data off Pages entirely:

- The map and the submission tool open with a **Sign in with GitHub** screen.
- The map data (areas and coordination contacts) is stored in **Supabase**, not on Pages. Supabase only returns it to signed-in GitHub accounts that have **access to the repository**.
- Repository access is the single source of truth. Maintainers give or remove access on GitHub as usual; the **Sync Map Access** workflow copies the list to Supabase every hour, or straight away when you run it.
- The build refuses to publish a private repository's map on Pages until Supabase is set up, so data is never exposed by mistake.

Without these settings (as in the public repository), the map works exactly as before, with no sign-in.

## What you need

- The private repository in your GitHub organization, with GitHub Pages enabled (**Settings → Pages → Source: GitHub Actions**). Pages for private repositories needs the Team plan or above.
- A [Supabase](https://supabase.com) account. The free plan works for testing; free projects pause after a period of inactivity, so use a paid plan for production.
- Owner access to the GitHub organization, to create an OAuth app.
- A domain or subdomain you control for the map, such as `map.example.org` (strongly recommended; see the next section).

Below, `https://MAP-ADDRESS/` means the map's address: your own domain, such as `https://map.example.org/`, or else `https://ORG.github.io/REPO/`.

## Before you start: give the map its own web address

Every GitHub Pages site in an organization is served from the same address, `ORG.github.io`, and browsers let pages from the same address read each other's stored data. The map keeps each user's sign-in in the browser, so **anyone who can publish another Pages site in the organization**, including from a public repository, could read map users' sign-ins and use them to load the private map. A domain of its own gives the map its own browser storage and closes that gap.

1. Choose a subdomain you control, such as `map.example.org`.
2. At your DNS provider, add a **CNAME** record for that subdomain pointing to `ORG.github.io`.
3. In the repository, open **Settings → Pages**, enter the subdomain under **Custom domain** and save. Once GitHub's DNS check passes, tick **Enforce HTTPS**.
4. Use `https://map.example.org/` as `https://MAP-ADDRESS/` in the steps below.

The submission tool keeps working on its own domain: the build tells it which repository to open Issues in.

The build enforces this: it will not publish a private map on a `github.io` address. Staying on `ORG.github.io/REPO/` is only safe if nobody outside the map's maintainers can publish Pages sites in the organization. Organization owners can limit this under **Settings → Member privileges → Pages creation**, and should also control who can push to any repository that already publishes a site. If that is the case, you can accept the shared address by setting the `MAP_ALLOW_SHARED_ORIGIN` variable to `true` in step 5.

## Step 1: Create the Supabase project

1. In Supabase, click **New project**. Pick a region close to your operators and save the database password somewhere safe.
2. Once it is ready, note the **Project URL** (it looks like `https://abcdefgh.supabase.co`), shown under **Project Settings → Data API**.
3. Under **Project Settings → API Keys**, note the **publishable key** (`sb_publishable_…`) and the **secret key** (`sb_secret_…`). Older projects show these as the `anon` and `service_role` keys, which also work.

The publishable key and the URL are designed to be public. **The secret key must stay secret**: it can read and change everything.

## Step 2: Create the tables and access rules

1. In Supabase, open **SQL Editor** and start a new query.
2. Paste the whole of [`supabase/setup.sql`](../supabase/setup.sql) and click **Run**.

This creates the `map_data` and `map_access` tables and the rules that decide who can read the map. It is safe to run again, for example after an update to the file.

## Step 3: Create a GitHub OAuth app

1. In GitHub, open your organization's **Settings → Developer settings → OAuth Apps** and click **New OAuth App**.
2. Fill in:
   - **Application name:** `Operational Area Map`
   - **Homepage URL:** `https://MAP-ADDRESS/`
   - **Authorization callback URL:** `https://abcdefgh.supabase.co/auth/v1/callback` (your Project URL followed by `/auth/v1/callback`)
3. Click **Register application**. Copy the **Client ID**, then click **Generate a new client secret** and copy the secret.

## Step 4: Turn on GitHub sign-in in Supabase

1. In Supabase, open **Authentication → Sign In / Providers → GitHub**, turn it on, paste the Client ID and client secret, and save.
2. Open **Authentication → URL Configuration**:
   - **Site URL:** `https://MAP-ADDRESS/`
   - **Redirect URLs:** add `https://MAP-ADDRESS/**`
3. Recommended: turn off the **Email** provider under **Sign In / Providers**. It is not needed, and accounts without a GitHub identity can never see the map anyway.

## Step 5: Add the settings to the GitHub repository

In the repository, open **Settings → Secrets and variables → Actions**:

| Where | Name | Value |
|---|---|---|
| **Variables** tab | `SUPABASE_URL` | the Project URL |
| **Variables** tab | `SUPABASE_PUBLISHABLE_KEY` | the publishable key |
| **Secrets** tab | `SUPABASE_SECRET_KEY` | the secret key |

Put the secret key only in the **Secrets** tab, never in a variable, file or message.

Only if you need them:

| Where | Name | When |
|---|---|---|
| **Variables** tab | `MAP_ALLOW_SHARED_ORIGIN` | `true` to accept the shared `ORG.github.io` address (see *Before you start*). |
| **Secrets** tab | `MAP_ACCESS_GITHUB_TOKEN` | A fine-grained token for the access sync, if step 6 asks for one. |

## Step 6: Load the access list and publish the map

1. Open **Actions → Sync Map Access → Run workflow**. When it finishes, its log lists the accounts it added and says how many it synced.
   - If it fails with *GitHub refused to list the repository's collaborators*, the workflow's own token is not allowed to read the list. Create a fine-grained personal access token with the organization as its **Resource owner**, access to **only this repository**, and **Metadata: read-only** permission (organization owners may need to approve it). Add it as the `MAP_ACCESS_GITHUB_TOKEN` secret, then run the sync again.
2. Open **Actions → Build and Publish Operational Area Map → Run workflow**. Its log should include `Private map: no map data on Pages` and `Published … operational areas to Supabase`.

## Step 7: Check it works

1. Open `https://MAP-ADDRESS/` in a private browser window. You should see the sign-in screen.
2. Sign in with a GitHub account that has access to the repository. The map loads, and the panel shows **Signed in as @your-login**.
3. Sign in with an account that has no access. You should see **this GitHub account doesn't have access yet**.
4. Open `https://MAP-ADDRESS/operational-areas.geojson`. It should return **404**: the data is not on Pages.
5. Optional: in the Supabase SQL editor, run
   ```sql
   select provider_id, identity_data->>'user_name' as login from auth.identities where provider = 'github';
   ```
   Each `provider_id` should be that person's numeric GitHub ID (shown as `"id"` at `https://api.github.com/users/LOGIN`). Access is matched on this ID.

## Giving and removing access

- **Give access:** add the person to the repository, or to a team that has access. Read access is enough to see the map and to submit areas. Then run **Sync Map Access**, or wait up to an hour.
- **Remove access:** remove them from the repository, then run **Sync Map Access**. They can no longer load the map. A page they already have open keeps what it loaded until it is reloaded.
- **Removing many people at once:** a sync that would remove more than half the list stops without changing anything, in case GitHub's answer was incomplete. If the removals are intended, run **Sync Map Access** by hand and tick **Allow removing more than half the list**.
- **If the sync keeps failing:** the access list stays as it was, so people removed from the repository keep their map access until a sync succeeds. GitHub emails a failed scheduled run to the person who last changed the workflow; check the **Actions** tab if those emails arrive.
- **Email address:** signing in needs a GitHub account with a verified email address (it can be kept private on GitHub).

### Actions minutes

In a private repository every workflow run uses GitHub Actions minutes, rounded up to a whole minute per job. The hourly sync uses about **720 of the Team plan's 3,000 monthly minutes**. GitHub's default spending limit is $0, so if the month's minutes run out, *all* workflows stop, including submission processing and map publishing. To use fewer minutes, change the schedule in `.github/workflows/sync-map-access.yml`: `17 */3 * * *` runs every three hours (about 240 minutes a month); run the sync by hand after access changes.

## If something goes wrong

| Symptom | What to check |
|---|---|
| Build fails: *this repository is private, but Supabase is not set up* | Step 5: all three settings, with the exact names. |
| Build fails: *Supabase did not accept the map data* | Step 2 was run, and `SUPABASE_SECRET_KEY` is the secret key, not the publishable one. |
| Build fails: *the private map would be served from ….github.io* | *Before you start*: give the map its own domain, or set `MAP_ALLOW_SHARED_ORIGIN`. |
| Sync fails: *GitHub refused to list the repository's collaborators* | Step 6: add the `MAP_ACCESS_GITHUB_TOKEN` secret. |
| Sync stops: *this sync would remove … accounts* | If those people really lost access, run the sync by hand with **Allow removing more than half the list** ticked. Otherwise check the token's access. |
| Sign-in ends on an error page or the wrong address | Step 3 callback URL, and step 4 Site URL and Redirect URLs. |
| Sign-in fails with *Error getting user email from external provider* | The GitHub account has no usable email. Add and verify one in GitHub's email settings, then sign in again. |
| *Your access could not be checked* | Step 2 was run in the right project. |
| Someone with access sees *doesn't have access yet* | Run **Sync Map Access**, then click **Check again**. |

## What is and isn't protected

- **Protected:** the map data (areas and coordination contacts), which Supabase serves only to accounts on the access list, and the repository itself, which is private. Supabase checks access on every request, so the sign-in screen is not the only protection.
- **Public by design:** the pages' HTML and JavaScript, the Supabase Project URL and the publishable key. None of them grant access to the data.
- **Signed-in browsers:** each user's sign-in is kept in their browser, under the map's web address. Give the map its own domain (see *Before you start*) so other sites cannot read it. Every third-party script and stylesheet the pages reference, including the sign-in library, is pinned by a hash that the browser checks, and the build fails if one is not.
- **Submissions:** the submission tool is behind the same sign-in, and submitting opens an Issue in the private repository, which only people with access can do.
- **Third-party services:** map tiles and approximate addresses come from OpenStreetMap services in the visitor's browser. Viewing the map therefore tells them which region is shown, and opening an area's details sends its center point to the address lookup. If that is not acceptable, the address lookup can be removed or replaced with a self-hosted service.
