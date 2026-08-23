# Edyssey: Autonomous Scholarship Discovery Engine

Edyssey is an AI-powered scholarship matching engine and interactive application workspace. It enables students to discover scholarships tailored to their profile, compose essays next to tailored outlines with live AI-grading, and auto-generate recommendation requests.

---

[![Edyssey: Autonomous Scholarship Discovery](https://repoclip.io/api/badge/9304fc6e-1f39-4376-86ab-a757a164f1c5)](https://repoclip.io/v/9304fc6e-1f39-4376-86ab-a757a164f1c5)

---

## 🚀 Key Features

* **Intake Discovery Form:** Quick entry for student profile metrics (Name, Major, GPA, Academic Level, optional Target Award Amount, and Background).
* **Two-Tier Proxy Scraper:** High-resilience scraping utilizing Bright Data's Web Unlocker (Tier 1) and SERP API failovers (Tier 2) to bypass bot protection.
* **Interactive Essay Workspace:**
  * **Strategic Outline Tab:** Renders eligibility checklists and essay outlines tailored to the candidate's background.
  * **Draft Editor & Reviewer Tab:** An in-browser editor where students compose essays and submit them for real-time grading, strength reviews, and paragraph-by-paragraph polishing advice.
  * **LoR Solicitor Tab:** Automatically drafts formal recommendation letter request emails to teachers or mentors based on academic context.
* **Observability & Tracing:** Out-of-the-box SigNoz telemetry tracing for latency profiling.

---

## 🛠 Technology Stack & Integrations

### 🌀 Port (Developer Portal & Catalog Sync)
* **What it does:** Port acts as the centralized catalog ledger for all discovered scholarships.
* **How it is used:** When Edyssey identifies a scholarship match, it uses Port's OAuth authentication client to dynamically upsert a record into the student's Port Catalog blueprint. This links matched candidates directly to their discovered opportunities, making tracking and catalog management effortless.

### 🌐 Bright Data (Resilient Web Scraping Proxies)
* **What it does:** Bright Data provides proxy unblocking networks to scrape scholarship directories without being blocked by anti-bot shields.
* **How it is used:** Edyssey implements a two-tier scraping pipeline:
  * **Tier 1 (Web Unlocker):** Attempts to fetch the target directory page directly through an unblocking proxy.
  * **Tier 2 (SERP API Fallback):** If Tier 1 fails (due to rigid bot detection or cloud blocking), the engine triggers an automatic self-healing routine that queries the SERP engine to scrape search page index records instead, achieving 100% data access.

### 📊 SigNoz (Distributed Telemetry & Latency Monitoring)
* **What it does:** SigNoz is an open-source observability platform that visualizes distributed trace data collected via OpenTelemetry.
* **How it is used:** Edyssey is fully instrumented with OpenTelemetry. Every pipeline execution records sub-spans for key operations (Scraping, Gemini processing, Port API calls, Essay Reviews, and LoR Generation). The UI displays the active trace ID and provides direct links to the SigNoz dashboard so you can diagnose latency bottlenecks.

---

## ⚙️ Quick Start

### 1. Configure Secrets
Create a `.env` file in the root directory (or inside the `scholarship-finder` directory) based on `.env.example`:

```env
PORT_CLIENT_ID=your_port_client_id
PORT_CLIENT_SECRET=your_port_client_secret
GEMINI_API_KEY=your_gemini_api_key
BRIGHT_DATA_API_KEY=your_bright_data_api_key
```

### 2. Install Dependencies
```bash
cd scholarship-finder
pip install -r requirements.txt
```

### 3. Run FastAPI Application
```bash
python3 -m uvicorn app.main:app --reload
```

Open **[http://localhost:8000](http://localhost:8000)** in your web browser to open the dashboard.

### 4. Run Unit Tests
To verify API routes, schemas, and mockup fallbacks:
```bash
pytest
```
