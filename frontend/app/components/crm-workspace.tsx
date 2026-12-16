"use client";

import { createClient, type SupabaseClient, type User } from "@supabase/supabase-js";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { MemoryDemo } from "./memory-demo";

type Organization = { id: string; name: string };
type Customer = {
  id: string; organization_id: string; name: string; company: string | null;
  email: string | null; industry: string | null; lifecycle_stage: string;
  created_at: string; notes: string | null;
};
type Deal = {
  id: string; customer_id: string; title: string; value: number | null;
  currency_code: string | null; stage: string; status: string;
  expected_close_date: string | null; probability_percent: number | null;
};
type Conversation = {
  id: string; subject: string | null; channel: string; occurred_at: string;
  summary: string | null; transcript: string | null;
};
type CustomerDetail = { customer: Customer; deals: Deal[]; conversations: Conversation[] };
type Brief = { brief: string; recalled_memories: { type: string; text: string }[] };
type Section = "overview" | "customers" | "deals" | "intelligence";

const apiBase = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL || "";
const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "";
const supabase: SupabaseClient | null = supabaseUrl && supabaseAnonKey
  ? createClient(supabaseUrl, supabaseAnonKey)
  : null;

async function api<T>(path: string, token: string, organizationId: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      "X-Organization-ID": organizationId,
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...init.headers,
    },
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof payload.detail === "string" ? payload.detail : `Request failed (${response.status}).`;
    throw new Error(detail);
  }
  return payload as T;
}

function displayDate(value: string | null | undefined) {
  if (!value) return "No close date";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" }).format(new Date(value));
}

function money(value: number | null, currency: string | null) {
  if (value === null || !currency) return "Unpriced";
  try { return new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 0 }).format(value); }
  catch { return `${currency} ${value.toLocaleString()}`; }
}

