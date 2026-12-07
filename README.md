# MediSync AI

**Predict Shortages. Prevent Waste. Connect Healthcare.**

MediSync AI is a hackathon demonstration of medicine supply intelligence across fictional healthcare facilities. It identifies stockout risk, estimates unused near-expiry stock, compares donor surplus with recipient need, and creates procurement and transfer proposals for human review.

> All facilities, stock, suppliers, and consumption records in this application are simulated. The prototype is not connected to hospitals, contains no patient records, does not move physical medicine, and is not clinical decision-support software.

## The Problem

A medicine can be scarce at one facility while another facility has stock it may not use before expiry. Manual inventory checks can miss early shortages, over-order supplies, or leave surplus disconnected from nearby demand.

## Proposed Solution

MediSync AI keeps batch-level inventory and consumption history in a local SQLite database. Deterministic calculation engines estimate demand and expiry risk, then evaluate whether a transfer can protect a receiving facility without taking a donor below its safety stock. A procurement proposal remains separate from an approved order. The optional Gemini integration explains calculated results; it does not make the calculations.

## Features

- Executive dashboard with database-derived facility, stock, shortage, expiry, and transfer metrics.
- Fictional facility management and searchable batch-level medicine inventory.
- FEFO consumption recording and validation against available, unexpired batches.
- 60-day moving-average stockout baseline with reorder point, stockout date, and risk band.
- Batch expiry windows and a projected unused quantity estimate.
- Redistribution recommendations constrained by donor safety stock, recipient need, batch expiry, transport time, distance, capacity, and approved commitments.
- Transfer workflow: Recommended, Pending Approval, Approved, Rejected, and Completed. Stock is adjusted only on completion.
- Procurement planning that counts approved incoming transfers and ordered/approved supply records, and displays candidate redistribution separately until approved.
- Gemini explanation when configured, with a local rule-based fallback when it is not.
- Current-data CSV exports and a demo-data reset control.

## Technology

Python 3.11+ locally (Python 3.12 on Community Cloud), Streamlit, Pandas, NumPy, Plotly, SQLite, SQLAlchemy, python-dotenv, and Google Gen AI Python SDK. Pytest and scikit-learn are development dependencies; the current forecasting baseline does not import or train a scikit-learn model.

## Architecture

```mermaid
flowchart TD
    UI[Streamlit pages] --> Services[Application services]
    Services --> Engines[Forecasting, expiry, redistribution, procurement]
    Services --> DB[(SQLite via SQLAlchemy)]
    Seed[Deterministic simulated data] --> DB
    Services --> AI[Gemini explanation or local fallback]
    Services --> Reports[CSV reports]
```

Business calculations are in `core/`; database tables and connection setup are in `database/`; UI-to-business workflows are in `services/`; and Streamlit page renderers are in `pages/`. Tests use temporary in-memory SQLite databases and pure calculation inputs.

## Database Design

The schema includes facilities, medicines, suppliers, facility medicine policies, inventory batches, daily consumption history, transfer proposals, procurement records, alerts, and decision history. Inventory is stored by batch so expiry and FEFO rules are evaluated at the correct level. The local demo database is created on first launch and is not reset on later launches. The Settings page offers an explicit reset action.

## Decision Engines

### Stockout baseline

Average daily demand is the sum of daily recorded consumption divided by the full 60-day window. Missing-use days count as zero. Estimated days to stockout is usable unexpired stock divided by average demand. The reorder point is average demand multiplied by supplier lead time, plus configured safety stock. Zero demand is handled as an unavailable stockout date, not as a divide-by-zero result.

This project uses a moving-average baseline. It does not train a supervised model or claim validated predictive accuracy. The dataset is synthetic and designed for a stable demo; 90 days of generated history are not evidence of real-world forecasting performance. Scikit-learn is included for future time-aware model experiments.

### Expiry analysis

Batches are ordered FEFO. For each expiry horizon, the engine estimates how much demand can consume from earlier-expiring batches first, then reports remaining units as projected expiry exposure. This is a planning estimate, not a guarantee of actual consumption. Expired batches are excluded from usable inventory and transfer eligibility.

### Redistribution

The engine calculates donor surplus after expected demand during supplier lead time, safety stock, and approved outgoing commitments. Recipient requirement covers lead-time demand plus safety stock, less usable stock and approved incoming transfers. The proposal is bounded by the donor surplus, recipient requirement, eligible batch quantity, available receiving storage, transport capacity, and the quantity that can reasonably be consumed before expiry. Great-circle distance and a simulated average travel speed estimate transit time. A human must approve a proposal; recorded inventory changes only when it is explicitly marked completed.

### Procurement

The procurement engine projects usable stock through supplier lead time, subtracts expected demand, adds approved incoming transfers and eligible incoming procurement, reserves approved outgoing commitments, then compares projected stock with target coverage and safety stock. Unapproved redistribution recommendations are shown as options, not counted as stock.

## Installation

Requirements: Python 3.11 or newer and Git. Docker is optional for container testing.

