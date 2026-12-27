-- Operational Area Map: private deployment setup for Supabase.
--
-- Run this once in the Supabase SQL editor (it is safe to run again). It
-- creates:
--   map_data    the published map, written by the "Build and Publish
--               Operational Area Map" workflow;
--   map_access  the GitHub accounts allowed to see it, written by the
--               "Sync Map Access" workflow from the repository's
--               collaborators.
-- Signed-in users can read the map only when their GitHub account is on the
-- access list. Nobody but the workflows (which use the secret key) can change
-- either table.

create table if not exists public.map_data (
  id text primary key,
  geojson jsonb not null,
  updated_at timestamptz not null default now()
);

create table if not exists public.map_access (
  github_user_id text primary key,
  github_login text not null,
  synced_at timestamptz not null default now()
);

alter table public.map_data enable row level security;
alter table public.map_access enable row level security;

-- Only signed-in users can query the map, and only through the policy below.
-- The access list is never readable from the browser.
revoke all on table public.map_data from anon, authenticated;
revoke all on table public.map_access from anon, authenticated;
grant select on table public.map_data to authenticated;

-- The workflows use the secret key (service_role). Grant what they need
-- explicitly rather than rely on the project's default privileges.
grant usage on schema public to service_role;
grant select, insert, update on table public.map_data to service_role;
grant select, insert, update, delete on table public.map_access to service_role;

-- True when the signed-in user's GitHub account is on the access list.
--
-- It matches the GitHub account ID that Supabase records in auth.identities
-- when the user signs in. That record is written by Supabase, not by the user;
-- user metadata, which users can edit themselves, is deliberately not used.
create or replace function public.has_map_access()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from auth.identities as identity
    join public.map_access as access
      on access.github_user_id = identity.provider_id
    where identity.user_id = auth.uid()
      and identity.provider = 'github'
  );
$$;

revoke all on function public.has_map_access() from public, anon;
grant execute on function public.has_map_access() to authenticated;

drop policy if exists "GitHub accounts with access can read the map" on public.map_data;
create policy "GitHub accounts with access can read the map"
  on public.map_data
  for select
  to authenticated
  using ((select public.has_map_access()));

-- Replaces the access list with the given accounts in one transaction:
-- accounts no longer listed lose access, new ones gain it. Each element is
-- {"github_user_id": "123", "github_login": "octocat"}. Returns the new size
-- of the list. Only the secret key (service_role) may call it.
create or replace function public.replace_map_access(accounts jsonb)
returns integer
language plpgsql
security definer
set search_path = ''
as $$
begin
  if jsonb_typeof(accounts) is distinct from 'array' then
    raise exception 'accounts must be a JSON array';
  end if;
  if exists (
    select 1
    from jsonb_array_elements(accounts) as account
    where coalesce(account->>'github_user_id', '') !~ '^[0-9]+$'
       or coalesce(account->>'github_login', '') = ''
  ) then
    raise exception 'every account needs a numeric github_user_id and a github_login';
  end if;

  delete from public.map_access as access
  where not exists (
    select 1
    from jsonb_array_elements(accounts) as account
    where account->>'github_user_id' = access.github_user_id
  );

  insert into public.map_access (github_user_id, github_login, synced_at)
  select distinct on (account->>'github_user_id')
         account->>'github_user_id', account->>'github_login', now()
  from jsonb_array_elements(accounts) as account
  on conflict (github_user_id) do update
    set github_login = excluded.github_login,
        synced_at = excluded.synced_at;

  return (select count(*)::integer from public.map_access);
end;
$$;

revoke all on function public.replace_map_access(jsonb) from public, anon, authenticated;
grant execute on function public.replace_map_access(jsonb) to service_role;
