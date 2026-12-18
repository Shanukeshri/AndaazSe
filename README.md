# Andaaz Se — Family Cooking Memory Prototype

Andaaz Se converts natural family cooking recordings (e.g., Dadi preparing a dish with Hinglish instructions) into a beginner-friendly, structured recipe while preserving spoken instructions, visual cooking cues, gestures/actions, timing, tips, and honest uncertainty.

## Architecture Overview

- **Frontend (`frontend/`)**: React + TypeScript + Vite PWA hosted on **Cloudflare Pages**. Records synchronized video/audio via `MediaDevices` + `MediaRecorder` (with Screen Wake Lock and IndexedDB retry persistence) and uploads directly to S3 via pre-signed POST.
- **AWS Storage & Broker (`lambda/`)**:
  - **Amazon S3**: Private bucket storing original recordings, extracted audio/frames, job status/heartbeat/consent JSON, transcripts, visual observations, cooking events, immutable `recipe.ai.json`, and user-edited `recipe.final.json`.
  - **AWS Lambda**: Single function handling S3 `ObjectCreated` triggers (with S3 conditional-write idempotency locks `If-None-Match: *`) and a timestamped-HMAC-protected Function URL for short-lived pre-signed POST/GET/PUT URLs and controlled job re-dispatch.
- **Hosted Backend (`backend/`)**: Python + FastAPI hosted on **Render Free Web Service** (512 MB RAM, ephemeral disk, no permanent AWS access keys).
  - Extracts audio first with **FFmpeg**, transcribes with **Gemini Transcribe 1** (`gemini-transcribe-1`), then extracts transcript-anchored frame bursts + sparse baseline frames using FFmpeg timestamp seeking and **OpenCV** deduplication.
  - Analyses frame batches with **Gemini 4 Hydrogen** (`gemini-4-hydrogen`), deterministically aligns speech & visual actions in Python, and runs **one bounded Strands Agent** (Google Gemini provider) to produce Pydantic-validated recipes.

## Local Development

### 1. Lambda Tests
```bash
cd lambda
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

### 2. Backend Setup & Compatibility Smoke Test
```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp ../ANDAAZ_SE.env.example .env
# Fill in GEMINI_API_KEYS and other variables in .env

# Mandatory Strands + Gemini provider compatibility smoke test:
python scripts/smoke_test_strands_gemini.py

# Run backend tests:
pytest

# Run FastAPI locally:
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend Setup
```bash
cd frontend
npm install
# Create .env.local with VITE_API_BASE_URL=http://localhost:8000
npm run dev
```

## Security & Free-Tier Guardrails

- **No permanent AWS keys on Render**: Render calls the HMAC-protected Lambda Function URL for short-lived pre-signed URLs.
- **Job-pinned Gemini keys**: Keys are grouped by `GEMINI_KEY_PROJECT_IDS`, pinned per job, and never rotated on HTTP 429 to bypass quota.
- **Explicit Consent**: Recording upload and external AI processing require explicit consent stored in `jobs/{session_id}/consent.json`.
- **Immutable AI Output**: AI output is saved in `recipes/{recipe_id}/recipe.ai.json`; user clarifications/edits are saved separately in `recipes/{recipe_id}/recipe.final.json`.
- **Saved Demo Fallback**: A clearly labelled saved demo recipe is available if live processing is unavailable and is never presented as live AI output.
