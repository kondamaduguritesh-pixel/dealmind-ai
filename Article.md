# I Built a Sales AI Agent That Remembers Customers with Hindsight

![DealMind AI revenue intelligence dashboard](images/dealmind-dashboard.jpg)

A sales conversation rarely contains the whole story. A customer mentions their budget during one meeting, raises an integration concern during another, and postpones a decision weeks later. If an AI assistant treats every interaction as a fresh request, important context disappears.

I built DealMind AI to address this problem: a sales intelligence workspace that combines structured CRM data with persistent agent memory using Hindsight. The interesting engineering challenge wasn't simply making an AI remember information. It was making sure it remembers the right customer's information, retrieves it at the right time, and can explain where its answers came from.

## What I built and how it works

DealMind AI helps sales teams manage customers, deals, and conversations while using AI to make customer history more useful.

The application has four main components:

- **Next.js:** Provides the frontend and customer workspace.
- **FastAPI:** Handles backend APIs, authentication, CRM operations, and AI workflows.
- **Supabase:** Stores structured CRM records and manages authentication and row-level security.
- **Hindsight:** Retains and recalls contextual information from customer conversations.

Groq is used for AI-powered conversation analysis and answer generation.

![DealMind AI system architecture showing Supabase, Groq, Hindsight retain/recall/reflect operations, evidence assembly, and the Next.js frontend](images/dealmind-architecture.png)

One architectural decision was particularly important: I didn't want the memory system to replace the CRM database.

Supabase remains the source of truth for structured business information, such as customer details, deal values, stages, dates, and conversation transcripts. Hindsight provides contextual memory that can be retained and recalled across interactions.

These systems have different responsibilities. A database is good at retrieving a known record. An agent memory system is useful when an assistant needs relevant context from previous interactions.

## The real engineering problem: customer memory isolation

Imagine a sales organization working with two customers:

Sarah Johnson from NovaTech Solutions. David Wilson from BluePeak Industries. Both customers have conversations with the same AI assistant. Sarah discusses a budget of $40,000, while David has different requirements and a different budget.

Now imagine the assistant retrieves Sarah's information while preparing David's meeting brief.

This isn't just an inaccurate response. It's a customer data isolation problem.

I needed a design where customer identity was explicit throughout the memory workflow. A customer ID alone wasn't enough because the same customer identifier must not accidentally create a shared memory namespace across different organizations.

For the authenticated CRM workflow, I derive the Hindsight bank identity from both the organization ID and customer ID.

The implementation follows this pattern:

```python
identity = f"{organization_id}|{customer_id}"
digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
bank_id = f"dealmind-crm-{digest}"
```

The result is a deterministic memory bank identifier.

The same organization/customer combination produces the same bank ID, which makes it possible to retrieve the customer's existing memory later. Different organization/customer combinations produce different identifiers.

This is an important distinction: Hindsight provides memory operations, but DealMind is responsible for deciding which customer memory a user is authorized to access.

## How a conversation becomes persistent memory

The next challenge was deciding when information should be saved.

In the authenticated CRM workflow, the conversation transcript is persisted in Supabase before Groq analysis is attempted.

This ordering matters.

Suppose the transcript is successfully saved, but the AI provider becomes unavailable. I don't want to lose the original conversation just because analysis failed.

The application can report that the CRM save succeeded even if analysis is unavailable. If Hindsight retention fails after the CRM write, a memory-only retry can attempt retention later without repeating the transcript analysis.

The general workflow looks like this:

**Sales conversation → FastAPI backend → Supabase: Save transcript → Groq: Analyze conversation → Hindsight: Retain context → Customer memory available**

This separation also makes failures easier to understand. A CRM save, AI analysis, and memory retention are separate operations, not one guaranteed atomic transaction.

## Recalling the right information for the next meeting

Saving a conversation is only half the problem. Memory becomes useful when the assistant can retrieve relevant information later.

Consider a customer who previously discussed:

A $40,000 budget. Integration requirements. An unresolved technical concern. A decision expected in the following month. When a salesperson prepares for the next meeting, DealMind can combine structured CRM evidence with relevant contextual memories recalled from Hindsight.

The application uses Hindsight's retain, recall, and reflect operations. Rather than pasting every historical transcript into every prompt, it can retrieve relevant context for the current question.

The backend also keeps the selected customer and organization scope explicit when assembling evidence.

A useful way to think about this is:

**Current customer question → Resolve authorized organization → Retrieve CRM records → Recall relevant Hindsight memories → Generate an evidence-grounded answer**

The result is a meeting brief that can help a salesperson understand what was discussed previously, what remains unresolved, and what should happen next.

![DealMind AI customer profile with customer history assistant](images/customer-profile.jpg)

## Making answers traceable instead of merely convincing

A fluent AI response isn't necessarily a reliable one.

