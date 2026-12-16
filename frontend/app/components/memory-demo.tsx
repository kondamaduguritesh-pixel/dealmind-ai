"use client";

import { useState } from "react";
import type { FormEvent } from "react";

type MemoryRecord = { type: string; text: string };
type BriefResult = {
  customer_name: string;
  company: string;
  brief: string;
  recalled_memories: MemoryRecord[];
  bank_id: string;
};
type EvidenceFinding = { text: string; evidence: string[]; certainty: "explicit" | "inferred" };
type TranscriptAnalysis = {
  summary: string;
  customer_needs: EvidenceFinding[];
  preferences: EvidenceFinding[];
  objections_and_risks: EvidenceFinding[];
  commitments: EvidenceFinding[];
  next_steps: EvidenceFinding[];
  suggested_action: { action: string; rationale: string; evidence: string[]; certainty: "explicit" | "inferred" };
};

const apiBase = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");

export function MemoryDemo() {
  const [customerName, setCustomerName] = useState("Alex Morgan");
  const [company, setCompany] = useState("TechNova");
  const [transcript, setTranscript] = useState(
    "Alex is interested in DealMind. The quoted package costs INR 75,000, but Alex's approved budget is INR 50,000. Price is the main objection. Alex needs finance approval and plans to decide next month. Next step: send a cost-benefit comparison and follow up next week.",
  );
  const [saving, setSaving] = useState(false);
  const [briefing, setBriefing] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [saved, setSaved] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [result, setResult] = useState<BriefResult | null>(null);
  const [analysis, setAnalysis] = useState<TranscriptAnalysis | null>(null);
  const [identityConfirmed, setIdentityConfirmed] = useState(false);

  async function retainConversation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!identityConfirmed) {
      setError("Confirm that this transcript belongs to the customer and company shown above.");
      return;
    }
    setSaving(true);
    setError("");
    setNotice("");
    setResult(null);
    setSaved(false);
    try {
      const response = await fetch(`${apiBase}/api/v1/demo/conversations`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ customer_name: customerName, company, transcript }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || "Could not save the conversation.");
      setSaved(true);
      setNotice("Conversation retained in Hindsight. You can now ask for a meeting brief.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not reach the DealMind API.");
    } finally {
      setSaving(false);
    }
  }

  async function analyzeTranscript() {
    setAnalyzing(true);
    setError("");
    setAnalysis(null);
    try {
      const response = await fetch(`${apiBase}/api/v1/conversations/analyze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ transcript }),
      });
      const payload = await response.json();
      if (!response.ok) {
        const detail = typeof payload.detail === "string" ? payload.detail : "Could not analyze the transcript.";
        throw new Error(detail);
      }
      setAnalysis(payload as TranscriptAnalysis);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not reach the DealMind API.");
    } finally {
      setAnalyzing(false);
    }
  }

  async function createBrief() {
    if (!identityConfirmed) {
      setError("Confirm the customer and company before recalling their Hindsight memories.");
      return;
    }
    setBriefing(true);
    setError("");
    setNotice("");
    try {
      const response = await fetch(`${apiBase}/api/v1/demo/meeting-brief`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          customer_name: customerName,
          company,
          question: "Prepare me for my next meeting. What should I know and discuss?",
        }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || "Could not create the meeting brief.");
      setResult(payload as BriefResult);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not reach the DealMind API.");
    } finally {
      setBriefing(false);
    }
  }

  return (
    <section className="memory-demo panel" id="memory-demo" aria-labelledby="memory-demo-title">
      <div className="panel-heading memory-demo-heading">
        <div>
          <p className="eyebrow">HINDSIGHT MEMORY</p>
          <h2 id="memory-demo-title">Turn a conversation into a smarter next step</h2>
          <p>Save a customer interaction, then see what DealMind remembers before the next meeting.</p>
        </div>
        <span className="memory-step-badge">RETAIN → RECALL → REFLECT</span>
      </div>

      <form onSubmit={retainConversation} className="memory-form">
        <div className="memory-fields">
          <label>Customer name<input value={customerName} onChange={(event) => { setCustomerName(event.target.value); setIdentityConfirmed(false); }} maxLength={120} required /></label>
          <label>Company<input value={company} onChange={(event) => { setCompany(event.target.value); setIdentityConfirmed(false); }} maxLength={160} required /></label>
        </div>
        <label>Conversation transcript<textarea value={transcript} onChange={(event) => { setTranscript(event.target.value); setIdentityConfirmed(false); }} minLength={20} maxLength={30000} rows={5} required /></label>
        <p className="demo-data-note">The customer and company above determine which memory bank is used. DealMind does not change that identity based on transcript text.</p>
        <label className="identity-confirm"><input type="checkbox" checked={identityConfirmed} onChange={(event) => setIdentityConfirmed(event.target.checked)} required /> I confirmed this transcript is for {customerName || "the selected customer"}{company ? ` at ${company}` : ""}.</label>
        <p className="demo-data-note">Demo workspace: use synthetic customer details and conversations.</p>
        <div className="memory-actions">
          <button className="secondary-button" type="button" onClick={analyzeTranscript} disabled={saving || briefing || analyzing || transcript.trim().length < 20}>{analyzing ? "Analyzing with Groq…" : "Analyze transcript"}</button>
          <button className="secondary-button" type="submit" disabled={saving || briefing || analyzing}>{saving ? "Saving to Hindsight…" : "1. Remember conversation"}</button>
          <button className="primary-button" type="button" onClick={createBrief} disabled={saving || briefing || analyzing}>{briefing ? "Preparing brief…" : "2. Prepare next meeting"}</button>
        </div>
      </form>

      {notice && <p className="feedback success" role="status">{notice}</p>}
      {error && <p className="feedback error" role="alert">{error}</p>}

      {analysis && (
        <section className="analysis-result" aria-live="polite" aria-labelledby="analysis-title">
          <p className="eyebrow">GROQ TRANSCRIPT ANALYSIS</p>
          <h3 id="analysis-title">Analysis</h3>
          <p className="analysis-summary">{analysis.summary}</p>
          {([
            ["Customer needs", analysis.customer_needs],
            ["Preferences", analysis.preferences],
            ["Objections and risks", analysis.objections_and_risks],
            ["Commitments", analysis.commitments],
            ["Next steps", analysis.next_steps],
          ] as [string, EvidenceFinding[]][]).map(([heading, findings]) => (
            <div className="analysis-category" key={heading}>
              <h4>{heading}</h4>
              {findings.length ? findings.map((finding, index) => (
                <article className="analysis-finding" key={`${heading}-${index}`}>
                  <p>{finding.text} <span className="certainty-label">{finding.certainty}</span></p>
                  {finding.evidence.map((quote, quoteIndex) => <blockquote key={`${index}-${quoteIndex}`}>{quote}</blockquote>)}
                </article>
              )) : <p className="analysis-empty">No supported findings.</p>}
            </div>
          ))}
          <div className="analysis-category suggested-action">
            <h4>Suggested action</h4>
            <p>{analysis.suggested_action.action} <span className="certainty-label">{analysis.suggested_action.certainty}</span></p>
            <p className="analysis-empty">{analysis.suggested_action.rationale}</p>
            {analysis.suggested_action.evidence.map((quote, index) => <blockquote key={index}>{quote}</blockquote>)}
          </div>
        </section>
      )}

      {result && (
        <div className="brief-result" aria-live="polite">
          <div className="brief-title-row"><div><p className="eyebrow">MEETING PREP · {result.company}</p><h3>{result.customer_name}</h3></div><span className="bank-label">Memory bank: {result.bank_id}</span></div>
          <div className="brief-copy">{result.brief.split("\n").filter(Boolean).map((line, index) => <p key={`${index}-${line}`}>{line.replace(/^#{1,4}\s|\*\*/g, "").replace(/^\*\s+/, "• ")}</p>)}</div>
          <div className="evidence-block"><h4>Memories used</h4><ul>{result.recalled_memories.map((memory, index) => <li key={`${memory.type}-${index}`}><span>{memory.type}</span>{memory.text}</li>)}</ul></div>
        </div>
      )}

      {saved && !result && <div className="memory-success-card"><span className="status-dot" /> Hindsight retained this interaction. The memory is ready to inform a future brief.</div>}
    </section>
  );
}