In PowerShell from the repository folder:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

For a runtime-only install, use `python -m pip install -r requirements.txt`. To enable Gemini locally, put your API key in `.env` as `GEMINI_API_KEY=...`. The key is ignored by Git and is never displayed in the application. Gemini is optional; the local assistant remains available without it.

## Streamlit Community Cloud

The Streamlit entrypoint is the repository-root `app.py`. To deploy the existing project:

1. Push the committed project to the public GitHub repository.
2. In [Streamlit Community Cloud](https://share.streamlit.io/), choose **Create app** and select `Abisheak2006/MediSync-AI`, branch `main`, and main file path `app.py`.
3. In the app's advanced settings, select Python 3.11 to match the tested container runtime.
4. If Gemini is needed, add the following in the Streamlit app's **Secrets** settings. Do not commit these values or create a secrets file in the repository.

```toml
GEMINI_API_KEY = "your-key"
GEMINI_MODEL = "gemini-2.5-flash"
```

The key is optional. When it is absent or Gemini is unavailable, the assistant uses its local rule-based explanation fallback. A local `.env` file is not required on Community Cloud.

The app initializes its schema and deterministic simulated data on the first run when the database has no facilities. Community Cloud's local filesystem is ephemeral; SQLite changes may not survive a rebuild, restart, or instance replacement. This setup is for a hackathon demonstration, not durable multi-user or production storage.

## Run Locally

```powershell
streamlit run app.py
```

On first launch, MediSync AI creates `data/medisync.db` and seeds the simulated records. Later starts reuse the database. Use **Settings → Reset demo data** only when you want to restore the initial scenario.

## Streamlit Community Cloud

1. In Streamlit Community Cloud, create an app from the public `Abisheak2006/MediSync-AI` repository, branch `main`, and entrypoint `app.py`.
2. Open **Advanced settings** and select Python **3.12**. Community Cloud currently defaults to Python 3.12 and uses this setting for the app runtime; no `runtime.txt` is needed.
3. Optionally add Gemini credentials in the app's **Secrets** panel (TOML format):

```toml
GEMINI_API_KEY = "your-key"
GEMINI_MODEL = "gemini-2.5-flash"
```

The app also accepts these values as environment variables. Do not commit credentials or add `.env` to the repository. Without a Gemini key, the local explanation fallback remains active.

The app initializes the SQLite schema and seeds simulated demo data on a fresh instance. Community Cloud storage is ephemeral, so SQLite changes may not survive restarts or instance replacement; this deployment is for demonstration, not durable production use.

## Tests

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests cover forecast and reorder arithmetic, expiry and FEFO, donor and recipient calculations, expiry and transport constraints, procurement, seeded analytics, input validation, proposal deduplication, and inventory changes on transfer completion.

## Docker

```powershell
docker build -t medisync-ai .
docker run --rm -p 8080:8080 --env-file .env medisync-ai
```

Open `http://localhost:8080`. The container listens on the Cloud Run `PORT` environment variable (8080 by default) and exposes Streamlit's health endpoint at `/_stcore/health`.

## Google Cloud Run

The project is container-ready; deployment has not been performed. You need a Google Cloud project with billing enabled, Cloud Run and Artifact Registry permissions, and `gcloud` installed and authenticated. Store the Gemini key in Secret Manager rather than a source file.

```powershell
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
gcloud run deploy medisync-ai --source . --region YOUR_REGION --no-allow-unauthenticated --set-secrets GEMINI_API_KEY=medisync-gemini-key:latest
```

Create the `medisync-gemini-key` Secret Manager secret and grant the Cloud Run service identity permission to access it before deployment. Cloud Run's writable container filesystem is instance-local and ephemeral; the SQLite database is suitable for a demonstration instance, not durable multi-instance operation. Production deployment needs a persistent database and an appropriate healthcare security review.

## Screenshots

Screenshots can be added here after a local demo capture. No screenshots are included yet.

## Limitations

- All data is simulated; no real facility or supplier integrations exist.
- Consumption histories are generated and do not establish forecasting accuracy.
- Moving-average estimates do not account for clinical protocols, substitutions, real-time demand shocks, temperature exposure, or actual transport conditions.
- Expiry consumption is estimated from average demand and FEFO ordering.
- Transfer completion records a simulated database change only; it does not arrange or verify a physical transfer.
- Human approval is required for inventory, transfer, and procurement decisions.
- A local SQLite file is not appropriate for multi-instance production use or durable Cloud Run storage.

## Future Work

- Validate forecasts on real, authorised, de-identified operational history using chronological backtesting.
- Add controlled user roles and an audited approval process.
- Connect a durable managed database and secure facility integrations.
- Calibrate transport capacity, route time, cold-chain constraints, and real receiving capacity.
- Add resilient reconciliation for completed physical transfers and delivered procurement.

## Demo Walkthrough

See [DEMO_GUIDE.md](DEMO_GUIDE.md) for a scripted judge presentation and likely questions.