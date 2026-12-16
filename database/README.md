# Database

DealMind uses Supabase for structured CRM source records and Hindsight Cloud
for contextual memory. Do not store Hindsight memories in these tables.

## CRM foundation

`migrations/202612160001_crm_foundation.sql` defines `organizations`,
`organization_memberships`, `customers`, `deals`, and `conversations`.

## Applying the migration

1. Create or select the team's Supabase project. This repository does not yet
   contain Supabase CLI configuration, so the SQL Editor is the setup path
   until the team adopts CLI migrations.
2. Open **SQL Editor** in the Supabase Dashboard and create a new query.
3. Paste the complete contents of
   `database/migrations/202612160001_crm_foundation.sql` and run it once.
4. In **Table Editor**, confirm all five tables exist. In the database policy
   view, confirm RLS is enabled and that CRM tables have member `SELECT`,
   `INSERT`, and `UPDATE` policies, with no member `DELETE` policies.
5. Provision organizations and memberships through a trusted admin/server
   workflow. The migration intentionally has no end-user policy for creating
   organizations or granting membership.
6. Before using CRM data, verify with synthetic users in separate
   organizations that each can only read and mutate its own records. Use
   authenticated sessions for this check; a service-role key bypasses RLS.

The migration is a one-time bootstrap and is not idempotent for the CRM tables
and policies. Do not run it a second time on a database where it succeeded.

## Schema behavior

- Each organization-owned CRM row has a required `organization_id`.
- Deals reference a customer in the same organization. Conversations reference
  a customer and optionally a deal for that same customer and organization.
- Row Level Security lets organization members read the organization and
  their own membership row, and read, create, and update CRM rows in that
  organization. CRM `organization_id` values are immutable after insert.
  Queries should also filter by the server-authorized organization; never
  trust a client-supplied organization ID as authorization.
- A deal's nullable `owner_id` references `(organization_id, user_id)` in
  `organization_memberships`. Removing a membership requires clearing any
  deal ownerships first.
- Deals are soft-deleted by setting `deleted_at`; normal CRM views should
  exclude rows where it is set. There is no member hard-delete policy, and a
  conversation's `deal_id` foreign key uses `ON DELETE RESTRICT`. A trusted
  service-role key bypasses RLS, so it must remain server-side and be used only
  for controlled maintenance.
- Provision organizations and memberships through trusted server-side
  operations. The migration does not give end users permission to create
  organizations or grant memberships.
- Amounts require an explicit three-letter uppercase currency code. Times use
  PostgreSQL `timestamptz` and API responses should serialize them in UTC.
- `conversations.transcript`, `summary`, and structured `analysis` are CRM
  source/analysis fields. Contextual Hindsight memories remain in Hindsight.

No Supabase project or credentials are configured by this schema migration.
Keep the service-role key server-side and out of source control.

## Assumptions for review

- Membership grants the same read/create/update permissions to every member;
  the `role` column does not currently change CRM permissions.
- The SQL column `deals.owner_id` maps to the API contract's
  `owner_user_id`; the backend should map the names or the API contract should
  be updated by its owner.
- A deal cannot be hard-deleted while any conversation references it. Even
  after conversations are reassigned or removed, member clients still cannot
  hard-delete deals; trusted service-role maintenance can bypass RLS.
- If this bootstrap migration has already been applied to a shared database,
  ship these changes as a new forward migration instead of rerunning this file.