For customer-history questions, I wanted answers to connect back to the information used to generate them.

The backend prepares evidence sources with identifiers for CRM conversations, deals, and recalled memories. The answer-generation step is instructed to distinguish facts, recommendations, and unknowns.

For a generated fact or recommendation, the system checks whether the supplied source exists and whether the evidence quote appears in that source.

The validation follows this pattern:

```python
source = evidence_by_id.get(item.source_id)

if source and item.evidence_quote in source["text"]:
    safe.append({
        "text": item.text,
        "source_id": item.source_id,
        "evidence_quote": item.evidence_quote,
    })
```

This is deliberately a modest validation rule.

It checks that the source belongs to the supplied evidence set and that the quoted text appears in the source. It does not prove that the model's interpretation logically follows from the quote, or that its recommendation is wise.

That limitation is important. A citation can point to real text and still be interpreted incorrectly.

![DealMind AI evidence-backed customer meeting brief](images/evidence-meeting-brief.jpg)

The interface can distinguish supported facts from recommendations and unknowns. When the available evidence doesn't support a claim, the system should leave it unknown instead of filling the gap with confident-sounding language.

## Testing customer boundaries

I also wanted to test what happens when identifiers that appear unique are reused.

One test retains two versions of a Sarah Johnson conversation at NovaTech Solutions using the same conversation ID. The first transcript contains a $40,000 budget, while the revised transcript contains $45,000.

The in-memory fake client models replacement under the same `(bank_id, document_id)` key and verifies that one document remains with the revised content.

A separate Sarah/David isolation fixture verifies that different customers receive different bank IDs and that their stored documents contain only their own customer information.

These tests are useful, but I don't treat them as proof of every live deployment behavior. Fake-client tests verify the identifiers and service behavior supplied to the client. They do not prove that a live Hindsight Cloud account performs every operation identically. That requires integration testing against the configured service.

This distinction is especially important when testing systems that handle information belonging to multiple customers.

## Five engineering lessons I learned

1. **Authorize before retrieving memory.** A customer ID supplied by a browser is a locator, not permission. Resolve the authenticated user's organization membership before accessing CRM records or customer memory.
2. **Keep structured data and contextual memory separate.** Supabase stores the business records. Hindsight helps the assistant retrieve useful context across interactions. Neither should silently replace the responsibilities of the other.
3. **Use stable identifiers for retries.** Stable conversation document IDs allow a retry to target the same logical memory record instead of creating a new one every time.
4. **Represent uncertainty explicitly.** Separate facts, recommendations, and unknowns. Missing evidence should not become a confident answer.
5. **Test tenant boundaries deliberately.** Reuse conversation identifiers across different customers in tests. Verify that bank identities and stored content remain separate.

## Difficult decisions and current limitations

There are trade-offs in this architecture.

Saving the transcript before Groq analysis creates a partial-success state. This is intentional because preserving the original conversation is more important than making every downstream operation succeed in one request.

Similarly, Hindsight retention can fail after the CRM write and analysis have succeeded. The retry mechanism handles this case, but operations across Supabase, Groq, and Hindsight are not one atomic transaction.

Evidence validation is not a complete fact-checking system. It checks source membership and quote inclusion, not semantic correctness.

The amount of CRM context sent to answer generation is also bounded. The implementation limits recent conversations, active deals, and transcript excerpts. Older records may not appear in a particular request, although memory recall can still surface relevant context.

Finally, the repository contains a separate unauthenticated synthetic demo memory workflow. It is useful for demonstrations, but it uses a configured demo organization and should only handle synthetic data. It is not a substitute for the authenticated multi-tenant CRM workflow.

These limitations are worth documenting because reliable AI systems need clear boundaries around what each component guarantees.

## Conclusion: remembering is not enough

Building DealMind AI changed how I think about agent memory.

The interesting problem isn't simply storing a conversation and retrieving it later. It's making customer identity explicit, keeping information isolated, retrieving useful context, and ensuring generated answers have a traceable connection to their sources.

Hindsight provides the memory operations that make persistent context possible. The application remains responsible for authorization, customer scope, structured records, and evidence validation.

For anyone building applications with persistent AI memory, I'd recommend exploring the Hindsight GitHub repository, reading the Hindsight documentation, and understanding how agent memory works.

The biggest lesson I took away is simple: an AI assistant that remembers everything isn't necessarily useful. An assistant that retrieves the right information, for the right customer, with evidence to support its answers is much closer to being genuinely useful.

- The Hindsight GitHub repository: [Hindsight GitHub repository](https://github.com/vectorize-io/hindsight)
- The documentation for Hindsight: [Hindsight documentation](https://hindsight.vectorize.io/)
- The agent memory page on Vectorize: [Vectorize agent memory](https://vectorize.io/what-is-agent-memory)

![DealMind AI customer history with recorded conversations and assistant](images/customer-history.jpg)
