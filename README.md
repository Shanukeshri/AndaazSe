# 🍲 Andaaz Se — *Translating "Thoda Sa" for the Next Generation*

> *"Dadi, how much elaichi should I add?"*  
> *"Arey, bas thoda sa! Andaaz se!"*

If you have ever called home from a tiny apartment kitchen, phone propped against a spice jar, trying to decode what *"thoda sa"*, *"ek chutki"*, or *"jab tak rang golden na ho jaaye"* actually means—**Andaaz Se** was built for you.

**Andaaz Se** (*"by feel / intuition"*) transforms unscripted family cooking videos and voice notes into **clear, beginner-friendly, structured recipes**, while keeping every bit of Hinglish warmth, kitchen wisdom, and family personality intact.

---

## 🧠 Why We Built It (The Psychology of Home Cooking)

Experienced home cooks—Dadi, Nani, Mom, Chacha—suffer from the **Curse of Knowledge** in the best possible way. After making *Gajar ka Halwa* fifty winters in a row, measurements aren't numbers anymore; they live in muscle memory, the sound of sizzling ghee, and the colour of carrots softening in a kadhai.

For a first-time cook, though, that intuition creates **cognitive overload**:
- **Vague quantities cause decision paralysis:** *"Add salt to taste"* is terrifying when you don't know if *"taste"* means a pinch or a tablespoon.
- **Blind timers lie:** *"Roast for 5 minutes"* fails because your hostel induction stove is not Dadi's heavy cast-iron kadhai on a gas burner.
- **Clinical recipe apps erase the story:** Turning Dadi's voice into a sterile spreadsheet strips away why the dish mattered in the first place.

Andaaz Se bridges that gap using three psychological principles:
1. **Concrete Anchors Without Losing Soul:** Every ingredient gets a single concrete number—exact if spoken or entered, or honestly marked `approx.` (e.g., `approx. 2 tbsp`)—while preserving Dadi's original phrase (*"Thoda sa ghee daal do"*) right beside it.
2. **Sensory Stopping Cues ("Perfect Moment"):** Instead of relying on arbitrary clocks, every step highlights **what to look, smell, or watch for** (*"ghee beginning to separate"*, *"carrots softened and mixture thickened"*).
3. **Calm, Familiar Aesthetics:** An illustrated winter kitchen, a simmering copper handi pot, and a parchment-style recipe card make cooking feel like opening a beloved family cookbook—not debugging a dashboard.

---

## ✨ Key Features

- **🍲 Illustrated Kitchen & Handi Pot Dropzone:** Sign in to a cozy storybook kitchen. Click **Record** to capture live cooking in the browser, or **Upload / Drag-and-Drop** any video (`.mp4`, `.webm`, `.mov`, `.m4v`, `.mkv`) or audio file (`.mp3`, `.wav`, `.m4a`, `.aac`, `.ogg`, `.flac`) straight onto the copper handi pot.
- **🎙️ Smart Audio-Only Fast Path:** Have an old WhatsApp voice note from Mom? Audio-only uploads automatically skip frame extraction and visual analysis, jumping straight from Hinglish transcription to recipe synthesis.
- **🚫 Zero Tedious Questionnaires:** No 15-question forms before you get your recipe. Andaaz Se combines spoken cues, visual hand/spoon/katori gestures, and standard culinary ratios to fill in the blanks automatically.
- **📜 Beginner-Friendly Parchment Recipe Card:**
  - **Cooking State Progression** (*Prep → Roast → Simmer → Serve*) so you always know what comes next.
  - **Ingredients** with source tags (`Spoken`, `Visual`, `Inferred`) and transparent uncertainty notes.
  - **Numbered Steps** with **"Perfect Moment (When to Stop)"** visual cues and clickable **video timestamps** to jump straight to that moment.
  - **Dadi's Tips & Quotes** preserved verbatim.
  - **Inline Edit, Save & One-Click Copy** to clipboard.
- **☁️ Async Saving & Resilience:** You don't have to stare at a loading bar. Recipes save automatically to your **Previous Recipes** cookbook, interrupted browser recordings are cached in **IndexedDB** for one-tap retry, and the backend automatically retries transient failures.

---

## 🔍 How the AI Pipeline Works (Without Burning Money on Every Frame)

Analysing every single frame of a 4-minute cooking video is slow, expensive, and mostly redundant (nobody needs 3,000 frames of carrots sitting in milk). Instead, Andaaz Se uses **Transcript-First Frame Selection**:

