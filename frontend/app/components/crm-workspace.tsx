"use client";

import { createClient, type SupabaseClient, type User } from "@supabase/supabase-js";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { MemoryDemo } from "./memory-demo";

type Organization = { id: string; name: string };
type Customer = {
  id: string; organization_id: string; name: string; company: string | null;
  email: string | null; website: string | null; industry: string | null;
  company_size: string | null; lifecycle_stage: string;
  external_id: string | null; created_at: string; notes: string | null;
};
type Deal = {
  id: string; customer_id: string; title: string; value: number | null;
  currency_code: string | null; stage: string; status: string;
  expected_close_date: string | null; probability_percent: number | null;
};
type ConversationFinding = { text: string; evidence: string[]; certainty: "explicit" | "inferred" };
type ConversationAnalysis = {
  customer_needs?: ConversationFinding[];
  objections?: ConversationFinding[];
  preferences?: ConversationFinding[];
  commitments?: ConversationFinding[];
  next_steps?: ConversationFinding[];
  budgets_and_pricing?: ConversationFinding[];
  competitors?: ConversationFinding[];
  buying_signals?: ConversationFinding[];
  stakeholders?: ConversationFinding[];
  technical_requirements?: ConversationFinding[];
  security_requirements?: ConversationFinding[];
  timelines?: ConversationFinding[];
  purchase_intent?: ConversationFinding[];
  risks_and_blockers?: ConversationFinding[];
  unanswered_questions?: ConversationFinding[];
  suggested_action?: { action: string; rationale: string; evidence: string[]; certainty: "explicit" | "inferred" };
};
type Conversation = {
  id: string; subject: string | null; channel: string; occurred_at: string;
  summary: string | null; transcript: string | null; analysis?: ConversationAnalysis;
};
type CustomerDetail = { customer: Customer; deals: Deal[]; conversations: Conversation[] };
type Brief = {
  brief: string; recalled_memories: { type: string; text: string }[];
  facts?: { text: string; source_id: string; evidence_quote: string }[];
  recommendations?: { text: string; source_id: string; evidence_quote: string }[];
  unknowns?: string[]; evidence?: { source_id: string; kind: string; label: string }[];
  memory_note?: string | null;
};
type CustomerChatAnswer = {
  customer_id: string;
  facts: { text: string; source_id: string; evidence_quote: string }[];
  recommendations: { text: string; source_id: string; evidence_quote: string }[];
  unknowns: string[];
  evidence: { source_id: string; kind: "conversation" | "deal" | "memory"; label: string }[];
  memory_available: boolean;
  memory_note: string | null;
};
type CustomerChatTurn = { role: "user" | "assistant"; content: string; answer?: CustomerChatAnswer };
type CurrencyTotal = { currency_code: string; value: number };
type DashboardAnalytics = {
  customers_total: number; deals_total: number; open_deals: number; won_deals: number; lost_deals: number;
  win_rate_percent: number | null; total_pipeline_by_currency: CurrencyTotal[];
  open_pipeline_by_currency: CurrencyTotal[]; weighted_pipeline_by_currency: CurrencyTotal[] | null;
  won_revenue_by_currency: CurrencyTotal[]; lost_opportunity_by_currency: CurrencyTotal[];
  deals_by_stage: { stage: string; count: number; value_by_currency: CurrencyTotal[] }[];
  customers_by_industry: { category: string; count: number }[];
  customers_by_lifecycle: { category: string; count: number }[];
  customers_with_open_deals: number; customers_without_open_deals: number;
  customers_requiring_follow_up: number;
  deals_approaching_close: Deal[]; overdue_open_deals: Deal[]; recently_updated_deals: Deal[];
};
type Section = "overview" | "customers" | "deals" | "intelligence";

const apiBase = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL || "";
const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "";
const supabase: SupabaseClient | null = supabaseUrl && supabaseAnonKey
  ? createClient(supabaseUrl, supabaseAnonKey)
  : null;

type ApiErrorDetail = {
  code?: string;
  message?: string;
  crm_saved?: boolean;
  memory_retained?: boolean;
  conversation?: Conversation;
  analysis?: Record<string, unknown>;
};

class ApiRequestError extends Error {
  constructor(message: string, readonly status: number, readonly detail?: ApiErrorDetail) {
    super(message);
    this.name = "ApiRequestError";
  }
}

let refreshPromise: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
  if (!supabase) return null;
  if (!refreshPromise) {
    refreshPromise = supabase.auth.refreshSession()
      .then(({ data, error }) => error ? null : data.session?.access_token || null)
      .finally(() => { refreshPromise = null; });
  }
  return refreshPromise;
}

function waitForRetry(milliseconds: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new DOMException("Request aborted", "AbortError"));
    const timer = window.setTimeout(resolve, milliseconds);
    signal?.addEventListener("abort", () => {
      window.clearTimeout(timer);
      reject(new DOMException("Request aborted", "AbortError"));
    }, { once: true });
  });
}

async function api<T>(path: string, token: string, organizationId: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || "GET").toUpperCase();
  const retrySafe = ["GET", "HEAD", "OPTIONS"].includes(method);
  let currentToken = token;
  let authRetried = false;
  let attempt = 0;
  while (true) {
    let response: Response;
    try {
      response = await fetch(`${apiBase}${path}`, {
        ...init,
        headers: {
          Authorization: `Bearer ${currentToken}`,
          "X-Organization-ID": organizationId,
          ...(init.body ? { "Content-Type": "application/json" } : {}),
          ...init.headers,
        },
      });
    } catch (cause) {
      if (!retrySafe || attempt >= 2 || (cause instanceof DOMException && cause.name === "AbortError")) {
        window.dispatchEvent(new CustomEvent("dealmind:api-retry", { detail: { state: "clear" } }));
        throw cause;
      }
      attempt += 1;
      window.dispatchEvent(new CustomEvent("dealmind:api-retry", { detail: { state: "retry" } }));
      await waitForRetry(Math.random() * Math.min(8000, 500 * 2 ** attempt), init.signal || undefined);
      continue;
    }

    if (response.status === 401 && !authRetried) {
      authRetried = true;
      const refreshedToken = await refreshAccessToken();
      if (refreshedToken) { currentToken = refreshedToken; continue; }
      await supabase?.auth.signOut();
      throw new ApiRequestError("Your session expired. Sign in again to continue.", 401);
    }
    if (response.status === 401) {
      await supabase?.auth.signOut();
      throw new ApiRequestError("Your session expired. Sign in again to continue.", 401);
    }

    if (retrySafe && [408, 429, 500, 502, 503, 504].includes(response.status) && attempt < 2) {
      attempt += 1;
      window.dispatchEvent(new CustomEvent("dealmind:api-retry", { detail: { state: "retry" } }));
      const retryAfter = response.headers.get("Retry-After");
      const retryAfterMs = retryAfter
        ? (Number.isFinite(Number(retryAfter)) ? Number(retryAfter) * 1000 : Math.max(0, Date.parse(retryAfter) - Date.now()))
        : 0;
      const backoff = Math.random() * Math.min(8000, 500 * 2 ** attempt);
      await waitForRetry(Math.max(retryAfterMs, backoff), init.signal || undefined);
      continue;
    }

    window.dispatchEvent(new CustomEvent("dealmind:api-retry", { detail: { state: "clear" } }));
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = payload.detail;
      const message = typeof detail === "string" ? detail
        : detail && typeof detail.message === "string" ? detail.message
          : `Request failed (${response.status}).`;
      throw new ApiRequestError(message, response.status, typeof detail === "object" ? detail as ApiErrorDetail : undefined);
    }
    window.dispatchEvent(new CustomEvent("dealmind:api-retry", { detail: { state: "clear" } }));
    return payload as T;
  }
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

