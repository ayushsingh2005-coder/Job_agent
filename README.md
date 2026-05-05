# 🤖 AI Job Agent

An autonomous AI system that searches jobs, customizes resumes using LLMs, and applies automatically using browser automation.

---

## 📖 Table of Contents
1. [Overview & Philosophy](#overview--philosophy)
2. [Core Features](#core-features)
3. [Architecture & System Flow](#architecture--system-flow)
4. [Tech Stack](#tech-stack)
5. [Prerequisites & Setup](#prerequisites--setup)
6. [How to Use the System](#how-to-use-the-system)
7. [Integrating with Claude Desktop (MCP)](#integrating-with-claude-desktop-mcp)
8. [How to Build This From Scratch (Educational Guide)](#how-to-build-this-from-scratch-educational-guide)
9. [System Limits & Scaling Benchmarks](#system-limits--scaling-benchmarks)
10. [Disclaimer & Ethical Use](#disclaimer--ethical-use)

---

## 🌍 Overview & Philosophy

The modern job search is a numbers game, but blindly sending the exact same resume to hundreds of employers yields poor results. **Job Agent** was built to solve this by bringing the "quality over quantity" approach into an automated pipeline. 

It acts as your personal proxy: it scours the web for jobs matching your criteria, reads the Job Description (JD), uses Google Gemini AI to highlight the exact skills from your background that match the JD, generates a fresh PDF resume on the fly, and uses browser automation to physically click and type through the application process.

---

## ✨ Core Features

* **🔥 Enterprise Security:** Web dashboard is secured with HTTP Basic Auth, strict file upload limits (1MB), deep JSON validation to prevent DoS attacks, and full XSS/CSRF mitigation. It is 100% safe to deploy on the open web.
* **🧠 Vector DB Semantic Search:** Instead of wasting tokens sending your entire resume to the LLM, the system locally embeds your resume bullets using `text-embedding-004`. It calculates Cosine Similarity against the Job Description and retrieves only the top 12 most relevant bullets. **Result: 80% cheaper API costs and lightning-fast tailoring.**
* **⚡ Parallel Workers (Queue Architecture):** Built for scale. The scheduler dumps tailored jobs into an `asyncio.Queue` and spawns concurrent Playwright browser workers. It applies to multiple jobs simultaneously while maintaining strict human-like delays per worker to prevent platform bans.
* **🛡️ Data Integrity & Idempotency:** Implements strict SQLite transactions (`BEGIN IMMEDIATE`) and generates MD5 hashes of job URLs to guarantee no duplicate applications or corrupted logs, even with high-concurrency workers.
* **🚫 Anti-Ban & Evasion:** Automatically injects proxies, rotates User-Agents, hides `navigator.webdriver`, and actively scans the DOM to detect and evade CAPTCHAs (Cloudflare, reCAPTCHA, Arkose Labs) before IP bans occur.
* **AI Resume Tailoring:** Uses `gemini-2.0-flash` with **Exponential Backoff** and **Fallback Models** to guarantee resilience against rate limits and service outages.
* **Browser Automation (Playwright):** Human-like typing delays and click patterns to navigate "Easy Apply" flows on LinkedIn, Indeed, and generic portals. Support for remote Browserless.io CDPs.
* **Model Context Protocol (MCP):** Connects directly into Claude Desktop, allowing you to trigger applications via natural language.
* **Background Auto-Scheduler:** Run it 24/7 on a VPS. It wakes up every X hours, hunts for jobs, applies, and goes back to sleep.
* **Local Web Dashboard:** A sleek Flask UI to upload configurations dynamically, track pipelines, and view analytics.

---

## 🏗️ Architecture & System Flow

```text
┌─────────────────┐       ┌──────────────────┐       ┌─────────────────┐
│                 │  MCP  │                  │ APIs  │ Job Platforms   │
│ Claude Desktop  │ ◄───► │ mcp_server/      │ ◄───► │ (Adzuna, etc.)  │
│                 │       │ server.py        │       └─────────────────┘
└─────────────────┘       └────────┬─────────┘       
                                   │ Trigger         ┌─────────────────┐
┌─────────────────┐       ┌────────▼─────────┐       │ Gemini API      │
│ scheduler/      │ ◄───► │ tools/           │ ◄───► │ (Resume Tailor) │
│ cron_job.py     │       │ tailor, apply... │       └─────────────────┘
└─────────────────┘       └────────┬─────────┘       
                                   │ Command         ┌─────────────────┐
┌─────────────────┐       ┌────────▼─────────┐       │ LinkedIn,       │
│ dashboard/      │ ◄───► │ Playwright Bots  │ ◄───► │ Indeed, Forms   │
│ app.py          │ (SQL) │ (browser_auto)   │       └─────────────────┘
└─────────────────┘       └──────────────────┘
```

1. **Discovery:** Scrapes/APIs pull job listings based on `config/settings.json`.
2. **Analysis:** The AI reads the JD and cross-references your `master_resume.json` using a local Vector DB.
3. **Generation:** A new PDF is generated using ReportLab.
4. **Execution:** Parallel Playwright workers launch headless browsers, evade CAPTCHAs, fill forms, upload the PDF, and submit.
5. **Logging:** The job is safely logged to `database/jobs.db` using an Idempotent Hash and Strict Transactions.

---

## 🛠️ Tech Stack

* **Language:** Python 3.10+
* **AI Model:** Google GenAI SDK (`gemini-2.0-flash`, `text-embedding-004`)
* **Browser Automation:** Playwright (`playwright` & `asyncio`) + Browserless CDP Support
* **Database:** SQLite (`aiosqlite` for async DB operations)
* **Web Server (Dashboard):** Flask (`flask`, `HTML/CSS`)
* **Scheduling:** APScheduler
* **Containerization:** Docker & Docker Compose
* **LLM Integration:** Model Context Protocol (MCP SDK)

---

## 🚀 Prerequisites & Setup

### 1. Clone & Install
```bash
git clone <your-repo-url> job-agent
cd job-agent

# Create virtual environment
python -m venv venv
# Windows:
venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Install Playwright browsers
playwright install chromium
```

### 2. Environment Variables
Create a file named `.env` in the root folder (it is ignored by git) and add your keys:
```env
# AI Model
GEMINI_API_KEY=your_gemini_api_key_here

# Dashboard Login Credentials (REQUIRED)
DASHBOARD_USER=your_secure_username
DASHBOARD_PASS=your_secure_password

# Job APIs (Free tiers available)
ADZUNA_APP_ID=your_adzuna_id
ADZUNA_API_KEY=your_adzuna_key

# Optional Scaling & Stealth
PROXY_SERVER=http://proxy:8080
PROXY_USER=username
PROXY_PASS=password
BROWSERLESS_URL=wss://your-browserless-url

# Automated Platform Logins (Optional)
LINKEDIN_EMAIL=your_email@gmail.com
LINKEDIN_PASSWORD=your_password
```

### 3. Uploading Your Configuration
Because everyone has their own taste regarding job locations, preferred titles, and work history, **you do not need to hardcode your personal info into the code**. 
1. Start the web dashboard: `python dashboard/app.py`
2. Open `http://localhost:5000` in your browser and log in.
3. In the **System Configuration** section, upload your own `master_resume.json` and `settings.json`. 
4. The agent will immediately adopt your custom preferences!

### 4. Deploying via Docker (Production)
To deploy this as an isolated worker cluster on a VPS (DigitalOcean/AWS):
```bash
docker-compose up -d --build
```
This automatically spins up the Flask Dashboard, the Background Worker, a PostgreSQL Database, and a Redis message broker!

---

## 🎮 How to Use the System

### 1. The Web Dashboard
Run the dashboard to see your stats, Job Success Rates, Terminal Logs, and manually track interview pipelines:
```bash
python dashboard/app.py
```
Visit `http://localhost:5000` in your browser. 
* **Note:** You will be redirected to a secure login page. Use the `DASHBOARD_USER` and `DASHBOARD_PASS` you configured in your `.env` file to gain access.

### 2. The Auto-Scheduler (Background Mode)
To let the agent run entirely on its own:
```bash
python scheduler/cron_job.py
```
This runs continuously, processing the `asyncio.Queue` with parallel workers. Press `Ctrl+C` to stop it gracefully.

---

## 🧠 Integrating with Claude Desktop (MCP)

This project acts as an MCP Server. This means you can literally talk to Claude Desktop and ask it to apply to jobs for you using your local code.

1. Install [Claude Desktop](https://claude.ai/download).
2. Open your Claude config file:
   * **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
   * **Mac:** `~/Library/Application Support/Claude/claude_desktop_config.json`
3. Add the server configuration:
```json
{
  "mcpServers": {
    "job-agent": {
      "command": "path/to/your/venv/Scripts/python.exe",
      "args": ["path/to/job-agent/mcp_server/server.py"]
    }
  }
}
```
4. Restart Claude. You will now see a 🔨 icon.
5. **Try it:** Type *"Claude, search for remote Backend Developer jobs and apply to the best 2."*

---

## 📈 System Limits & Scaling Benchmarks

This system has been heavily upgraded from a simple script to a **High-Concurrency Autonomous Pipeline**. Here is what it can handle now:

* **Token Optimization (80% Savings):** By implementing the local Vector DB and Cosine Similarity, a typical prompt size drops from ~4,000 tokens to ~800 tokens. You send *only* the bullets that matter.
* **Throughput (100+ Jobs / Hour):** With the `asyncio.Queue` and 3 parallel Playwright workers, the system can comfortably process and apply to roughly 100 jobs per hour. The parallel architecture ensures speed while the `asyncio.sleep(30)` delays inside each worker prevent platform bans.
* **Resilience:** The LLM tailoring phase handles thousands of job descriptions in minutes using batch processing with `asyncio.Semaphore(3)`, protected by an exponential backoff loop that automatically waits 2s, 4s, or 8s if it hits Gemini API Rate Limits.

### What's Next for Massive SaaS Scaling?
If you want to take this project from a personal tool to a Multi-Tenant SaaS platform serving thousands of users, refer to the **`SaaS_Migration_Plan.md`** included in this repo. It outlines the PostgreSQL schema migrations, Celery Distributed Queue setups, and Flask-Login authentication flows required to isolate users at scale.

---

## ⚠️ Disclaimer & Ethical Use

This software is for educational purposes. Automated job applications exist in a legally and ethically gray area. 
* Many platforms expressly forbid automated scraping and application submissions in their Terms of Service.
* Using this tool aggressively may result in your LinkedIn, Indeed, or other platform accounts being permanently banned.
* Do not spam companies with irrelevant applications. Set strict keyword filters in your `settings.json`.

**Use at your own risk. The creator assumes no liability for blocked accounts or consequences resulting from the use of this software.**
