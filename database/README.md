# Database

DealMind uses Supabase for structured CRM source records and Hindsight Cloud
for contextual memory. Do not store Hindsight memories in these tables.

## CRM foundation

`migrations/202612160001_crm_foundation.sql` defines `organizations`,
`organization_memberships`, `customers`, `deals`, and `conversations`.

## Migration status and application

The project owner confirmed this bootstrap migration has been applied to the
team Supabase project. **Do not rerun it there or modify it after application.**
For a separate new Supabase project, apply it once through the approved
migration workflow, then verify all five tables, their RLS policies, and grants.
Provision organizations and memberships through trusted backend operations;
authenticated users have no organization or membership write grants. Verify
tenant isolation using synthetic authenticated users in separate organizations,
not a service-role client.

The migration is a one-time bootstrap and is not idempotent for the CRM tables
and policies. Never run it a second time on a database where it succeeded.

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
  `deals.expected_close_date` is a calendar `date`, matching the API contract's
  close-date semantics; its index is organization-scoped.
- Explicit table grants reinforce RLS: `anon` receives no access;
  `authenticated` receives `SELECT`, `INSERT`, and `UPDATE` on CRM tables and
  no `DELETE`; `service_role` receives only organization provisioning and CRM
  read/create/update grants. It can delete membership rows for controlled
  offboarding, subject to deal-owner foreign keys.
- `conversations.transcript`, `summary`, and structured `analysis` are CRM
  source/analysis fields. Contextual Hindsight memories remain in Hindsight.

No Supabase project or credentials are configured by this schema migration.
`service_role` bypasses RLS, so keep its key server-side and use it only for
trusted backend provisioning and maintenance. Its table grants still limit
operations; it has no CRM `DELETE` grant. Database-owner access can bypass
those grants and must be reserved for controlled maintenance.

## Assumptions for review

- Membership grants the same read/create/update permissions to every member;
  the `role` column does not currently change CRM permissions.
- The SQL column `deals.owner_id` maps to the API contract's
  `owner_user_id`; the backend maps between these names in CRM requests and
  responses.
- A deal cannot be hard-deleted while any conversation references it. Member
  clients and `service_role` have no CRM `DELETE` grant; hard deletion requires
  controlled database-owner maintenance after preserving related evidence.
- If this bootstrap migration has already been applied to a shared database,
  ship these changes as a new forward migration instead of rerunning this file.

## Supabase Auth registration

`migrations/202612160002_auth_registration_profiles.sql` adds the registration
profile, database-enforced unique username/email/mobile indexes, and the
`ensure_personal_workspace()` function. Apply it once, after the CRM foundation
migration. It is a forward migration; do not edit or rerun the applied CRM
bootstrap. New registrations must supply a lowercase-compatible username,
email, and E.164 mobile number (for example `+14155552671`). Email and mobile
uniqueness are enforced in the database, including when the user chooses the
other channel for OTP verification.

In Supabase Dashboard → Authentication → Providers, enable Email signups and
email confirmations. The default Supabase confirmation email sends a link; the
app also accepts an OTP if the project uses an OTP email template. Customizing
email templates may require configuring SMTP, depending on the Supabase plan.
Add the frontend origin to Supabase Auth's allowed redirect URLs so confirmation
links return to the app. To offer SMS verification, enable Phone signups and
configure an SMS provider first; SMS delivery is not available until that
provider is set up. Keep its credentials in Supabase's provider settings, never
in the frontend. Registration verifies either email or mobile, then signs in
with that verified contact and password.
After verification, the database RPC creates a personal workspace for a user
who has no existing membership; it never grants membership in another user's
organization. Existing invited users retain their current memberships.

