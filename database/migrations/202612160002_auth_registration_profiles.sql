-- Registration identity fields and one-time personal workspace provisioning.
-- Apply once after 202612160001_crm_foundation.sql.

create table public.user_profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  first_name text not null check (length(trim(first_name)) between 1 and 80),
  last_name text not null check (length(trim(last_name)) between 1 and 80),
  username text not null check (username ~ '^[a-z0-9._-]{3,30}$'),
  email text not null check (email = lower(email) and email ~ '^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$'),
  phone text not null check (phone ~ '^\+[1-9][0-9]{7,14}$'),
  created_at timestamptz not null default now()
);

create unique index user_profiles_username_unique_idx
  on public.user_profiles (lower(username));
create unique index user_profiles_email_unique_idx
  on public.user_profiles (lower(email));
create unique index user_profiles_phone_unique_idx
  on public.user_profiles (phone);

alter table public.user_profiles enable row level security;
revoke all on table public.user_profiles from public, anon, authenticated;
grant select on table public.user_profiles to authenticated;

create policy user_profiles_self_read on public.user_profiles for select to authenticated
  using (user_id = auth.uid());

create function public.create_dealmind_profile_for_auth_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  signup_data jsonb := coalesce(new.raw_user_meta_data, '{}'::jsonb);
  profile_email text;
  profile_phone text;
begin
  if signup_data ->> 'dealmind_registration' is distinct from 'true' then
    return new;
  end if;

  -- Do not reserve usernames/contact details for abandoned, unverified signups.
  if (signup_data ->> 'verification_channel' = 'email' and new.email_confirmed_at is null)
     or (signup_data ->> 'verification_channel' = 'sms' and new.phone_confirmed_at is null) then
    return new;
  end if;

  profile_email := lower(trim(coalesce(new.email, signup_data ->> 'email', '')));
  profile_phone := trim(coalesce(nullif(new.phone, ''), signup_data ->> 'phone', ''));

  if profile_email = '' or profile_phone = '' then
    raise exception 'Registration requires both email and phone';
  end if;

  -- A phone-based signup stores the email in metadata until email is verified,
  -- so also reserve it against existing Supabase Auth email accounts.
  if exists (
    select 1 from auth.users as existing_user
    where existing_user.id <> new.id
      and lower(coalesce(existing_user.email, '')) = profile_email
  ) then
    raise exception 'Registration email is already in use';
  end if;
  if exists (
    select 1 from auth.users as existing_user
    where existing_user.id <> new.id
      and coalesce(nullif(existing_user.phone, ''), '') = profile_phone
  ) then
    raise exception 'Registration mobile number is already in use';
  end if;

  insert into public.user_profiles (user_id, first_name, last_name, username, email, phone)
  values (
    new.id,
    trim(coalesce(signup_data ->> 'first_name', '')),
    trim(coalesce(signup_data ->> 'last_name', '')),
    lower(trim(coalesce(signup_data ->> 'username', ''))),
    profile_email,
    profile_phone
  ) on conflict (user_id) do nothing;

  return new;
end;
$$;

revoke all on function public.create_dealmind_profile_for_auth_user() from public, anon, authenticated;

create trigger auth_user_create_dealmind_profile
  after insert or update on auth.users
  for each row execute function public.create_dealmind_profile_for_auth_user();

create function public.ensure_personal_workspace()
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  caller_id uuid := auth.uid();
  existing_organization_id uuid;
  profile_first_name text;
  profile_last_name text;
  new_organization_id uuid;
begin
  if caller_id is null then
    raise exception 'Authentication is required';
  end if;

  select membership.organization_id into existing_organization_id
  from public.organization_memberships as membership
  where membership.user_id = caller_id
  order by membership.created_at, membership.organization_id
  limit 1;

  if existing_organization_id is not null then
    return existing_organization_id;
  end if;

  select profile.first_name, profile.last_name
    into profile_first_name, profile_last_name
  from public.user_profiles as profile
  where profile.user_id = caller_id;

  if profile_first_name is null or profile_last_name is null then
    raise exception 'A DealMind registration profile is required to create a workspace';
  end if;

  insert into public.organizations (name)
  values (profile_first_name || ' ' || profile_last_name || '''s Workspace')
  returning id into new_organization_id;

  insert into public.organization_memberships (organization_id, user_id, role)
  values (new_organization_id, caller_id, 'owner');

  return new_organization_id;
end;
$$;

revoke all on function public.ensure_personal_workspace() from public, anon;
grant execute on function public.ensure_personal_workspace() to authenticated;
