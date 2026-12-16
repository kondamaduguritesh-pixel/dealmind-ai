-- DealMind AI structured CRM records. Contextual Hindsight memories are not
-- stored in Supabase; conversations here are source CRM records and analyses.
create extension if not exists pgcrypto;

create table public.organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null check (length(trim(name)) > 0),
  created_at timestamptz not null default now()
);

create table public.organization_memberships (
  organization_id uuid not null references public.organizations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null default 'member' check (role in ('owner', 'admin', 'member')),
  created_at timestamptz not null default now(),
  primary key (organization_id, user_id)
);

create index organization_memberships_user_org_idx
  on public.organization_memberships (user_id, organization_id);

create table public.customers (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  name text not null check (length(trim(name)) > 0),
  company text,
  email text,
  website text,
  industry text,
  company_size text,
  lifecycle_stage text not null default 'prospect'
    check (lifecycle_stage in ('prospect', 'customer', 'former_customer', 'partner', 'other')),
  external_id text,
  notes text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, id),
  unique (organization_id, external_id)
);

create table public.deals (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  customer_id uuid not null,
  title text not null check (length(trim(title)) > 0),
  stage text not null default 'qualification'
    check (stage in ('qualification', 'discovery', 'proposal', 'negotiation', 'closed_won', 'closed_lost')),
  status text not null default 'open' check (status in ('open', 'won', 'lost', 'paused')),
  value numeric(18,2) check (value is null or value >= 0),
  currency_code text check (currency_code is null or currency_code ~ '^[A-Z]{3}$'),
  probability_percent numeric(5,2) check (probability_percent is null or probability_percent between 0 and 100),
  expected_close_date date,
  owner_id uuid,
  external_id text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  deleted_at timestamptz,
  unique (organization_id, id),
  unique (organization_id, customer_id, id),
  unique (organization_id, external_id),
  foreign key (organization_id, customer_id)
    references public.customers(organization_id, id) on delete cascade,
  foreign key (organization_id, owner_id)
    references public.organization_memberships(organization_id, user_id) on delete restrict,
  check ((value is null) = (currency_code is null))
);

create table public.conversations (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  customer_id uuid not null,
  deal_id uuid,
  subject text,
  channel text not null check (channel in ('email', 'phone', 'video', 'meeting', 'chat', 'other')),
  occurred_at timestamptz not null,
  participants jsonb not null default '[]'::jsonb check (jsonb_typeof(participants) = 'array'),
  transcript text,
  summary text,
  analysis jsonb not null default '{}'::jsonb check (jsonb_typeof(analysis) = 'object'),
  source_uri text,
  external_id text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, id),
  unique (organization_id, external_id),
  foreign key (organization_id, customer_id)
    references public.customers(organization_id, id) on delete cascade,
  foreign key (organization_id, customer_id, deal_id)
    references public.deals(organization_id, customer_id, id) on delete restrict
);

create index customers_org_name_idx on public.customers (organization_id, name);
create index deals_org_customer_stage_idx on public.deals (organization_id, customer_id, stage);
create index deals_org_close_date_idx on public.deals (organization_id, expected_close_date);
create index conversations_org_customer_time_idx on public.conversations (organization_id, customer_id, occurred_at desc);
create index conversations_org_deal_time_idx on public.conversations (organization_id, deal_id, occurred_at desc);

create function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

create trigger customers_set_updated_at before update on public.customers
  for each row execute function public.set_updated_at();
create trigger deals_set_updated_at before update on public.deals
  for each row execute function public.set_updated_at();
create trigger conversations_set_updated_at before update on public.conversations
  for each row execute function public.set_updated_at();

create function public.prevent_crm_organization_change()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if new.organization_id is distinct from old.organization_id then
    raise exception 'organization_id cannot be changed on CRM records';
  end if;
  return new;
end;
$$;

create trigger customers_keep_organization before update on public.customers
  for each row execute function public.prevent_crm_organization_change();
create trigger deals_keep_organization before update on public.deals
  for each row execute function public.prevent_crm_organization_change();
