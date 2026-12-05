# WARDIQ Studio

Web application and project dashboard for **WARDIQ**, integrated into the team repository under `studio/`. Features private user accounts, Argon2id + HttpOnly session authentication, CSRF protection, private photo access, isolated temporary demo sessions, saved outfits, a read-only Admin Dashboard with account lifecycle auditing, and direct wiring into WARDIQ's M2/M3/M4 pipeline modules through `WardiqPipelineAdapter`.

- **Frontend:** React 19 + TypeScript + Vite (`http://127.0.0.1:5173`)
- **Backend:** FastAPI + SQLite (`http://127.0.0.1:8000`)
- **Storage:** Configurable local directory (`studio/backend/data/uploads/`, gitignored, behind `PhotoStorage` protocol ready for Azure Blob Storage)
- **Sample upload photos:** `studio/demo_upload_samples/`

---

## 1. Setup & Migration (from repository root)

Use your normal Python interpreter (Python 3.12+, preferably 3.13 (the Docker runtime)). On Windows PowerShell systems where `npm.ps1` is blocked by execution policy, use `npm.cmd`.

```powershell
# 1. Install the repository's WARDIQ package from the repository root
python -m pip install -e ".[data,color,ml]"

# 2. Install pinned Studio backend & security dependencies
python -m pip install -r studio/backend/requirements.txt

# 3. Install pinned Studio frontend dependencies
Set-Location studio/frontend
npm.cmd ci
Set-Location ../..

# 4. Copy example environment file (optional for local defaults)
Copy-Item studio/.env.example studio/.env

# 5. Apply versioned SQLite migrations (v1 -> v3)
$env:PYTHONPATH = (Resolve-Path src).Path
Set-Location studio/backend
python -m app.cli migrate
Set-Location ../..
```

---

## 2. One-Command Local Startup (Dev Mode)

`studio/start-dev.ps1` puts `<repo>/src` first on `PYTHONPATH`, checks dependencies and ports `8000`/`5173`, runs pending migrations, starts FastAPI and waits for `/api/health`, then starts Vite and cleans up only its own child processes on exit:

```powershell
powershell -ExecutionPolicy Bypass -File studio/start-dev.ps1
```

Or launch manually in two terminals from the repository root:

```powershell
# Terminal 1 (Backend)
$env:PYTHONPATH = (Resolve-Path src).Path
Set-Location studio/backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 (Frontend)
Set-Location studio/frontend
npm.cmd run dev
```

Open **http://127.0.0.1:5173** in your browser.

---

## 2A. Isolated Production-Build Local Demo (Single Address: `http://127.0.0.1:8000`)

To serve the compiled React frontend and FastAPI backend from one localhost address using isolated temporary storage (never touching your local SQLite database or private photos), run from the repository root:

```powershell
# 1. Build the frontend bundle
Set-Location studio/frontend
npm.cmd ci
npm.cmd run build
Set-Location ../..

# 2. Point FastAPI to the built frontend and an isolated temporary DB + upload directory
$demoRoot = Join-Path $env:TEMP "wardiq-studio-demo"
$env:PYTHONPATH = (Resolve-Path src).Path
$env:WARDIQ_STUDIO_DB_PATH = Join-Path $demoRoot "studio.db"
$env:WARDIQ_STUDIO_STORAGE_DIR = Join-Path $demoRoot "uploads"
$env:WARDIQ_STUDIO_FRONTEND_DIST = (Resolve-Path studio/frontend/dist).Path

# 3. Start FastAPI from studio/backend
Set-Location studio/backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** in your browser.

---

## 2B. Run with Docker (Single Local Address: `http://127.0.0.1:8000`)

`studio/Dockerfile`, `studio/Dockerfile.dockerignore`, and `studio/compose.yaml` build directly from the repository checkout (`context: ..`, `dockerfile: studio/Dockerfile`) and serve both the built SPA and FastAPI at **http://127.0.0.1:8000**. SQLite (`/data/db`), uploaded photos (`/data/uploads`), and the CLIP cache (`/data/hf_cache`) stay in persistent Docker volumes outside the image.

```powershell
Set-Location studio
docker compose up --build -d
docker compose ps
```

For provisional trained compatibility in Docker, mount the trusted checkpoint read-only. From the Studio directory:

```powershell
$env:WARDIQ_M3_LR_HOST_FILE = (Resolve-Path '../artifacts/m3/development_experiments/hayat_logistic_regression_v1/logistic_regression.joblib').Path
docker compose -f compose.yaml -f compose.models.yaml up --build -d
```

Verify the checkpoint hash before use. The archived checkpoint verified for this project has SHA-256 `1828c0b67cee92ec3c378a11772d6a3b3899648898d495292e5b257fed59c5a4`.

Migrations run automatically on startup via `studio/docker-entrypoint.sh`. Create the first admin inside Docker:

```powershell
docker compose exec -it studio python -m app.cli create-admin --email admin@wardiq.local --name "Project Admin"
```

---

## 3. Reproducible Prepared-Wardrobe Fixture Replay

Run an isolated end-to-end replay through FastAPI (`POST /api/wardrobe/items`, `GET /api/recommendations`, `POST /api/feedback`, `GET /api/recommendations`) using a temporary SQLite DB and uploads directory (never touching local data):

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
Set-Location studio/backend
python -m app.replay_fixture
```

Fixture file: `studio/backend/tests/fixtures/prepared_wardrobe_v1.json`.

---

## 4. Admin & Operational CLI Commands

Registration in the web UI always creates a standard `user` account. Admin creation and local password resets run strictly through the backend CLI from `studio/backend` (add `--db-path <path>` or set `WARDIQ_STUDIO_DB_PATH` / `WARDIQ_STUDIO_STORAGE_DIR` to target a non-default database):

```powershell
Set-Location studio/backend
python -m app.cli create-admin --email admin@wardiq.local --name "Project Admin"
python -m app.cli create-admin --email existing@example.com --promote
python -m app.cli reset-password --email user@example.com
python -m app.cli cleanup-demos
python -m app.cli backup --output ../backups/manual-backup
python -m app.cli restore --source ../backups/manual-backup --confirm
```

---

## 5. WARDIQ ML Pipeline Integration & Artifact Status

All ML calls are centralized in `studio/backend/app/pipeline_adapter.py` (`WardiqPipelineAdapter`):

- **Connected to WARDIQ repository code:**
  - `wardiq.clothing.color_extraction.extract_palette` (`wardiq.color.v1`, default `ColorConfig`)
  - `wardiq.representation.clip_embeddings` (`openai/clip-vit-base-patch32@3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`, L2-normalized 512-d embeddings + zero-shot garment presence screening)
  - `wardiq.compatibility.candidate_generator` (`configs/m3/candidate_generation_v1.json`)
  - `wardiq.compatibility.pair_features.PairFeatureBuilder` (`configs/m3/pair_features_v1.json`, 1,214 features)
  - `wardiq.compatibility.rule_baseline.score_pair_features` (default pairwise scorer when CLIP embeddings are present and no local M3 LR joblib is mounted)
  - `wardiq.compatibility.ocs.score_outfit` (`wardiq.ocs.v1`)
  - `wardiq.personalization.preferences.Preferences` (`wardiq.feedback.v2`, returns explicit `null` when no feedback exists)
  - `wardiq.personalization.context.ContextScorer` (`configs/m4/context_scoring_v1.json`, returns explicit `null` when garments carry no explicit context tags)
  - `wardiq.personalization.rerank.rerank` (`configs/m4/rerank_v1.json`, excludes missing preference/context and renormalizes weights without imputation)
  - `wardiq.personalization.gap_analysis.analyze_wardrobe_gaps` + `wardiq.personalization.wus_integration.score_gap_candidates` (`configs/m4/wus.json`)
- **Provisional verified M3 Logistic Regression (optional local artifact):**
  - Enabled automatically for items satisfying the verified 1,214-feature contract when `artifacts/m3/development_experiments/hayat_logistic_regression_v1/logistic_regression.joblib` (or `WARDIQ_M3_LR_MODEL_PATH`) is present outside Git. Labeled explicitly as provisional pending calibration and team acceptance.
- **Demo fallback:**
  - Deterministic LAB color harmony + WARDIQ category rules are used **only** for legacy/unembedded items lacking a verified 512-d CLIP embedding, and are clearly labeled in API responses and Project Status.
- **Garment screening & uncertain classification limitations:**
  - Upload preview (`/api/uploads/inspect`) and final save (`POST /api/wardrobe/items`) enforce the same zero-shot CLIP check (`openai/clip-vit-base-patch32@3d74acf9...`): `< 0.35` confidence is rejected (`"No garment detected. Upload a clear photo of one clothing item."`), `0.35–0.72` is marked **uncertain** (requesting a clearer photo rather than silently accepting), and `>= 0.72` is accepted with required manual category confirmation.
  - Known limitations: cluttered backgrounds, tightly folded or cropped garments, dark/low-contrast lighting, or multiple garments in one frame can trigger uncertain classifications. Screening is intentionally not weakened to force borderline photos through.
- **Waiting on team artifacts:**
  - Approved non-smoke M2 ResNet-50 category checkpoint (`WARDIQ_CATEGORY_CHECKPOINT`; manual category confirmation remains active).
  - Trained M2 Fashionpedia 35-attribute predictor (masked as unobserved in `pair_features_v1`).

---

## 6. Verification Commands

Run from the repository root (run Playwright suites sequentially so they do not overwrite each other's `test-results/`):

```powershell
# 1. Focused Studio backend tests (auth, CSRF, ownership, admin, upload validation, garment check, M3/M4/WUS)
$env:PYTHONPATH = (Resolve-Path src).Path
Set-Location studio/backend
python -m pytest -v tests/test_api.py
Set-Location ../..

