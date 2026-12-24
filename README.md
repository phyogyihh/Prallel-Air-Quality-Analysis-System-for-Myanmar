# AirIndx — Air Quality Analysis System (Python Flask)

## 📌 Project Overview
**AirIndx** is a full-stack distributed air quality monitoring and parallel computing system converted from Java (RMI + Tomcat JSP) to **Python Flask**.

---

## 🚀 Key Features

1. **US EPA AQI Calculation Engine (`core/aqi_engine.py`):**
   - Precise breakpoint interpolation for 6 criteria pollutants: $\text{PM}_{2.5}$, $\text{PM}_{10}$, $\text{O}_3$, $\text{NO}_2$, $\text{SO}_2$, $\text{CO}$.
   - Determines dominant pollutant, overall AQI, and color-coded risk levels.

2. **Parallel & Distributed Cluster (`core/parallel_engine.py`):**
   - Splits sensor datasets into chunks across CPU worker threads/processes.
   - Calculates execution benchmarks:
     $$\text{Speedup } S = \frac{T_{\text{serial}}}{T_{\text{parallel}}}, \quad \text{Efficiency } E = \frac{S}{N_{\text{chunks}}}$$
   - Chart.js visualization of sequential vs. parallel execution times.

3. **External Real-time APIs & Resilience:**
   - **WAQI (World Air Quality Index)** API integration.
   - **OpenMeteo** API fallback (no API key required, with coordinate mapping for Myanmar cities).
   - Deterministic offline mock data fallback.

4. **Dual-Mode Persistence (`storage/db.py` & `storage/local_store.py`):**
   - Uses Supabase cloud PostgreSQL when connected.
   - Transparently falls back to local JSON store (`data/*.json`) when offline.

5. **Security & Authentication (`core/auth_service.py`):**
   - SHA-256 salted password hashing (100% compatible with the legacy Java database).
   - Pre-configured demo accounts:
     - **Admin:** `admin@airindx.dev` / `Password@123!`
     - **User:** `user@airindx.dev` / `User@123!`

---

## 💻 How to Run

### Quick Start (Windows)
Double-click `run.bat` in this folder, or run via PowerShell:

```powershell
cd "D:\Fourt Year (senior Project)\AirPollutions\airpollution_flask"
pip install -r requirements.txt
python app.py
```

Open your browser to:
**`http://127.0.0.1:5000`**

---

## 🌐 Endpoints & Pages

| URL | Type | Description |
|---|---|---|
| `/` or `/dashboard` | HTML | Interactive Leaflet map & EPA AQI dashboard |
| `/myanmar-map` | HTML | High-detail Myanmar Vector Map (States, Regions & 330+ Townships) with live AQI |
| `/cluster` | HTML | Distributed parallel benchmark & Chart.js graph |
| `/login` | HTML | Sign in & registration modal (with 1-click demo login) |
| `/admin` | HTML | Node monitor & user management (Admin only) |
| `/about` | HTML | Senior project spec & EPA methodology table |
| `/api/aqi/<city>` | JSON | Real-time AQI report for any city |
| `/api/history` | JSON | Benchmark execution history data |