export function CrmWorkspace() {
  const [sessionUser, setSessionUser] = useState<User | null>(null);
  const [accessToken, setAccessToken] = useState("");
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [organizationId, setOrganizationId] = useState("");
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [deals, setDeals] = useState<Deal[]>([]);
  const [detail, setDetail] = useState<CustomerDetail | null>(null);
  const [brief, setBrief] = useState<Brief | null>(null);
  const [section, setSection] = useState<Section>("overview");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showCustomerForm, setShowCustomerForm] = useState(false);
  const [showDealForm, setShowDealForm] = useState(false);
  const [showConversationForm, setShowConversationForm] = useState(false);

  const loadOrganizations = useCallback(async (user: User) => {
    if (!supabase) return;
    const memberships = await supabase.from("organization_memberships").select("organization_id").eq("user_id", user.id);
    if (memberships.error) throw new Error(`Could not load organization access: ${memberships.error.message}`);
    const ids = (memberships.data || []).map((row) => row.organization_id as string);
    if (!ids.length) throw new Error("This account has no DealMind organization membership yet.");
    const rows = await supabase.from("organizations").select("id,name").in("id", ids).order("name");
    if (rows.error) throw new Error(`Could not load organization names: ${rows.error.message}`);
    const orgs = (rows.data || []) as Organization[];
    setOrganizations(orgs);
    setOrganizationId((current) => orgs.some((org) => org.id === current) ? current : orgs[0]?.id || "");
  }, []);

  useEffect(() => {
    if (!supabase) return;
    let mounted = true;
    supabase.auth.getSession().then(async ({ data, error: sessionError }) => {
      if (!mounted) return;
      if (sessionError) { setError(sessionError.message); return; }
      const session = data.session;
      if (!session) return;
      setSessionUser(session.user);
      setAccessToken(session.access_token);
      try { await loadOrganizations(session.user); }
      catch (cause) { setError(cause instanceof Error ? cause.message : "Could not load organizations."); }
    });
    const { data: listener } = supabase.auth.onAuthStateChange((_event, session) => {
      if (!mounted) return;
      setSessionUser(session?.user || null);
      setAccessToken(session?.access_token || "");
      if (!session) { setOrganizations([]); setOrganizationId(""); setCustomers([]); setDeals([]); setDetail(null); }
    });
    return () => { mounted = false; listener.subscription.unsubscribe(); };
  }, [loadOrganizations]);

  const loadWorkspace = useCallback(async () => {
    if (!accessToken || !organizationId) return;
    setBusy(true);
    setError("");
    try {
      const [customerPage, dealPage] = await Promise.all([
        api<{ items: Customer[] }>("/api/v1/customers?limit=100", accessToken, organizationId),
        api<{ items: Deal[] }>("/api/v1/deals?limit=100", accessToken, organizationId),
      ]);
      setCustomers(customerPage.items);
      setDeals(dealPage.items);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load CRM records.");
    } finally { setBusy(false); }
  }, [accessToken, organizationId]);

  useEffect(() => { void loadWorkspace(); }, [loadWorkspace]);

  const customerNames = useMemo(() => new Map(customers.map((customer) => [customer.id, customer.name])), [customers]);
  const pipelineTotal = deals.filter((deal) => deal.status === "open").reduce((sum, deal) => sum + (deal.value || 0), 0);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!supabase) return;
    setBusy(true); setError("");
    const { data, error: signInError } = await supabase.auth.signInWithPassword({ email, password });
    setPassword("");
    if (signInError) { setError(signInError.message); setBusy(false); return; }
    setSessionUser(data.user);
    setAccessToken(data.session.access_token);
    try { await loadOrganizations(data.user); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Could not load organizations."); }
    setBusy(false);
  }

  async function signOut() {
    if (supabase) await supabase.auth.signOut();
    setSessionUser(null); setAccessToken(""); setOrganizations([]); setOrganizationId("");
    setCustomers([]); setDeals([]); setDetail(null); setBrief(null);
  }

  async function openCustomer(customerId: string) {
    setBusy(true); setError(""); setBrief(null);
    try {
      const result = await api<CustomerDetail>(`/api/v1/customers/${customerId}`, accessToken, organizationId);
      setDetail(result); setSection("customers");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not load customer."); }
    finally { setBusy(false); }
  }

  async function prepareBrief() {
    if (!detail) return;
    setBusy(true); setError("");
    try {
      const result = await api<Brief>(`/api/v1/customers/${detail.customer.id}/brief`, accessToken, organizationId, {
        method: "POST", body: JSON.stringify({ question: "Prepare me for my next meeting. What should I know and discuss?" }),
      });
      setBrief(result);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not prepare the brief."); }
    finally { setBusy(false); }
  }

  async function createCustomer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    setBusy(true); setError(""); setNotice("");
    try {
      const created = await api<Customer>("/api/v1/customers", accessToken, organizationId, { method: "POST", body: JSON.stringify({
        name: form.get("name"), company: form.get("company") || null, email: form.get("email") || null,
        industry: form.get("industry") || null, lifecycle_stage: form.get("lifecycle_stage"),
      }) });
      setCustomers((items) => [...items, created].sort((a, b) => a.name.localeCompare(b.name)));
      setShowCustomerForm(false); setNotice(`${created.name} added.`);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not create customer."); }
    finally { setBusy(false); }
  }

  async function createDeal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    const amount = String(form.get("value") || "").trim();
    setBusy(true); setError(""); setNotice("");
    try {
      const created = await api<Deal>("/api/v1/deals", accessToken, organizationId, { method: "POST", body: JSON.stringify({
        customer_id: form.get("customer_id"), title: form.get("title"), stage: form.get("stage"), status: "open",
        value: amount ? Number(amount) : null, currency_code: amount ? form.get("currency_code") : null,
        expected_close_date: form.get("expected_close_date") || null,
      }) });
      setDeals((items) => [created, ...items]); setShowDealForm(false); setNotice("Deal created.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not create deal."); }
    finally { setBusy(false); }
  }

  async function createConversation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!detail) return;
    const form = new FormData(event.currentTarget);
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await api<{ conversation: Conversation }>(`/api/v1/customers/${detail.customer.id}/conversations`, accessToken, organizationId, {
        method: "POST", body: JSON.stringify({
          subject: form.get("subject") || null, channel: form.get("channel"),
          occurred_at: new Date(String(form.get("occurred_at"))).toISOString(),
          deal_id: form.get("deal_id") || null, transcript: form.get("transcript"),
        }),
      });
      setDetail((current) => current ? { ...current, conversations: [result.conversation, ...current.conversations] } : current);
      setShowConversationForm(false); setNotice("Conversation saved and sent to Hindsight memory.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not save the conversation."); }
    finally { setBusy(false); }
  }

  async function softDeleteDeal(dealId: string) {
    if (!window.confirm("Move this deal out of the active pipeline? Its conversation history will be kept.")) return;
    setBusy(true); setError("");
    try {
      await api<Deal>(`/api/v1/deals/${dealId}`, accessToken, organizationId, { method: "DELETE" });
      setDeals((items) => items.filter((deal) => deal.id !== dealId));
      setDetail((current) => current ? { ...current, deals: current.deals.filter((deal) => deal.id !== dealId) } : current);
      setNotice("Deal archived. Its conversation history remains available.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not archive deal."); }
    finally { setBusy(false); }
  }

  if (!supabase) return <main className="setup-screen"><section className="auth-card"><span className="brand-mark">D</span><p className="eyebrow">FRONTEND SETUP</p><h1>Connect DealMind to Supabase</h1><p>Set <code>NEXT_PUBLIC_SUPABASE_URL</code> and <code>NEXT_PUBLIC_SUPABASE_ANON_KEY</code> in <code>frontend/.env.local</code>, then restart Next.js.</p><p>The publishable anon key is intended for browser use; keep service-role keys server-side.</p></section></main>;

  if (!sessionUser) return (
    <main className="setup-screen"><section className="auth-card">
      <a className="brand auth-brand" href="#home"><span className="brand-mark">D</span><span>dealmind<span className="brand-ai">.ai</span></span></a>
      <p className="eyebrow">REVENUE INTELLIGENCE</p><h1>Sign in to your workspace</h1>
      <p>Use your DealMind Supabase account. CRM access is checked by the backend against your organization membership.</p>
      <form className="crm-form" onSubmit={signIn}>
        <label>Email<input type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
        <label>Password<input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required /></label>
        <button className="primary-button" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
      {error && <p className="feedback error" role="alert">{error}</p>}
    </section></main>
  );

  return (
    <main className="shell">
      <aside className="sidebar">
        <a className="brand" href="#home"><span className="brand-mark">D</span><span>dealmind<span className="brand-ai">.ai</span></span></a>
        <p className="nav-label">WORKSPACE</p>
        <nav aria-label="Main navigation">
          <button className={`nav-item ${section === "overview" ? "active" : ""}`} onClick={() => { setSection("overview"); setDetail(null); }}><span>◫</span> Overview</button>
          <button className={`nav-item ${section === "customers" ? "active" : ""}`} onClick={() => { setSection("customers"); setDetail(null); }}><span>◎</span> Customers</button>
          <button className={`nav-item ${section === "deals" ? "active" : ""}`} onClick={() => setSection("deals")}><span>◇</span> Deal pipeline</button>
          <p className="nav-label nav-spaced">INTELLIGENCE</p>
          <button className={`nav-item ${section === "intelligence" ? "active" : ""}`} onClick={() => setSection("intelligence")}><span>✳</span> Conversation lab</button>
        </nav>
        <div className="sidebar-bottom"><div className="avatar">{sessionUser.email?.slice(0, 2).toUpperCase() || "DM"}</div><div><strong>{sessionUser.email}</strong><small>{organizations.find((org) => org.id === organizationId)?.name || "Team workspace"}</small></div><button className="dots" onClick={signOut}>Sign out</button></div>
      </aside>

      <section className="content">
        <header className="topbar"><span className="crumb">Workspace <span>/</span> {detail ? detail.customer.name : section === "intelligence" ? "Conversation lab" : section[0].toUpperCase() + section.slice(1)}</span>
          <div className="top-actions"><label className="org-select-label"><span>Organization</span><select value={organizationId} onChange={(event) => { setOrganizationId(event.target.value); setDetail(null); }} aria-label="Organization">{organizations.map((org) => <option key={org.id} value={org.id}>{org.name}</option>)}</select></label><button className="icon-button" aria-label="Refresh CRM records" onClick={() => void loadWorkspace()}>↻</button></div>
        </header>
        <div className="page-body">
          {error && <p className="feedback error" role="alert">{error}</p>}
          {notice && <p className="feedback success" role="status">{notice}</p>}
          {busy && <p className="loading-line" role="status">Loading workspace…</p>}

          {section === "overview" && !detail && <>
            <section className="welcome-row"><div><p className="eyebrow">REVENUE INTELLIGENCE</p><h1>Good to see you <span>✳</span></h1><p className="subheading">Live CRM activity for {organizations.find((org) => org.id === organizationId)?.name || "your workspace"}.</p></div><button className="primary-button" onClick={() => { setSection("customers"); setShowCustomerForm(true); }}>＋ <span>Add customer</span></button></section>
            <section className="metric-grid" aria-label="Pipeline summary">
              <article className="metric-card"><p>Open pipeline</p><strong>{money(pipelineTotal, deals.find((deal) => deal.currency_code)?.currency_code || "INR")}</strong><small>From {deals.filter((deal) => deal.status === "open").length} active deals</small></article>
              <article className="metric-card"><p>Customers</p><strong>{customers.length}</strong><small>In this organization</small></article>
              <article className="metric-card"><p>Open deals</p><strong>{deals.filter((deal) => deal.status === "open").length}</strong><small>Across {new Set(deals.map((deal) => deal.customer_id)).size} customers</small></article>
            </section>
            <section className="work-grid">
              <article className="panel activity-panel"><div className="panel-heading"><div><h2>Priority relationships</h2><p>Choose a customer to view deals and conversations</p></div><button className="text-button" onClick={() => setSection("customers")}>All customers →</button></div>
                <div className="activity-list">{customers.slice(0, 5).map((customer) => <button className="activity-row activity-button" key={customer.id} onClick={() => void openCustomer(customer.id)}><div className="company-avatar">{customer.name.slice(0, 2).toUpperCase()}</div><div className="activity-copy"><strong>{customer.name}</strong><small>{customer.company || customer.email || customer.lifecycle_stage}</small></div><span className="stage-pill">{customer.lifecycle_stage.replaceAll("_", " ")}</span></button>)}{!customers.length && !busy && <p className="empty-state">No customers yet. Add your first customer to begin.</p>}</div>
              </article>
              <article className="panel activity-panel"><div className="panel-heading"><div><h2>Recent deals</h2><p>Active opportunities</p></div><button className="text-button" onClick={() => setSection("deals")}>Pipeline →</button></div>
                <div className="activity-list">{deals.slice(0, 5).map((deal) => <div className="activity-row" key={deal.id}><div className="company-avatar deal-avatar">{deal.title.slice(0, 2).toUpperCase()}</div><div className="activity-copy"><strong>{deal.title}</strong><small>{customerNames.get(deal.customer_id) || "Customer"} · {money(deal.value, deal.currency_code)}</small></div><span className="stage-pill">{deal.stage}</span></div>)}{!deals.length && !busy && <p className="empty-state">No active deals yet.</p>}</div>
              </article>
            </section>
            <MemoryDemo />
          </>}

          {section === "customers" && !detail && <section className="panel data-panel"><div className="section-heading"><div><p className="eyebrow">CUSTOMER DIRECTORY</p><h1>Customers</h1><p>Organization-scoped CRM records.</p></div><button className="primary-button" onClick={() => setShowCustomerForm(true)}>＋ Add customer</button></div>
            {showCustomerForm && <form className="crm-form form-card" onSubmit={createCustomer}><div className="memory-fields"><label>Name<input name="name" required maxLength={240} /></label><label>Company<input name="company" maxLength={240} /></label><label>Email<input name="email" type="email" /></label><label>Industry<input name="industry" maxLength={160} /></label><label>Lifecycle<select name="lifecycle_stage"><option value="prospect">Prospect</option><option value="customer">Customer</option><option value="partner">Partner</option><option value="former_customer">Former customer</option><option value="other">Other</option></select></label></div><div className="form-actions"><button className="primary-button" disabled={busy}>Save customer</button><button type="button" className="secondary-button" onClick={() => setShowCustomerForm(false)}>Cancel</button></div></form>}
            <div className="table-wrap"><table><thead><tr><th>Name</th><th>Company</th><th>Email</th><th>Industry</th><th>Stage</th></tr></thead><tbody>{customers.map((customer) => <tr key={customer.id} onClick={() => void openCustomer(customer.id)} tabIndex={0} onKeyDown={(event) => { if (event.key === "Enter") void openCustomer(customer.id); }}><td><button className="table-link" onClick={(event) => { event.stopPropagation(); void openCustomer(customer.id); }}>{customer.name}</button></td><td>{customer.company || "—"}</td><td>{customer.email || "—"}</td><td>{customer.industry || "—"}</td><td><span className="stage-pill">{customer.lifecycle_stage.replaceAll("_", " ")}</span></td></tr>)}</tbody></table>{!customers.length && !busy && <p className="empty-state">No customers found. Add one to populate this directory.</p>}</div>
          </section>}

          {section === "deals" && <section className="panel data-panel"><div className="section-heading"><div><p className="eyebrow">OPPORTUNITY TRACKING</p><h1>Deal pipeline</h1><p>Active deals with organization-scoped customer links.</p></div><button className="primary-button" onClick={() => setShowDealForm(true)} disabled={!customers.length}>＋ Add deal</button></div>
            {showDealForm && <form className="crm-form form-card" onSubmit={createDeal}><div className="memory-fields"><label>Title<input name="title" required maxLength={300} /></label><label>Customer<select name="customer_id" required>{customers.map((customer) => <option key={customer.id} value={customer.id}>{customer.name}</option>)}</select></label><label>Stage<select name="stage">{["qualification", "discovery", "proposal", "negotiation"].map((stage) => <option key={stage}>{stage}</option>)}</select></label><label>Value<input name="value" type="number" min="0" step="0.01" /></label><label>Currency<select name="currency_code"><option>INR</option><option>USD</option><option>EUR</option><option>GBP</option></select></label><label>Expected close<input name="expected_close_date" type="date" /></label></div><p className="demo-data-note">Enter both value and currency or leave value blank.</p><div className="form-actions"><button className="primary-button" disabled={busy}>Save deal</button><button type="button" className="secondary-button" onClick={() => setShowDealForm(false)}>Cancel</button></div></form>}
            <div className="table-wrap"><table><thead><tr><th>Deal</th><th>Customer</th><th>Value</th><th>Stage</th><th>Status</th><th>Expected close</th><th></th></tr></thead><tbody>{deals.map((deal) => <tr key={deal.id}><td>{deal.title}</td><td>{customerNames.get(deal.customer_id) || "Unknown"}</td><td>{money(deal.value, deal.currency_code)}</td><td><span className="stage-pill">{deal.stage}</span></td><td>{deal.status}</td><td>{displayDate(deal.expected_close_date)}</td><td><button className="text-button danger-link" onClick={() => void softDeleteDeal(deal.id)}>Archive</button></td></tr>)}</tbody></table>{!deals.length && !busy && <p className="empty-state">No active deals yet. Add a customer first, then create an opportunity.</p>}</div>
          </section>}

          {detail && <section className="customer-detail"><button className="text-button back-link" onClick={() => { setDetail(null); setBrief(null); }}>← Back to customers</button><div className="customer-hero panel"><div><p className="eyebrow">CUSTOMER PROFILE</p><h1>{detail.customer.name}</h1><p>{[detail.customer.company, detail.customer.industry, detail.customer.email].filter(Boolean).join(" · ") || "No additional profile details"}</p></div><div className="profile-actions"><span className="stage-pill">{detail.customer.lifecycle_stage.replaceAll("_", " ")}</span><button className="primary-button" onClick={() => setShowConversationForm(true)}>＋ Add conversation</button><button className="secondary-button" onClick={() => void prepareBrief()} disabled={busy}>Prepare meeting brief</button></div></div>
            {showConversationForm && <form className="crm-form panel form-card" onSubmit={createConversation}><h2>Log a conversation</h2><div className="memory-fields"><label>Subject<input name="subject" maxLength={500} /></label><label>Channel<select name="channel"><option value="meeting">Meeting</option><option value="video">Video</option><option value="phone">Phone</option><option value="email">Email</option><option value="chat">Chat</option><option value="other">Other</option></select></label><label>Date and time<input name="occurred_at" type="datetime-local" defaultValue={new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16)} required /></label><label>Related deal<select name="deal_id"><option value="">No deal selected</option>{detail.deals.map((deal) => <option key={deal.id} value={deal.id}>{deal.title}</option>)}</select></label></div><label>Transcript<textarea name="transcript" minLength={20} maxLength={30000} rows={5} required placeholder="Paste the conversation transcript…" /></label><p className="demo-data-note">The backend analyzes the transcript, stores CRM fields in Supabase, and retains context in this customer’s Hindsight bank.</p><div className="form-actions"><button className="primary-button" disabled={busy}>Analyze, save & remember</button><button type="button" className="secondary-button" onClick={() => setShowConversationForm(false)}>Cancel</button></div></form>}
            {brief && <article className="panel brief-card"><div className="panel-heading"><div><p className="eyebrow">MEETING PREP</p><h2>Evidence-backed customer brief</h2></div><button className="text-button" onClick={() => setBrief(null)}>Close</button></div><div className="brief-copy">{brief.brief.split("\n").filter(Boolean).map((line, index) => <p key={`${index}-${line}`}>{line.replace(/^#{1,4}\s|\*\*/g, "").replace(/^\*\s+/, "• ")}</p>)}</div><div className="evidence-block"><h4>Recalled memories</h4>{brief.recalled_memories.length ? <ul>{brief.recalled_memories.map((memory, index) => <li key={`${index}-${memory.type}`}><span>{memory.type}</span>{memory.text}</li>)}</ul> : <p className="empty-state">No matching memories were returned.</p>}</div></article>}
            <section className="timeline-section"><div className="panel-heading"><div><p className="eyebrow">CUSTOMER HISTORY</p><h2>Conversations</h2><p>{detail.conversations.length} recorded interactions</p></div></div><div className="timeline-list">{detail.conversations.map((conversation) => <article className="timeline-item" key={conversation.id}><div className="timeline-dot"/><div className="timeline-card"><div className="timeline-meta"><strong>{conversation.subject || `${conversation.channel} conversation`}</strong><span>{displayDate(conversation.occurred_at)}</span></div>{conversation.summary && <p>{conversation.summary}</p>}{conversation.transcript && <details><summary>View transcript</summary><p>{conversation.transcript}</p></details>}</div></article>)}{!detail.conversations.length && <p className="empty-state">No conversations recorded yet. Add one to start building customer history.</p>}</div></section>
          </section>}

          {section === "intelligence" && <><section className="welcome-row"><div><p className="eyebrow">SYNTHETIC DEMO</p><h1>Conversation lab</h1><p className="subheading">Explore Groq transcript analysis and the isolated Hindsight demo flow using synthetic details.</p></div></section><MemoryDemo /></>}

          <footer className="footer-note"><span className="status-dot"/> CRM data is scoped to the selected organization <span className="footer-divider">·</span> Hindsight stores contextual memory separately</footer>
        </div>
      </section>
    </main>
  );
}
