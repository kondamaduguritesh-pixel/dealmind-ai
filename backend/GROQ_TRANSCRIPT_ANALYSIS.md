# Groq transcript analysis service

The isolated provider adapter is `app.services.groq_transcript_analysis` and exposes
`analyze_transcript_with_groq(transcript)`. It returns the existing
`TranscriptAnalysisResponse` Pydantic schema and raises
`GroqTranscriptAnalysisError` when credentials are missing, Groq fails, or any
finding contains unsupported evidence. Every finding in needs, preferences,
objections/risks, commitments, and next steps is checked against the original
transcript for exact quote inclusion.

Configure the backend process environment (or `backend/.env`) with:

```env
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
```

Keep `GROQ_API_KEY` server-side. Install backend dependencies with
`pip install -r backend/requirements.txt`. The backend exposes this analysis at
`POST /api/v1/conversations/analyze`; the transcript is sent to Groq for
analysis, and every returned evidence quote is checked against the submitted
transcript before the API responds. The synthetic UI calls this route directly.