function currencyTotals(values: CurrencyTotal[] | null) {
  if (values === null) return "Not available until all open deals have value, currency, and probability.";
  if (!values.length) return "—";
  return values.map((item) => money(item.value, item.currency_code)).join(" · ");
}

function CustomerHistoryChat({ customerId, accessToken, organizationId }: { customerId: string; accessToken: string; organizationId: string }) {
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<CustomerChatTurn[]>([]);
  const [chatBusy, setChatBusy] = useState(false);
  const [chatError, setChatError] = useState("");

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const prompt = question.trim();
    if (!prompt || chatBusy) return;
    setChatBusy(true); setChatError(""); setQuestion("");
    try {
      const answer = await api<CustomerChatAnswer>(`/api/v1/customers/${customerId}/chat`, accessToken, organizationId, {
        method: "POST",
        body: JSON.stringify({
          question: prompt,
          history: turns.map(({ role, content }) => ({ role, content })).slice(-12),
        }),
      });
      const rendered = [
        ...answer.facts.map((item) => item.text),
        ...answer.recommendations.map((item) => `Suggested: ${item.text}`),
        ...answer.unknowns.map((item) => `Unknown: ${item}`),
      ].join("\n");
      setTurns((current) => [...current, { role: "user", content: prompt }, { role: "assistant", content: rendered, answer }]);
    } catch (cause) {
      setQuestion(prompt);
      setChatError(cause instanceof Error ? cause.message : "Could not answer from this customer's history.");
    } finally { setChatBusy(false); }
  }

  const reset = () => { setTurns([]); setChatError(""); setQuestion(""); };
  return <section className="panel customer-chat" aria-labelledby="customer-chat-title">
    <div className="panel-heading"><div><p className="eyebrow">CUSTOMER HISTORY ASSISTANT</p><h2 id="customer-chat-title">Ask about this customer</h2><p>Answers use only this customer&apos;s CRM records and isolated Hindsight memory.</p></div><button className="text-button" onClick={reset} disabled={!turns.length && !question}>New chat</button></div>
    {turns.map((turn, index) => <article className={`chat-turn ${turn.role}`} key={`${index}-${turn.role}`}><strong>{turn.role === "user" ? "You" : "DealMind"}</strong>{turn.role === "user" ? <p>{turn.content}</p> : <>
      {turn.answer?.memory_note && <p className="demo-data-note">{turn.answer.memory_note}</p>}
      {turn.answer?.facts.map((item, factIndex) => <div className="chat-evidence-item" key={`f-${factIndex}`}><p><strong>Recorded fact:</strong> {item.text}</p><blockquote>{item.evidence_quote}</blockquote><small>{turn.answer?.evidence.find((source) => source.source_id === item.source_id)?.label || "Source record"}</small></div>)}
      {turn.answer?.recommendations.map((item, recIndex) => <div className="chat-evidence-item suggestion" key={`r-${recIndex}`}><p><strong>Suggestion:</strong> {item.text}</p><blockquote>{item.evidence_quote}</blockquote><small>{turn.answer?.evidence.find((source) => source.source_id === item.source_id)?.label || "Source record"}</small></div>)}
      {turn.answer?.unknowns.map((item, unknownIndex) => <p className="chat-unknown" key={`u-${unknownIndex}`}>{item}</p>)}
    </>}</article>)}
    {!turns.length && <p className="empty-state">Ask about previous meetings, budget evidence, objections, commitments, or deal risks.</p>}
    {chatError && <p className="feedback error" role="alert">{chatError}</p>}
    <form className="chat-composer" onSubmit={ask}><label htmlFor="history-question">Your question</label><textarea id="history-question" value={question} onChange={(event) => setQuestion(event.target.value)} maxLength={1000} rows={3} required placeholder="What objections have they raised?" /><button className="primary-button" disabled={chatBusy || question.trim().length < 2}>{chatBusy ? "Checking CRM and Hindsight…" : "Ask DealMind"}</button></form>
  </section>;
}

