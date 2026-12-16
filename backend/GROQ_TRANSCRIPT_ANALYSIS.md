# Groq transcript analysis service

The isolated provider adapter is `app.services.groq_transcript_analysis` and exposes
`analyze_transcript_with_groq(transcript)`. It returns the existing
`TranscriptAnalysisResponse` Pydantic schema and raises
`GroqTranscriptAnalysisError` when credentials are missing or the provider fails.

Evidence validation is fail-closed at the finding level: a finding is returned only
when at least one supporting quotation can be matched to the submitted transcript.
Whitespace-only formatting differences are reconciled, but words, case, and
punctuation must match. Unsupported findings are omitted individually so one bad
provider quotation does not discard otherwise valid analysis. If a suggested action
contains only unverifiable evidence, it is replaced with neutral discovery advice.

Configure the backend process environment (or `backend/.env`) with:

```env
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
```

Keep `GROQ_API_KEY` server-side. Install backend dependencies with
`pip install -r backend/requirements.txt`. The backend exposes this analysis at
`POST /api/v1/conversations/analyze`; the transcript is sent to Groq for analysis,
and returned evidence is checked against the submitted transcript before the API
responds. The synthetic UI calls this route directly.