create trigger conversations_keep_organization before update on public.conversations
  for each row execute function public.prevent_crm_organization_change();

-- RLS is the tenant boundary; app queries should also filter by the selected
-- authorized organization. Membership/organization provisioning is trusted
-- server-side work and has no end-user write policy here. There are no DELETE
-- policies: authenticated members can read, insert, and update CRM records,
-- including soft-deleting a deal by setting deleted_at.
alter table public.organizations enable row level security;
alter table public.organization_memberships enable row level security;
alter table public.customers enable row level security;
alter table public.deals enable row level security;
alter table public.conversations enable row level security;

create policy organizations_member_read on public.organizations for select to authenticated
  using (exists (select 1 from public.organization_memberships m
    where m.organization_id = organizations.id and m.user_id = auth.uid()));
create policy memberships_self_read on public.organization_memberships for select to authenticated
  using (user_id = auth.uid());

create policy customers_member_read on public.customers for select to authenticated
  using (exists (select 1 from public.organization_memberships m
    where m.organization_id = customers.organization_id and m.user_id = auth.uid()));
create policy customers_member_create on public.customers for insert to authenticated
  with check (exists (select 1 from public.organization_memberships m
    where m.organization_id = customers.organization_id and m.user_id = auth.uid()));
create policy customers_member_update on public.customers for update to authenticated
  using (exists (select 1 from public.organization_memberships m
    where m.organization_id = customers.organization_id and m.user_id = auth.uid()))
  with check (exists (select 1 from public.organization_memberships m
    where m.organization_id = customers.organization_id and m.user_id = auth.uid()));

create policy deals_member_read on public.deals for select to authenticated
  using (exists (select 1 from public.organization_memberships m
    where m.organization_id = deals.organization_id and m.user_id = auth.uid()));
create policy deals_member_create on public.deals for insert to authenticated
  with check (exists (select 1 from public.organization_memberships m
    where m.organization_id = deals.organization_id and m.user_id = auth.uid()));
create policy deals_member_update on public.deals for update to authenticated
  using (exists (select 1 from public.organization_memberships m
    where m.organization_id = deals.organization_id and m.user_id = auth.uid()))
  with check (exists (select 1 from public.organization_memberships m
    where m.organization_id = deals.organization_id and m.user_id = auth.uid()));

create policy conversations_member_read on public.conversations for select to authenticated
  using (exists (select 1 from public.organization_memberships m
    where m.organization_id = conversations.organization_id and m.user_id = auth.uid()));
create policy conversations_member_create on public.conversations for insert to authenticated
  with check (exists (select 1 from public.organization_memberships m
    where m.organization_id = conversations.organization_id and m.user_id = auth.uid()));
create policy conversations_member_update on public.conversations for update to authenticated
  using (exists (select 1 from public.organization_memberships m
    where m.organization_id = conversations.organization_id and m.user_id = auth.uid()))
  with check (exists (select 1 from public.organization_memberships m
    where m.organization_id = conversations.organization_id and m.user_id = auth.uid()));

-- Remove any inherited/default table access first. anon gets no CRM or tenant
-- metadata access. Authenticated users can read tenant metadata and read,
-- insert, and update CRM records; absence of CRM DELETE grants is intentional.
revoke all on table public.organizations, public.organization_memberships,
  public.customers, public.deals, public.conversations
  from public, anon, authenticated, service_role;

grant usage on schema public to authenticated, service_role;
grant select on table public.organizations, public.organization_memberships
  to authenticated;
grant select, insert, update on table public.customers, public.deals, public.conversations
  to authenticated;

-- Trusted backend provisioning: organization creation and membership lifecycle.
grant select, insert, update on table public.organizations to service_role;
grant select, insert, update, delete on table public.organization_memberships to service_role;
-- Trusted backend CRM operations remain read/create/update; hard deletion is
-- reserved for database-owner maintenance and is not granted to service_role.
grant select, insert, update on table public.customers, public.deals, public.conversations
  to service_role;