export function CrmWorkspace() {
  const [sessionUser, setSessionUser] = useState<User | null>(null);
  const [accessToken, setAccessToken] = useState("");
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [organizationId, setOrganizationId] = useState("");
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [deals, setDeals] = useState<Deal[]>([]);
  const [analytics, setAnalytics] = useState<DashboardAnalytics | null>(null);
  const [customerCursor, setCustomerCursor] = useState<string | null>(null);
  const [dealCursor, setDealCursor] = useState<string | null>(null);
  const [customerToEdit, setCustomerToEdit] = useState<Customer | null>(null);
  const [dealToEdit, setDealToEdit] = useState<Deal | null>(null);
  const [detail, setDetail] = useState<CustomerDetail | null>(null);
  const [brief, setBrief] = useState<Brief | null>(null);
  const [labCustomerId, setLabCustomerId] = useState("");
  const [labCustomer, setLabCustomer] = useState<CustomerDetail | null>(null);
  const [labTranscript, setLabTranscript] = useState("");
  const [labBusy, setLabBusy] = useState(false);
  const [labLoading, setLabLoading] = useState(false);
  const [labError, setLabError] = useState("");
  const [labNotice, setLabNotice] = useState("");
  const [labMemoryRetryId, setLabMemoryRetryId] = useState<string | null>(null);
  const [labIdentityConfirmed, setLabIdentityConfirmed] = useState(false);
  const [showSyntheticDemo, setShowSyntheticDemo] = useState(false);
  const labExternalId = useRef<string | null>(null);
  const [section, setSection] = useState<Section>("overview");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [customerSearch, setCustomerSearch] = useState("");
  const [customerLifecycleFilter, setCustomerLifecycleFilter] = useState("");
  const [dealSearch, setDealSearch] = useState("");
  const [dealStageFilter, setDealStageFilter] = useState("");
  const [dealStatusFilter, setDealStatusFilter] = useState("");
  const [authMode, setAuthMode] = useState<"signin" | "signup" | "verify">("signin");
  const [authIdentifier, setAuthIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [username, setUsername] = useState("");
  const [registrationEmail, setRegistrationEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [verificationChannel, setVerificationChannel] = useState<"email" | "sms">("email");
  const [otp, setOtp] = useState("");
  const [memoryRetryId, setMemoryRetryId] = useState<string | null>(null);
  const pendingConversationExternalId = useRef<string | null>(null);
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
    supabase.auth.getSession().then(({ data, error: sessionError }) => {
      if (!mounted) return;
      if (sessionError) { setError(sessionError.message); return; }
      const session = data.session;
      if (!session) return;
      setSessionUser(session.user);
      setAccessToken(session.access_token);
    });
    const { data: listener } = supabase.auth.onAuthStateChange((_event, session) => {
      if (!mounted) return;
      setSessionUser(session?.user || null);
      setAccessToken(session?.access_token || "");
      if (!session) { setOrganizations([]); setOrganizationId(""); setCustomers([]); setDeals([]); setDetail(null); }
    });
    return () => { mounted = false; listener.subscription.unsubscribe(); };
  }, [loadOrganizations]);

  useEffect(() => {
    if (!supabase || !sessionUser || !accessToken) return;
    let active = true;
    (async () => {
      try {
        const { error: workspaceError } = await supabase.rpc("ensure_personal_workspace");
        if (workspaceError) throw new Error(`Could not prepare your workspace: ${workspaceError.message}`);
        await loadOrganizations(sessionUser);
      } catch (cause) {
        if (active) setError(cause instanceof Error ? cause.message : "Could not load organizations.");
      }
    })();
    return () => { active = false; };
  }, [accessToken, sessionUser, loadOrganizations]);

  useEffect(() => {
    const onRetryState = (event: Event) => {
      const state = (event as CustomEvent<{ state: "retry" | "clear" }>).detail?.state;
      if (state === "retry") setNotice("Temporary connection issue. Retrying this safe read…");
      if (state === "clear") setNotice((current) => current.startsWith("Temporary connection issue.") ? "" : current);
    };
    window.addEventListener("dealmind:api-retry", onRetryState);
    return () => window.removeEventListener("dealmind:api-retry", onRetryState);
  }, []);

  const loadWorkspace = useCallback(async () => {
    if (!accessToken || !organizationId) return;
    setBusy(true);
    setError("");
    try {
      const [customerPage, dealPage, dashboard] = await Promise.all([
        api<{ items: Customer[]; next_cursor: string | null }>("/api/v1/customers?limit=50", accessToken, organizationId),
        api<{ items: Deal[]; next_cursor: string | null }>("/api/v1/deals?limit=50", accessToken, organizationId),
        api<DashboardAnalytics>("/api/v1/analytics/overview", accessToken, organizationId),
      ]);
      setCustomers(customerPage.items);
      setDeals(dealPage.items);
      setAnalytics(dashboard);
      setCustomerCursor(customerPage.next_cursor);
      setDealCursor(dealPage.next_cursor);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load CRM records.");
    } finally { setBusy(false); }
  }, [accessToken, organizationId]);

  async function loadMoreCustomers() {
    if (!customerCursor) return;
    setBusy(true); setError("");
    try {
      const page = await api<{ items: Customer[]; next_cursor: string | null }>(`/api/v1/customers?limit=50&cursor=${encodeURIComponent(customerCursor)}`, accessToken, organizationId);
      setCustomers((items) => [...items, ...page.items]); setCustomerCursor(page.next_cursor);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not load more customers."); }
    finally { setBusy(false); }
  }

  async function loadMoreDeals() {
    if (!dealCursor) return;
    setBusy(true); setError("");
    try {
      const page = await api<{ items: Deal[]; next_cursor: string | null }>(`/api/v1/deals?limit=50&cursor=${encodeURIComponent(dealCursor)}`, accessToken, organizationId);
      setDeals((items) => [...items, ...page.items]); setDealCursor(page.next_cursor);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not load more deals."); }
    finally { setBusy(false); }
  }

  useEffect(() => { void loadWorkspace(); }, [loadWorkspace]);

  useEffect(() => {
    if (!customers.some((customer) => customer.id === labCustomerId)) {
      setLabCustomerId(customers[0]?.id || "");
    }
  }, [customers, labCustomerId]);

  useEffect(() => {
    if (section !== "intelligence" || !labCustomerId || !accessToken || !organizationId) return;
    let active = true;
    setLabLoading(true);
    setLabCustomer(null);
    setLabError("");
    api<CustomerDetail>(`/api/v1/customers/${labCustomerId}`, accessToken, organizationId)
      .then((data) => { if (active) setLabCustomer(data); })
      .catch((cause) => { if (active) setLabError(cause instanceof Error ? cause.message : "Could not load this customer's history."); })
      .finally(() => { if (active) setLabLoading(false); });
    return () => { active = false; };
  }, [section, labCustomerId, accessToken, organizationId]);

  const customerNames = useMemo(() => new Map(customers.map((customer) => [customer.id, customer.name])), [customers]);
  const visibleCustomers = useMemo(() => customers.filter((customer) => {
    const needle = customerSearch.trim().toLowerCase();
    return (!needle || [customer.name, customer.company || "", customer.email || "", customer.industry || ""].some((value) => value.toLowerCase().includes(needle)))
      && (!customerLifecycleFilter || customer.lifecycle_stage === customerLifecycleFilter);
  }), [customers, customerSearch, customerLifecycleFilter]);
  const visibleDeals = useMemo(() => deals.filter((deal) => {
    const needle = dealSearch.trim().toLowerCase();
    return (!needle || `${deal.title} ${customerNames.get(deal.customer_id) || ""}`.toLowerCase().includes(needle))
      && (!dealStageFilter || deal.stage === dealStageFilter)
      && (!dealStatusFilter || deal.status === dealStatusFilter);
  }), [deals, dealSearch, dealStageFilter, dealStatusFilter, customerNames]);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!supabase) return;
    setBusy(true); setError("");
    const identifier = authIdentifier.trim();
    const credentials = identifier.includes("@")
      ? { email: identifier.toLowerCase(), password }
      : { phone: identifier, password };
    const { error: signInError } = await supabase.auth.signInWithPassword(credentials);
    setPassword("");
    if (signInError) { setError(signInError.message); setBusy(false); return; }
    setBusy(false);
  }

  async function register(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!supabase) return;
    const normalizedUsername = username.trim().toLowerCase();
    const normalizedEmail = registrationEmail.trim().toLowerCase();
    const normalizedPhone = phone.trim();
    if (!/^[a-z0-9._-]{3,30}$/.test(normalizedUsername)) { setError("Username must be 3–30 characters using letters, numbers, dot, underscore, or hyphen."); return; }
    if (!/^\+[1-9]\d{7,14}$/.test(normalizedPhone)) { setError("Enter the mobile number in international format, for example +14155552671."); return; }
    if (password.length < 8) { setError("Password must be at least 8 characters."); return; }
    setBusy(true); setError(""); setNotice("");
    const metadata = {
      dealmind_registration: "true", first_name: firstName.trim(), last_name: lastName.trim(),
      username: normalizedUsername, email: normalizedEmail, phone: normalizedPhone,
      verification_channel: verificationChannel,
    };
    const result = verificationChannel === "email"
      ? await supabase.auth.signUp({ email: normalizedEmail, password, options: { data: metadata, emailRedirectTo: window.location.origin } })
      : await supabase.auth.signUp({ phone: normalizedPhone, password, options: { data: metadata, channel: "sms" } });
    setBusy(false);
    if (result.error) {
      setError("Registration could not be completed. Check that your email, mobile number, and username are valid and unused.");
      return;
    }
    setPassword("");
    if (result.data.session) {
      setError("Your account was created. Sign in to continue.");
      setAuthIdentifier(verificationChannel === "email" ? normalizedEmail : normalizedPhone);
      setAuthMode("signin");
      return;
    }
    setNotice(verificationChannel === "email"
      ? "Check your email for a verification code or confirmation link. If you open the link, DealMind will verify your account and sign you in."
      : "We sent a verification code to your mobile number.");
    setAuthMode("verify");
  }

  async function verifyRegistration(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!supabase) return;
    setBusy(true); setError("");
    const result = verificationChannel === "email"
      ? await supabase.auth.verifyOtp({ email: registrationEmail.trim().toLowerCase(), token: otp.trim(), type: "email" })
      : await supabase.auth.verifyOtp({ phone: phone.trim(), token: otp.trim(), type: "sms" });
    setBusy(false);
    if (result.error) { setError("That verification code is invalid or expired. Request a new code and try again."); return; }
    setAuthIdentifier(verificationChannel === "email" ? registrationEmail.trim().toLowerCase() : phone.trim());
    setOtp("");
    setNotice("Your account is verified. You can now sign in.");
    setAuthMode("signin");
  }

  async function resendRegistrationCode() {
    if (!supabase) return;
    setBusy(true); setError("");
    const result = verificationChannel === "email"
      ? await supabase.auth.resend({ type: "signup", email: registrationEmail.trim().toLowerCase() })
      : await supabase.auth.resend({ type: "sms", phone: phone.trim() });
    setBusy(false);
    if (result.error) setError("Could not resend the code. Check Supabase Auth configuration and try again.");
    else setNotice("A new verification code was sent.");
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
      const body = {
        name: form.get("name"), company: form.get("company") || null, email: form.get("email") || null,
        website: form.get("website") || null, company_size: form.get("company_size") || null,
        industry: form.get("industry") || null, notes: form.get("notes") || null,
        lifecycle_stage: form.get("lifecycle_stage"),
      };
      const saved = await api<Customer>(customerToEdit ? `/api/v1/customers/${customerToEdit.id}` : "/api/v1/customers", accessToken, organizationId, {
        method: customerToEdit ? "PATCH" : "POST", body: JSON.stringify(body),
      });
      setCustomers((items) => customerToEdit
        ? items.map((item) => item.id === saved.id ? saved : item)
        : [...items, saved].sort((a, b) => a.name.localeCompare(b.name)));
      setCustomerToEdit(null); setShowCustomerForm(false);
      setNotice(customerToEdit ? `${saved.name} updated.` : `${saved.name} added.`);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not create customer."); }
    finally { setBusy(false); }
  }

  async function createDeal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    const amount = String(form.get("value") || "").trim();
    setBusy(true); setError(""); setNotice("");
    try {
      const body = {
        customer_id: form.get("customer_id"), title: form.get("title"), stage: form.get("stage"),
        status: form.get("status") || "open",
        value: amount ? Number(amount) : null, currency_code: amount ? form.get("currency_code") : null,
        probability_percent: form.get("probability_percent") === "" ? null : Number(form.get("probability_percent")),
        expected_close_date: form.get("expected_close_date") || null,
      };
      const saved = await api<Deal>(dealToEdit ? `/api/v1/deals/${dealToEdit.id}` : "/api/v1/deals", accessToken, organizationId, {
        method: dealToEdit ? "PATCH" : "POST", body: JSON.stringify(body),
      });
      setDeals((items) => dealToEdit
        ? items.map((item) => item.id === saved.id ? saved : item)
        : [saved, ...items]);
      setDetail((current) => current ? {
        ...current,
        deals: current.deals.filter((item) => item.id !== saved.id && item.customer_id === current.customer.id)
          .concat(saved.customer_id === current.customer.id ? [saved] : []),
      } : current);
      setDealToEdit(null); setShowDealForm(false);
      setNotice(dealToEdit ? "Deal updated." : "Deal created.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not create deal."); }
    finally { setBusy(false); }
  }

  async function createConversation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!detail) return;
    const form = new FormData(event.currentTarget);
    setBusy(true); setError(""); setNotice("");
    const externalId = pendingConversationExternalId.current || crypto.randomUUID();
    pendingConversationExternalId.current = externalId;
    try {
      const result = await api<{ conversation: Conversation }>(`/api/v1/customers/${detail.customer.id}/conversations`, accessToken, organizationId, {
        method: "POST", body: JSON.stringify({
          subject: form.get("subject") || null, channel: form.get("channel"),
          occurred_at: new Date(String(form.get("occurred_at"))).toISOString(),
          deal_id: form.get("deal_id") || null, transcript: form.get("transcript"), external_id: externalId,
        }),
      });
      pendingConversationExternalId.current = null;
      setDetail((current) => current ? { ...current, conversations: [result.conversation, ...current.conversations] } : current);
      setShowConversationForm(false); setNotice("Conversation saved and sent to Hindsight memory.");
    } catch (cause) {
      if (cause instanceof ApiRequestError && cause.detail?.crm_saved && cause.detail.conversation) {
        setDetail((current) => current ? {
          ...current,
          conversations: [cause.detail!.conversation!, ...current.conversations.filter((item) => item.id !== cause.detail!.conversation!.id)],
        } : current);
        if (cause.detail.code === "transcript_analysis_failed") {
          setNotice("The transcript is saved in CRM, but analysis failed. Retry Analyze, save & remember; the same conversation ID will be reused.");
        } else {
          pendingConversationExternalId.current = null;
          setShowConversationForm(false);
          setMemoryRetryId(cause.detail.conversation.id);
          setNotice("The conversation and analysis are saved in CRM, but Hindsight memory was not. Do not submit it again; use the memory-only retry below.");
        }
      } else {
        setError(`${cause instanceof Error ? cause.message : "Could not save the conversation."} If the request timed out, check this customer’s conversation history before submitting again.`);
      }
    }
    finally { setBusy(false); }
  }

  async function retryMemoryRetention() {
    if (!memoryRetryId || !detail) return;
    setBusy(true); setError("");
    try {
      await api<{ status: "retained"; bank_id: string }>(
        `/api/v1/customers/${detail.customer.id}/conversations/${memoryRetryId}/memory-retry`,
        accessToken, organizationId, { method: "POST" },
      );
      setMemoryRetryId(null);
      setNotice("Hindsight memory was retained for the saved CRM conversation.");
    } catch (cause) {
      setError(cause instanceof Error ? `${cause.message} The CRM conversation remains saved; you can retry memory again.` : "Memory retry failed. The CRM conversation remains saved.");
    } finally { setBusy(false); }
  }

  async function saveLabConversation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!labCustomer || !labIdentityConfirmed) return;
    const form = new FormData(event.currentTarget);
    setLabBusy(true); setLabError(""); setLabNotice("");
    const externalId = labExternalId.current || (labExternalId.current = crypto.randomUUID());
    try {
      const result = await api<{ conversation: Conversation }>(
        `/api/v1/customers/${labCustomer.customer.id}/conversations`, accessToken, organizationId,
        { method: "POST", body: JSON.stringify({
          subject: form.get("lab_subject") || null,
          channel: form.get("lab_channel"),
          occurred_at: new Date(String(form.get("lab_occurred_at"))).toISOString(),
          transcript: labTranscript,
          external_id: externalId,
        }) },
      );
      labExternalId.current = null;
      setLabCustomer((current) => current ? { ...current, conversations: [result.conversation, ...current.conversations.filter((item) => item.id !== result.conversation.id)] } : current);
      setLabTranscript(""); setLabIdentityConfirmed(false);
      setLabNotice("Conversation saved to this CRM customer and retained in their isolated Hindsight memory.");
    } catch (cause) {
      if (cause instanceof ApiRequestError && cause.detail?.crm_saved && cause.detail.conversation) {
        setLabCustomer((current) => current ? { ...current, conversations: [cause.detail!.conversation!, ...current.conversations.filter((item) => item.id !== cause.detail!.conversation!.id)] } : current);
        if (cause.detail.code === "transcript_analysis_failed") {
          setLabNotice("The transcript is saved to CRM, but Groq analysis failed. Retry the same submission; the existing conversation will be reused.");
        } else {
          labExternalId.current = null;
          setLabMemoryRetryId(cause.detail.conversation.id);
          setLabNotice("CRM conversation saved, but Hindsight retention failed. The saved item is shown below; use Retry memory only.");
        }
      } else {
        setLabError(`${cause instanceof Error ? cause.message : "Could not save this conversation."} Keep this customer selected and retry; the same request ID will be reused.`);
      }
    } finally { setLabBusy(false); }
  }

  async function retryLabMemory() {
    if (!labCustomer || !labMemoryRetryId) return;
    setLabBusy(true); setLabError("");
    try {
      await api(`/api/v1/customers/${labCustomer.customer.id}/conversations/${labMemoryRetryId}/memory-retry`, accessToken, organizationId, { method: "POST" });
      setLabMemoryRetryId(null); setLabNotice("Hindsight memory is now retained for the saved CRM conversation.");
    } catch (cause) { setLabError(cause instanceof Error ? `${cause.message} The CRM conversation remains saved; retry memory again.` : "Memory retry failed; the CRM conversation remains saved."); }
    finally { setLabBusy(false); }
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
      <p className="eyebrow">REVENUE INTELLIGENCE</p>
      {authMode === "signin" && <><h1>Sign in to your workspace</h1>
        <p>Use your email or verified mobile number and password.</p>
        <form className="crm-form" onSubmit={signIn}>
          <label>Email or mobile number<input autoComplete="username" value={authIdentifier} onChange={(event) => setAuthIdentifier(event.target.value)} required /></label>
          <label>Password<input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required /></label>
          <button className="primary-button" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
        <p className="auth-switch">New to DealMind? <button type="button" className="text-button" onClick={() => { setError(""); setNotice(""); setAuthMode("signup"); }}>Create an account</button></p>
      </>}
      {authMode === "signup" && <><h1>Create your account</h1>
        <p>Enter your details. We’ll send a one-time code to your email or mobile number.</p>
        <form className="crm-form" onSubmit={register}>
          <div className="memory-fields"><label>First name<input autoComplete="given-name" maxLength={80} value={firstName} onChange={(event) => setFirstName(event.target.value)} required /></label><label>Last name<input autoComplete="family-name" maxLength={80} value={lastName} onChange={(event) => setLastName(event.target.value)} required /></label></div>
          <label>Username<input autoComplete="username" minLength={3} maxLength={30} value={username} onChange={(event) => setUsername(event.target.value)} required /></label>
          <label>Email<input type="email" autoComplete="email" value={registrationEmail} onChange={(event) => setRegistrationEmail(event.target.value)} required /></label>
          <label>Mobile number<input type="tel" autoComplete="tel" placeholder="+14155552671" value={phone} onChange={(event) => setPhone(event.target.value)} required /></label>
          <label>Password<input type="password" autoComplete="new-password" minLength={8} value={password} onChange={(event) => setPassword(event.target.value)} required /></label>
          <label>Send verification code by<select value={verificationChannel} onChange={(event) => setVerificationChannel(event.target.value as "email" | "sms")}><option value="email">Email</option><option value="sms">SMS</option></select></label>
          <button className="primary-button" disabled={busy}>{busy ? "Creating account…" : "Continue to verification"}</button>
        </form>
        <p className="auth-switch">Already registered? <button type="button" className="text-button" onClick={() => { setError(""); setNotice(""); setAuthMode("signin"); }}>Sign in</button></p>
      </>}
      {authMode === "verify" && <><h1>Verify your account</h1>
        <p>{verificationChannel === "email"
          ? `Enter the code sent to ${registrationEmail}, or open the confirmation link in that email. If you confirmed in another tab, return here or refresh.`
          : `Enter the one-time code sent to ${phone}.`}</p>
        <form className="crm-form" onSubmit={verifyRegistration}>
          <label>Verification code<input inputMode="numeric" autoComplete="one-time-code" value={otp} onChange={(event) => setOtp(event.target.value)} required /></label>
          <button className="primary-button" disabled={busy}>{busy ? "Verifying…" : "Verify and continue"}</button>
        </form>
        <div className="auth-switch"><button className="text-button" type="button" onClick={() => void resendRegistrationCode()} disabled={busy}>Resend code</button><button className="text-button" type="button" onClick={() => { setAuthMode("signup"); setError(""); }}>Back</button></div>
      </>}
      {notice && <p className="feedback success" role="status">{notice}</p>}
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
        <div className="sidebar-bottom"><div className="avatar">{(sessionUser.email || sessionUser.phone)?.slice(0, 2).toUpperCase() || "DM"}</div><div><strong>{sessionUser.email || sessionUser.phone}</strong><small>{organizations.find((org) => org.id === organizationId)?.name || "Team workspace"}</small></div><button className="dots" onClick={signOut}>Sign out</button></div>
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
            {analytics && <><section className="metric-grid" aria-label="CRM analytics">
              <article className="metric-card"><p>Total customers</p><strong>{analytics.customers_total}</strong><small>In this organization</small></article>
              <article className="metric-card"><p>Total active deals</p><strong>{analytics.deals_total}</strong><small>Archived deals excluded</small></article>
              <article className="metric-card"><p>Open deals</p><strong>{analytics.open_deals}</strong><small>Across active pipeline</small></article>
              <article className="metric-card"><p>Won deals</p><strong>{analytics.won_deals}</strong><small>Recorded as won</small></article>
              <article className="metric-card"><p>Lost deals</p><strong>{analytics.lost_deals}</strong><small>Recorded as lost</small></article>
              <article className="metric-card"><p>Win rate</p><strong>{analytics.win_rate_percent === null ? "—" : `${analytics.win_rate_percent}%`}</strong><small>Won ÷ (won + lost)</small></article>
              <article className="metric-card"><p>Total pipeline value</p><strong>{currencyTotals(analytics.total_pipeline_by_currency)}</strong><small>Grouped by currency</small></article>
              <article className="metric-card"><p>Open pipeline</p><strong>{currencyTotals(analytics.open_pipeline_by_currency)}</strong><small>Open deals only</small></article>
              <article className="metric-card"><p>Weighted pipeline</p><strong>{currencyTotals(analytics.weighted_pipeline_by_currency)}</strong><small>Only when every open deal has reliable inputs</small></article>
              <article className="metric-card"><p>Won revenue</p><strong>{currencyTotals(analytics.won_revenue_by_currency)}</strong><small>Grouped by currency</small></article>
              <article className="metric-card"><p>Lost opportunity value</p><strong>{currencyTotals(analytics.lost_opportunity_by_currency)}</strong><small>Grouped by currency</small></article>
              <article className="metric-card"><p>Customers with active deals</p><strong>{analytics.customers_with_open_deals}</strong><small>{analytics.customers_without_open_deals} without open deals</small></article>
              <article className="metric-card"><p>Customers needing follow-up</p><strong>{analytics.customers_requiring_follow_up}</strong><small>Have overdue open deals</small></article>
            </section>
            <section className="analytics-panels"><article className="panel analytics-panel"><div className="panel-heading"><div><h2>Pipeline by stage</h2><p>Active CRM deals, with values grouped by currency</p></div></div><div className="stage-chart">{analytics.deals_by_stage.map((item) => <div className="stage-chart-row" key={item.stage}><div className="stage-chart-label"><strong>{item.stage.replaceAll("_", " ")}</strong><span>{item.count}</span></div><div className="stage-bar-track"><div className="stage-bar" style={{ width: `${analytics.deals_total ? Math.max(4, item.count / analytics.deals_total * 100) : 0}%` }} /></div><small>{currencyTotals(item.value_by_currency)}</small></div>)}{!analytics.deals_by_stage.length && <p className="empty-state">No active deals to chart yet.</p>}</div></article>
              <article className="panel analytics-panel"><div className="panel-heading"><div><h2>Customer mix</h2><p>Industry and lifecycle records</p></div></div><div className="category-chart"><strong>By lifecycle</strong>{analytics.customers_by_lifecycle.map((item) => <p key={item.category}>{item.category.replaceAll("_", " ")} <span>{item.count}</span></p>)}<strong>By industry</strong>{analytics.customers_by_industry.map((item) => <p key={item.category}>{item.category} <span>{item.count}</span></p>)}</div></article></section>
            <section className="panel intelligence-panel"><div className="panel-heading"><div><h2>Deal follow-up alerts</h2><p>Based on recorded close dates and update timestamps.</p></div></div><div className="alert-columns"><div><strong>Closing in 30 days</strong>{analytics.deals_approaching_close.map((deal) => <p key={deal.id}>{deal.title} · {displayDate(deal.expected_close_date)}</p>)}{!analytics.deals_approaching_close.length && <small>None</small>}</div><div><strong>Past expected close</strong>{analytics.overdue_open_deals.map((deal) => <p key={deal.id}>{deal.title} · {displayDate(deal.expected_close_date)}</p>)}{!analytics.overdue_open_deals.length && <small>None</small>}</div></div></section></>}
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

          {section === "customers" && !detail && <section className="panel data-panel"><div className="section-heading"><div><p className="eyebrow">CUSTOMER DIRECTORY</p><h1>Customers</h1><p>Showing {customers.length} loaded customer records. Use Load more to browse the next page.</p></div><button className="primary-button" onClick={() => { setCustomerToEdit(null); setShowCustomerForm(true); }}>＋ Add customer</button></div>
            {showCustomerForm && <form key={customerToEdit?.id || "new-customer"} className="crm-form form-card" onSubmit={createCustomer}><h2>{customerToEdit ? "Edit customer" : "Add customer"}</h2><div className="memory-fields"><label>Name<input name="name" required maxLength={240} defaultValue={customerToEdit?.name || ""} /></label><label>Company<input name="company" maxLength={240} defaultValue={customerToEdit?.company || ""} /></label><label>Email<input name="email" type="email" defaultValue={customerToEdit?.email || ""} /></label><label>Website<input name="website" type="url" defaultValue={customerToEdit?.website || ""} /></label><label>Industry<input name="industry" maxLength={160} defaultValue={customerToEdit?.industry || ""} /></label><label>Company size<input name="company_size" maxLength={80} defaultValue={customerToEdit?.company_size || ""} /></label><label>Lifecycle<select name="lifecycle_stage" defaultValue={customerToEdit?.lifecycle_stage || "prospect"}><option value="prospect">Prospect</option><option value="customer">Customer</option><option value="partner">Partner</option><option value="former_customer">Former customer</option><option value="other">Other</option></select></label><label>Notes<textarea name="notes" rows={3} defaultValue={customerToEdit?.notes || ""} /></label></div><div className="form-actions"><button className="primary-button" disabled={busy}>{customerToEdit ? "Save changes" : "Save customer"}</button><button type="button" className="secondary-button" onClick={() => { setShowCustomerForm(false); setCustomerToEdit(null); }}>Cancel</button></div></form>}
            <div className="table-tools"><label>Search customers<input value={customerSearch} onChange={(event) => setCustomerSearch(event.target.value)} placeholder="Name, company, email, industry" /></label><label>Lifecycle<select value={customerLifecycleFilter} onChange={(event) => setCustomerLifecycleFilter(event.target.value)}><option value="">All stages</option><option value="prospect">Prospect</option><option value="customer">Customer</option><option value="partner">Partner</option><option value="former_customer">Former customer</option><option value="other">Other</option></select></label></div>
            <div className="table-wrap"><table><thead><tr><th>Name</th><th>Company</th><th>Email</th><th>Industry</th><th>Stage</th><th>Actions</th></tr></thead><tbody>{visibleCustomers.map((customer) => <tr key={customer.id}><td><button className="table-link" onClick={() => void openCustomer(customer.id)}>{customer.name}</button></td><td>{customer.company || "—"}</td><td>{customer.email || "—"}</td><td>{customer.industry || "—"}</td><td><span className="stage-pill">{customer.lifecycle_stage.replaceAll("_", " ")}</span></td><td><button className="text-button" onClick={() => { setCustomerToEdit(customer); setShowCustomerForm(true); }}>Edit</button></td></tr>)}</tbody></table>{!visibleCustomers.length && !busy && <p className="empty-state">No customers match these filters. Add a customer or change the search.</p>}</div>
            {customerCursor && <button className="secondary-button load-more" onClick={() => void loadMoreCustomers()} disabled={busy}>{busy ? "Loading…" : "Load more customers"}</button>}
          </section>}

          {section === "deals" && <section className="panel data-panel"><div className="section-heading"><div><p className="eyebrow">OPPORTUNITY TRACKING</p><h1>Deal pipeline</h1><p>Showing {deals.length} loaded active deals. Use Load more to browse the next page.</p></div><button className="primary-button" onClick={() => { setDealToEdit(null); setShowDealForm(true); }} disabled={!customers.length}>＋ Add deal</button></div>
            {showDealForm && <form key={dealToEdit?.id || "new-deal"} className="crm-form form-card" onSubmit={createDeal}><h2>{dealToEdit ? "Edit deal" : "Create deal"}</h2><div className="memory-fields"><label>Title<input name="title" required maxLength={300} defaultValue={dealToEdit?.title || ""} /></label><label>Customer<select name="customer_id" required defaultValue={dealToEdit?.customer_id || customers[0]?.id}>{customers.map((customer) => <option key={customer.id} value={customer.id}>{customer.name}</option>)}</select></label><label>Stage<select name="stage" defaultValue={dealToEdit?.stage || "qualification"}>{["qualification", "discovery", "proposal", "negotiation", "closed_won", "closed_lost"].map((stage) => <option key={stage} value={stage}>{stage.replaceAll("_", " ")}</option>)}</select></label><label>Status<select name="status" defaultValue={dealToEdit?.status || "open"}><option value="open">Open</option><option value="won">Won</option><option value="lost">Lost</option><option value="paused">Paused</option></select></label><label>Value<input name="value" type="number" min="0" step="0.01" defaultValue={dealToEdit?.value ?? ""} /></label><label>Currency<select name="currency_code" defaultValue={dealToEdit?.currency_code || "INR"}><option>INR</option><option>USD</option><option>EUR</option><option>GBP</option></select></label><label>Probability %<input name="probability_percent" type="number" min="0" max="100" defaultValue={dealToEdit?.probability_percent ?? ""} /></label><label>Expected close<input name="expected_close_date" type="date" defaultValue={dealToEdit?.expected_close_date || ""} /></label></div><p className="demo-data-note">Enter both value and currency or leave value blank. Changing the customer may be blocked when history is linked.</p><div className="form-actions"><button className="primary-button" disabled={busy}>{dealToEdit ? "Save changes" : "Create deal"}</button><button type="button" className="secondary-button" onClick={() => { setShowDealForm(false); setDealToEdit(null); }}>Cancel</button></div></form>}
            <div className="table-tools"><label>Search deals<input value={dealSearch} onChange={(event) => setDealSearch(event.target.value)} placeholder="Deal or customer" /></label><label>Stage<select value={dealStageFilter} onChange={(event) => setDealStageFilter(event.target.value)}><option value="">All stages</option>{["qualification", "discovery", "proposal", "negotiation", "closed_won", "closed_lost"].map((stage) => <option key={stage} value={stage}>{stage.replaceAll("_", " ")}</option>)}</select></label><label>Status<select value={dealStatusFilter} onChange={(event) => setDealStatusFilter(event.target.value)}><option value="">All statuses</option>{["open", "won", "lost", "paused"].map((value) => <option key={value}>{value}</option>)}</select></label></div>
            <div className="table-wrap"><table><thead><tr><th>Deal</th><th>Customer</th><th>Value</th><th>Stage</th><th>Status</th><th>Expected close</th><th>Actions</th></tr></thead><tbody>{visibleDeals.map((deal) => <tr key={deal.id}><td>{deal.title}</td><td>{customerNames.get(deal.customer_id) || "Unknown"}</td><td>{money(deal.value, deal.currency_code)}</td><td><span className="stage-pill">{deal.stage.replaceAll("_", " ")}</span></td><td>{deal.status}</td><td>{displayDate(deal.expected_close_date)}</td><td><button className="text-button" onClick={() => { setDealToEdit(deal); setShowDealForm(true); }}>Edit</button><button className="text-button danger-link" onClick={() => void softDeleteDeal(deal.id)}>Archive</button></td></tr>)}</tbody></table>{!visibleDeals.length && !busy && <p className="empty-state">No deals match these filters. Add a deal or change the search.</p>}</div>
            {dealCursor && <button className="secondary-button load-more" onClick={() => void loadMoreDeals()} disabled={busy}>{busy ? "Loading…" : "Load more deals"}</button>}
          </section>}

          {detail && <section className="customer-detail"><button className="text-button back-link" onClick={() => { setDetail(null); setBrief(null); }}>← Back to customers</button><div className="customer-hero panel"><div><p className="eyebrow">CUSTOMER PROFILE</p><h1>{detail.customer.name}</h1><p>{[detail.customer.company, detail.customer.industry, detail.customer.email].filter(Boolean).join(" · ") || "No additional profile details"}</p></div><div className="profile-actions"><span className="stage-pill">{detail.customer.lifecycle_stage.replaceAll("_", " ")}</span><button className="primary-button" onClick={() => setShowConversationForm(true)}>＋ Add conversation</button><button className="secondary-button" onClick={() => void prepareBrief()} disabled={busy}>Prepare meeting brief</button></div></div>
            {showConversationForm && <form className="crm-form panel form-card" onSubmit={createConversation}><h2>Log a conversation</h2><div className="memory-fields"><label>Subject<input name="subject" maxLength={500} /></label><label>Channel<select name="channel"><option value="meeting">Meeting</option><option value="video">Video</option><option value="phone">Phone</option><option value="email">Email</option><option value="chat">Chat</option><option value="other">Other</option></select></label><label>Date and time<input name="occurred_at" type="datetime-local" defaultValue={new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16)} required /></label><label>Related deal<select name="deal_id"><option value="">No deal selected</option>{detail.deals.map((deal) => <option key={deal.id} value={deal.id}>{deal.title}</option>)}</select></label></div><label>Transcript<textarea name="transcript" minLength={20} maxLength={30000} rows={5} required onChange={() => { pendingConversationExternalId.current = null; }} placeholder="Paste the conversation transcript…" /></label><p className="demo-data-note">This transcript will be stored for <strong>{detail.customer.name}</strong>{detail.customer.company ? ` at ${detail.customer.company}` : ""} and retained in that customer’s Hindsight bank.</p><label className="identity-confirm"><input type="checkbox" required /> I confirmed that this transcript belongs to {detail.customer.name}{detail.customer.company ? ` at ${detail.customer.company}` : ""}.</label><div className="form-actions"><button className="primary-button" disabled={busy}>Analyze, save & remember</button><button type="button" className="secondary-button" onClick={() => { setShowConversationForm(false); pendingConversationExternalId.current = null; }}>Cancel</button></div></form>}
            {memoryRetryId && <div className="feedback warning" role="alert"><strong>CRM conversation saved; Hindsight memory is pending.</strong><p>Do not submit the transcript again. The analysis and conversation are in the timeline below.</p><button className="secondary-button" onClick={() => void retryMemoryRetention()} disabled={busy}>{busy ? "Retrying memory…" : "Retry memory only"}</button></div>}
            {brief && <article className="panel brief-card"><div className="panel-heading"><div><p className="eyebrow">MEETING PREP</p><h2>Evidence-backed customer brief</h2></div><button className="text-button" onClick={() => setBrief(null)}>Close</button></div>{brief.memory_note && <p className="feedback warning">{brief.memory_note}</p>}<div className="brief-copy">{brief.brief.split("\n").filter(Boolean).map((line, index) => <p key={`${index}-${line}`}>{line.replace(/^#{1,4}\s|\*\*/g, "").replace(/^\*\s+/, "• ")}</p>)}</div><div className="evidence-block"><h4>Evidence cited</h4>{brief.facts?.length || brief.recommendations?.length ? <ul>{[...(brief.facts || []), ...(brief.recommendations || [])].map((item, index) => <li key={`${index}-${item.source_id}`}><span>{brief.recommendations?.includes(item) ? "suggestion" : "fact"}</span>{item.evidence_quote} — {brief.evidence?.find((source) => source.source_id === item.source_id)?.label || "Source record"}</li>)}</ul> : <p className="empty-state">No facts were available to cite.</p>}</div><div className="evidence-block"><h4>Recalled memories</h4>{brief.recalled_memories.length ? <ul>{brief.recalled_memories.map((memory, index) => <li key={`${index}-${memory.type}`}><span>{memory.type}</span>{memory.text}</li>)}</ul> : <p className="empty-state">No matching memories were returned.</p>}</div></article>}
            <CustomerHistoryChat key={detail.customer.id} customerId={detail.customer.id} accessToken={accessToken} organizationId={organizationId} />
            <section className="timeline-section"><div className="panel-heading"><div><p className="eyebrow">CUSTOMER HISTORY</p><h2>Conversations</h2><p>{detail.conversations.length} recorded interactions</p></div></div><div className="timeline-list">{detail.conversations.map((conversation) => <article className="timeline-item" key={conversation.id}><div className="timeline-dot"/><div className="timeline-card"><div className="timeline-meta"><strong>{conversation.subject || `${conversation.channel} conversation`}</strong><span>{displayDate(conversation.occurred_at)}</span></div>{conversation.summary && <p>{conversation.summary}</p>}{conversation.analysis && <details><summary>View analysis and evidence</summary>{(["customer_needs", "objections", "preferences", "commitments", "next_steps", "budgets_and_pricing", "competitors", "buying_signals", "stakeholders", "technical_requirements", "security_requirements", "timelines", "purchase_intent", "risks_and_blockers", "unanswered_questions"] as const).map((category) => <div key={category}><strong>{category.replaceAll("_", " ")}</strong>{(conversation.analysis?.[category] || []).map((finding, index) => <p key={`${category}-${index}`}>{finding.text} <span className="certainty-label">{finding.certainty}</span>{finding.evidence.map((quote, quoteIndex) => <blockquote key={quoteIndex}>{quote}</blockquote>)}</p>)}</div>)}{conversation.analysis.suggested_action && <p><strong>Suggested action:</strong> {conversation.analysis.suggested_action.action}<br />{conversation.analysis.suggested_action.rationale}</p>}</details>}{conversation.transcript && <details><summary>View transcript</summary><p>{conversation.transcript}</p></details>}</div></article>)}{!detail.conversations.length && <p className="empty-state">No conversations recorded yet. Add one to start building customer history.</p>}</div></section>
          </section>}

          {section === "intelligence" && <><section className="welcome-row"><div><p className="eyebrow">CUSTOMER INTELLIGENCE</p><h1>Conversation lab</h1><p className="subheading">Choose a CRM customer to save a transcript to their profile and isolated Hindsight memory.</p></div><button className="secondary-button" onClick={() => setShowSyntheticDemo((value) => !value)}>{showSyntheticDemo ? "Hide synthetic demo" : "Open synthetic demo"}</button></section>
            {!customers.length && <section className="panel"><p className="empty-state">Create a CRM customer before recording a real customer conversation.</p><button className="primary-button" onClick={() => { setSection("customers"); setShowCustomerForm(true); }}>＋ Add customer</button></section>}
            {!!customers.length && <section className="panel data-panel"><div className="memory-fields"><label>Select CRM customer<select value={labCustomerId} onChange={(event) => { setLabCustomerId(event.target.value); setLabIdentityConfirmed(false); labExternalId.current = null; }} aria-label="Conversation customer">{customers.map((customer) => <option key={customer.id} value={customer.id}>{customer.name}{customer.company ? ` — ${customer.company}` : ""}</option>)}</select></label><label>Company<input value={labCustomer?.customer.company || ""} readOnly aria-label="Selected customer company" /></label></div>{customerCursor && <button type="button" className="text-button" onClick={() => void loadMoreCustomers()} disabled={busy}>Load more customers for selection</button>}
              {labCustomer && <><div className="panel-heading"><div><h2>Record a CRM conversation</h2><p>Customer ID {labCustomer.customer.id} · {labCustomer.conversations.length} saved conversations</p></div></div>
                <form className="crm-form form-card" onSubmit={saveLabConversation}><div className="memory-fields"><label>Subject<input name="lab_subject" maxLength={500} /></label><label>Channel<select name="lab_channel"><option value="meeting">Meeting</option><option value="video">Video</option><option value="phone">Phone</option><option value="email">Email</option><option value="chat">Chat</option><option value="other">Other</option></select></label><label>Date and time<input name="lab_occurred_at" type="datetime-local" defaultValue={new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16)} required /></label></div><label>Transcript<textarea name="lab_transcript" minLength={20} maxLength={30000} rows={6} required value={labTranscript} onChange={(event) => { setLabTranscript(event.target.value); setLabIdentityConfirmed(false); labExternalId.current = null; }} placeholder="Paste the sales conversation transcript…" /></label>
                  {(() => { const text = labTranscript.toLowerCase(); const mentioned = customers.filter((item) => item.id !== labCustomer.customer.id && [item.name, item.company || ""].some((value) => value.trim().length >= 3 && text.includes(value.toLowerCase()))); return mentioned.length ? <p className="feedback warning" role="alert">Possible customer mismatch: transcript mentions {mentioned.map((item) => item.name).join(", ")}, but the selected customer is {labCustomer.customer.name}. Verify the identity before saving.</p> : null; })()}
                  <p className="demo-data-note">This uses the selected CRM record’s database ID. The backend confirms organization membership and does not infer or change identity from transcript text.</p><label className="identity-confirm"><input type="checkbox" checked={labIdentityConfirmed} onChange={(event) => setLabIdentityConfirmed(event.target.checked)} required /> I verified this transcript belongs to {labCustomer.customer.name}{labCustomer.customer.company ? ` at ${labCustomer.customer.company}` : ""}.</label><button className="primary-button" disabled={labBusy || !labIdentityConfirmed || labTranscript.trim().length < 20}>{labBusy ? "Analyzing and saving…" : "Analyze, save & remember"}</button></form>
                </>}
                {labLoading && <p className="loading-line" role="status">Loading customer history…</p>}{labNotice && <p className="feedback success" role="status">{labNotice}</p>}{labError && <p className="feedback error" role="alert">{labError}</p>}{labMemoryRetryId && <div className="feedback warning" role="alert"><strong>CRM conversation is saved; memory is pending.</strong><p>Retry Hindsight only; the conversation will not be recreated.</p><button className="secondary-button" onClick={() => void retryLabMemory()} disabled={labBusy}>{labBusy ? "Retrying…" : "Retry memory only"}</button></div>}
                {labCustomer && <section className="timeline-section"><div className="panel-heading"><div><p className="eyebrow">SELECTED CRM CUSTOMER</p><h2>{labCustomer.customer.name} history</h2></div></div><div className="timeline-list">{labCustomer.conversations.map((conversation) => <article className="timeline-item" key={conversation.id}><div className="timeline-dot"/><div className="timeline-card"><div className="timeline-meta"><strong>{conversation.subject || `${conversation.channel} conversation`}</strong><span>{displayDate(conversation.occurred_at)}</span></div>{conversation.summary && <p>{conversation.summary}</p>}{conversation.transcript && <details><summary>View saved transcript</summary><p>{conversation.transcript}</p></details>}</div></article>)}{!labCustomer.conversations.length && <p className="empty-state">No CRM conversations for this customer yet.</p>}</div></section>}
              </section>}
            {showSyntheticDemo && <section className="synthetic-demo-wrap"><p className="eyebrow">SYNTHETIC DATA ONLY</p><MemoryDemo /></section>}
          </>}

          <footer className="footer-note"><span className="status-dot"/> CRM data is scoped to the selected organization <span className="footer-divider">·</span> Hindsight stores contextual memory separately</footer>
        </div>
      </section>
    </main>
  );
}