# 2. Focused core WARDIQ ML tests & repository quality checks
python -m pytest -q tests/test_candidate_generator.py tests/test_ocs.py tests/test_preferences.py tests/test_context_scoring.py tests/test_rerank.py tests/test_gap_analysis.py tests/test_wus.py tests/test_wus_integration.py
python -m ruff check src tests
python -m mypy src/wardiq

# 3. Frontend TypeScript check & production build
Set-Location studio/frontend
npm.cmd ci
npm.cmd run build

# 4. Playwright deterministic UI E2E tests (mocked APIs — UI/a11y/race checks only, NOT model validation)
npm.cmd run test:e2e:mocked

# 5. Playwright real-ML full-stack E2E tests (requires pinned CLIP model cache/download; uses isolated temp DB/uploads)
npm.cmd run test:e2e:real-ml

# Or run both Playwright projects sequentially in one command:
npm.cmd run test:e2e
```

> **Browser note:** On Windows hosts without a downloaded Playwright Chromium binary, `playwright.config.ts` automatically uses Microsoft Edge (`msedge`) if installed. To override explicitly, set `PLAYWRIGHT_CHANNEL=msedge`, `PLAYWRIGHT_CHANNEL=chrome`, or `PLAYWRIGHT_CHANNEL=chromium` (after `npx playwright install chromium`).

---

## 7. Short Live Demonstration Checklist (5 Minutes)

1. Start Studio via `powershell -ExecutionPolicy Bypass -File studio/start-dev.ps1` (or the isolated single-port command in Section 2A) and confirm `http://127.0.0.1:8000/api/health` returns `{"status":"ok","schema_version":3}`.
2. Open the app and launch an isolated **Try demo** profile (**Nadia** 12 items / missing outerwear, **Tariq** 12 items / missing bag + preloaded feedback, or **Layla** 13 items / 3 dresses + missing bottom) — point out that edits stay isolated from other visitors and registered accounts.
3. Show **Recommendations**: toggle between **Model rank (WARDIQ M3/M4)** and **More variety (Studio display)** (pointing out preserved `Model rank #N` badges and repeated-garment callouts), select 2 looks and click **Compare side by side**, and click **Like** / **Dislike** to demonstrate live reranking with explicit `— No evidence` for missing signals.
4. Click **Upload photo** (or the Wardrobe Gap CTA): use the **Sample-garment gallery** (e.g., *Tailored Wide-Leg Trousers* for Layla's Bottom gap — full provenance in `studio/ASSET_SOURCES.md`), watching it pass the normal server-side CLIP check and manual **Category** confirmation to unlock new outfits live.
5. Click **Present** in the header to walk through the 5-step guided **Presentation Mode**, then press `Esc` / **Exit presentation** to return to the app.
6. Open **Pipeline** (`GET /api/status`) to show honest status labels separating trained (provisional), rule-based, manual confirmation, demo fallback, and awaiting-artifact items.
7. Optionally sign in through the normal login page with an administrator account promoted via `python -m app.cli create-admin` to show read-only inspection and the **Audit Log**, and use **Reset demo** (with confirmation) between runs.