1. **Audio First (`FFmpeg` + `Gemini`):** Extracts a 16kHz mono WAV track and transcribes it verbatim while preserving natural Romanised Hinglish phrases (*"ek chutki namak"*, *"achhe se bhuno"*) with timestamps.
2. **Transcript Anchor Detection:** Scans the transcript for English & Hinglish cooking keywords (`daalo`, `bhuno`, `pakao`, `stir`, `pour`, `thoda`, `katori`, `ghee`, `gaadha`, `golden`, `simmer`, etc.) and schedules a **4-frame burst** around each action: **`-2.0s`, `+0.5s`, `+3.0s`, `+6.0s`** (plus a sparse 15s baseline so silent actions aren't missed).
3. **OpenCV Deduplication:** Extracts only those candidate frames via fast FFmpeg timestamp seeking, resizes to `768px` max width, drops near-identical frames using 64×64 grayscale Mean Absolute Difference (`MAD < 4.5`), and caps at **32 frames** sent in **batches of 8** to Gemini.
4. **Asymmetric Alignment (`-3.0s` to `+8.0s`):** Cooks often say *"ab ghee daal do"* right before, during, or after pouring. Python deterministically aligns speech segments with visual observations (utensils, hand gestures, spoon/bowl scale, colour/texture changes).
5. **Bounded Recipe Agent (`Strands Agents SDK` + `Pydantic`):** One focused Strands Agent synthesises all evidence using a strict **Quantity Estimation Hierarchy**:
   1. **Exact** quantities from user context or spoken words.
   2. **Visual estimates** from gestures, spoon/katori size, and pour duration.
   3. **Standard culinary proportions** scaled to servings for anything unshown/unmeasured (honestly marked `approx.`).

---

## 🏗️ Architecture & AWS Security

Andaaz Se is built to run cleanly on free/low-cost tiers with **zero permanent AWS credentials** on the application server:

- **Frontend (`frontend/`):** React + TypeScript + Vite PWA hosted on **Cloudflare**. Records live video/audio via `MediaDevices` + `MediaRecorder` (with Screen Wake Lock and IndexedDB retry persistence) and uploads media directly to S3.
- **AWS Storage & Broker (`lambda/`):**
  - **Amazon S3 (`ap-south-1`):** Private bucket storing original recordings, extracted audio/frames, job `status.json` / `heartbeat.json` / `consent.json`, transcripts, visual observations, aligned events, immutable `recipe.ai.json`, user-edited `recipe.final.json`, and per-user `cookbook.json`.
  - **AWS Lambda:** Handles S3 `ObjectCreated` triggers (using S3 conditional-write `If-None-Match: *` idempotency locks so duplicate events never double-run a job) and exposes an **HMAC-SHA256-authenticated Function URL** (with timestamp + nonce replay protection) to issue short-lived pre-signed S3 `POST`/`GET`/`PUT` URLs.
- **Backend (`backend/`):** Python + FastAPI hosted on **Render** (`asyncio.Semaphore(1)` to stay comfortably within 512 MB RAM), orchestrating FFmpeg, OpenCV, Gemini, and the **Strands Agents SDK** recipe agent.

---

## 🛠️ Local Development

### 1. Lambda Tests
```bash
cd lambda
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

### 2. Backend Setup & Strands Compatibility Smoke Test
```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp ../ANDAAZ_SE.env.example .env
# Fill in GEMINI_API_KEYS and AWS/Lambda variables in .env

# Verify Strands + Gemini structured output compatibility:
python scripts/smoke_test_strands_gemini.py

# Run backend tests:
pytest

# Start FastAPI locally:
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend Setup
```bash
cd frontend
npm install
# Optional: create .env.local with VITE_API_BASE_URL=http://localhost:8000
npm run dev
```

---

## 🔒 Guardrails & Honest Design
- **Explicit Consent:** Uploads and AI processing require explicit consent recorded in `jobs/{session_id}/consent.json`.
- **Immutable AI Output:** The original AI-generated recipe is preserved in `recipe.ai.json`; manual edits are saved separately in `recipe.final.json`.
- **No Silent Quota Bypass:** Gemini keys are pinned per job and never rotated on HTTP 429 to circumvent project limits.

---

*Because recipes aren't just ingredients and measurements—they're memories, little hand gestures, and stories. **Andaaz Se** makes sure that when someone says **"thoda sa,"** the next generation doesn't have to guess quite so much.* 💛
