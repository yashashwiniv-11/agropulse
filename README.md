# 🌱 AgroPulse

> **Spot crop disease and water stress before they reach your field—tap your farm on a map, get instant weather-backed alerts on your phone, and protect every harvest with zero sign-ups or app clutter.**

**Live Web App:** [https://agropulse-yj7j.onrender.com]

---

## Why AgroPulse?

Most weather apps give generic city forecasts that miss sudden humidity spikes, fungal infection windows, and soil water deficits at the farm level. **AgroPulse** turns live satellite and meteorological telemetry into clear, actionable crop advisories—delivering push notifications straight to a farmer's browser or phone via `ntfy.sh` in seconds.

---

## Key Features

* **3-Step Zero-Signup Onboarding:** Tap your plot on an interactive map, choose your crop (`Rice`, `Tomato`, `Wheat`, or `Cotton`), and enter any alert topic name to start receiving push notifications immediately.
* **Live Microclimate & Pathogen Risk Engine:** Fetches hourly temperature, relative humidity, precipitation, and evapotranspiration data from the Open-Meteo API to compute crop-specific disease risks (`LOW`, `MODERATE`, `HIGH`) and net water balance (`mm`).
* **Instant Phone & Browser Push Alerts (`ntfy.sh`):** Sends real-time risk alerts on registration, on-demand test checks, and automated background sweeps—no account registration or messaging app required.
* **24/7 Cloud Automation:** A scheduled GitHub Actions pipeline evaluates every registered farm every 6 hours, logs historical snapshots to Supabase PostgreSQL, and triggers priority alerts when risk levels rise.
* **Mobile-Ready & Privacy-First:** Built with a responsive single-column mobile layout, API rate limiting (`Flask-Limiter`), and cookie-free Cloudflare Web Analytics.

---

## How It Works

```text
+-------------------+       POST /api/subscribe       +----------------------+
|  Farmer Browser   | ------------------------------> |   Flask + Gunicorn   |
| (Leaflet + Chart) | <------------------------------ |   (Render Hosted)    |
+-------------------+      GET /api/logs, /farms      +----------+-----------+
                                                                 |
                       +-----------------------------------------+
                       |                                         |
                       v                                         v
         +-------------+--------------+            +-------------+-------------+
         |   Open-Meteo Weather API   |            |   Supabase (PostgreSQL)   |
         | (Temp, Humidity, Water Bal)|            |   farms & risk_logs       |
         +-------------+--------------+            +-------------+-------------+
                       ^                                         ^
                       |        6-Hour GitHub Actions Cron       |
                       +---------------- worker.py --------------+
                                             |
                                             v
                                 +-----------------------+
                                 |  ntfy.sh Push Alerts  |
                                 | (Web & Mobile Topics) |
                                 +-----------------------+
```

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend & API** | Python 3.11, Flask, Flask-CORS, Flask-Limiter, Gunicorn |
| **Risk & Telemetry Engine** | Pandas, Requests, Open-Meteo Forecast API |
| **Database** | Supabase (PostgreSQL) |
| **Frontend** | HTML5, Responsive CSS, Vanilla JavaScript, Leaflet.js, Chart.js |
| **Push Notifications** | `ntfy.sh` HTTP Pub/Sub Push API |
| **Cloud & CI/CD** | Render, GitHub Actions (Cron), Cloudflare Web Analytics |

---

## Project Structure

```text
agropulse/
├── app.py                  # Flask server, rate limiting, Supabase sync, and ntfy dispatcher
├── worker.py               # Scheduled batch telemetry & crop risk evaluation worker
├── engine/
│   ├── fetcher.py          # Open-Meteo microclimate telemetry ingestion (Pandas DataFrame)
│   └── analyzer.py         # Crop pathogen risk & net water balance scoring engine
├── templates/
│   └── index.html          # Responsive dashboard UI, Leaflet map, Chart.js, & analytics beacon
├── .github/
│   └── workflows/          # 6-hour automated GitHub Actions cron workflow
├── requirements.txt        # Pinned production dependencies
└── .env.example            # Environment variable template
```

---

## API Endpoints

| Method | Endpoint | Rate Limit | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | `60/hour` | Renders the interactive AgroPulse web dashboard |
| `GET` | `/health` | `60/hour` | Health check endpoint returning service status and UTC timestamp |
| `GET` | `/api/farms` | `60/hour` | Returns all registered farm plots stored in Supabase |
| `GET` | `/api/logs` | `60/hour` | Fetches the 30 most recent telemetry and risk snapshots |
| `POST` | `/api/subscribe` | `10/minute` | Registers a farm in Supabase, runs live analysis, and sends a `ntfy.sh` alert |
| `POST` | `/api/alert/test` | `10/minute` | Runs an on-demand risk check and pushes a live test notification |

---

## Run Locally

1. **Clone the repository:**
   ```bash
   git clone (https://github.com/yashashwiniv-11/agropulse.git)
   cd agropulse
   ```

2. **Create and activate a virtual environment:**
   ```bash
   python -m venv venv
   # Windows PowerShell:
   .\venv\Scripts\Activate.ps1
   # macOS / Linux:
   source venv/bin/activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Create a `.env` file in the root directory:**
   ```env
   SUPABASE_URL=(https://your-project-id.supabase.co)
   SUPABASE_KEY=your-supabase-api-key
   ```

5. **Start the application:**
   ```bash
   python app.py
   ```
   Visit `http://127.0.0.1:5000` in your browser and open `https://ntfy.sh/<your-topic>` to view live alerts.

---

## Supabase Database Setup

Run the following SQL in your Supabase SQL Editor to create the required tables:

```sql
create table if not exists public.farms (
  id bigint generated by default as identity primary key,
  created_at timestamptz not null default now(),
  farm_name text not null,
  crop_type text not null default 'tomato',
  lat double precision not null,
  lon double precision not null,
  ntfy_topic text not null
);

create table if not exists public.risk_logs (
  id uuid default gen_random_uuid() primary key,
  created_at timestamptz not null default now(),
  recorded_at timestamptz default now(),
  farm_id uuid,
  farm_name text,
  lat double precision,
  lon double precision,
  temperature double precision,
  humidity double precision,
  net_water_balance_mm double precision,
  irrigation_needed boolean,
  risk_level text,
  pathogen_risk_level text,
  summary text
);
```

---

## Production Deployment (Render)

* **Build Command:** `pip install -r requirements.txt`
* **Start Command:** `gunicorn app:app`
* **Environment Variables:** `SUPABASE_URL`, `SUPABASE_KEY`