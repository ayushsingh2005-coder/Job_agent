"""
scheduler/cron_job.py
---------------------
Runs the full job search + tailor + apply pipeline
automatically every X hours. Also sends email digest.
"""

import asyncio
import json
import smtplib
import os
import sys
from pathlib import Path
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from dotenv import load_dotenv

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent.parent / "mcp_server"))

load_dotenv(Path(__file__).parent.parent / ".env")

BASE_DIR = Path(__file__).parent.parent
SETTINGS_PATH = BASE_DIR / "config" / "settings.json"
LOG_PATH = BASE_DIR / "logs" / "applications.log"


def log(msg: str):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {msg}"
    try:
        print(line)
    except UnicodeEncodeError:
        print(line.encode('ascii', 'replace').decode('ascii'))
        
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_settings() -> dict:
    with open(SETTINGS_PATH) as f:
        return json.load(f)


# ─────────────────────────────────────────
# EMAIL DIGEST
# ─────────────────────────────────────────

def send_email_digest(stats: dict, recent_apps: list):
    settings = load_settings()
    notif = settings["notifications"]

    if not notif.get("email_digest"):
        return

    sender = os.getenv("SMTP_EMAIL")
    password = os.getenv("SMTP_PASSWORD")
    recipient = os.getenv("NOTIFY_EMAIL", sender)

    if not sender or not password:
        log("Email skipped: SMTP credentials not set in .env")
        return

    today = datetime.now().strftime("%B %d, %Y")
    subject = f"Job Agent Report — {stats.get('today', 0)} applications today ({today})"

    rows = "\n".join([
        f"  • {a['company']} — {a['job_title']} [{a['platform']}]"
        for a in recent_apps[:20]
    ])

    body = f"""
Job Agent Daily Report — {today}
{'='*40}

TODAY:      {stats.get('today', 0)} applications
THIS WEEK:  {stats.get('this_week', 0)} applications
TOTAL:      {stats.get('total', 0)} applications

BY STATUS:
  Applied:    {stats.get('by_status', {}).get('applied', 0)}
  Interviews: {stats.get('by_status', {}).get('interview', 0)}
  Offers:     {stats.get('by_status', {}).get('offer', 0)}
  Rejected:   {stats.get('by_status', {}).get('rejected', 0)}

BY PLATFORM:
{chr(10).join(f"  {k}: {v}" for k, v in stats.get('by_platform', {}).items())}

RECENT APPLICATIONS:
{rows}

{'─'*40}
View full dashboard: http://localhost:5000
    """.strip()

    try:
        msg = MIMEMultipart()
        msg["From"] = sender
        msg["To"] = recipient
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        with smtplib.SMTP(notif.get("smtp_host", "smtp.gmail.com"), notif.get("smtp_port", 587)) as server:
            server.starttls()
            server.login(sender, password)
            server.send_message(msg)

        log(f"Email digest sent to {recipient}")
    except Exception as e:
        log(f"Email failed: {e}")


# ─────────────────────────────────────────
# MAIN PIPELINE
# ─────────────────────────────────────────

async def run_pipeline():
    from tools.search_jobs import search_jobs
    from tools.tailor_resume import tailor_resume
    from tools.apply_job import apply_to_job
    from tools.track_jobs import log_application, get_applications, get_stats

    settings = load_settings()
    prefs = settings["job_preferences"]
    auto = settings["automation"]

    log("=" * 50)
    log("Pipeline started: Gathering jobs into queue...")

    max_per_run = auto.get("max_applications_per_run", 20)
    
    # 1. Gather all jobs
    all_discovered_jobs = []
    for job_title in prefs["titles"]:
        for location in prefs["locations"]:
            if len(all_discovered_jobs) >= max_per_run * 2: # Gather slightly more for filtering
                break
            try:
                log(f"Searching: {job_title} in {location}")
                results = await search_jobs(query=job_title, location=location, max_results=10)
                all_discovered_jobs.extend(results.get("jobs", []))
            except Exception as e:
                log(f"Search error ({job_title}/{location}): {e}")
                
    # Deduplicate & Filter
    seen_urls = set()
    job_queue = []
    for job in all_discovered_jobs:
        if job.get("url") and job["url"] not in seen_urls:
            seen_urls.add(job["url"])
            
            # Skip excluded keywords
            jd = job.get("description", "")
            if any(kw.lower() in jd.lower() for kw in prefs.get("exclude_keywords", [])):
                continue
            
            job_queue.append(job)
            if len(job_queue) >= max_per_run:
                break
                
    log(f"Queue batching ready: {len(job_queue)} jobs to process.")

    # 2. Batch Process Tailoring (Concurrency with Rate Limiting via Semaphore)
    log("Batch tailoring resumes...")
    semaphore = asyncio.Semaphore(3) # Max 3 concurrent API calls to Gemini
    
    async def process_tailor(job):
        async with semaphore:
            try:
                await asyncio.sleep(0.5) # Slight stagger 
                tailored = await tailor_resume(
                    job_title=job["title"],
                    company=job["company"],
                    job_description=job.get("description", "") or job["title"],
                    generate_cover_letter=True
                )
                job["resume_pdf"] = tailored.get("resume_pdf", "")
                job["tailor_status"] = tailored.get("status", "error")
                return job
            except Exception as e:
                log(f"Tailoring failed for {job['company']}: {e}")
                job["resume_pdf"] = ""
                job["tailor_status"] = "error"
                return job

    tailoring_tasks = [process_tailor(job) for job in job_queue]
    prepared_jobs = await asyncio.gather(*tailoring_tasks)
    
    # 3. Apply via Parallel Workers (Queue)
    applied_this_run = 0
    application_queue = asyncio.Queue()
    
    for job in prepared_jobs:
        if job.get("tailor_status") != "error" or job.get("resume_pdf"):
            application_queue.put_nowait(job)
            
    async def application_worker(worker_id):
        nonlocal applied_this_run
        while not application_queue.empty():
            job = await application_queue.get()
            log(f"[Worker {worker_id}] Applying: {job['title']} at {job['company']}")
            try:
                apply_result = await apply_to_job(
                    platform=job["platform"],
                    job_url=job["url"],
                    tailored_resume_path=job["resume_pdf"]
                )
                
                status = apply_result.get("status", "error")
                
                await log_application(
                    company=job["company"],
                    job_title=job["title"],
                    platform=job["platform"],
                    job_url=job["url"],
                    status=status if status != "applied" else "applied",
                    notes=apply_result.get("reason", ""),
                    resume_path=job["resume_pdf"]
                )
                
                if status == "applied":
                    applied_this_run += 1
                    log(f"[Worker {worker_id}] ✓ Applied: {job['title']} at {job['company']}")
                else:
                    log(f"[Worker {worker_id}] ✗ Failed: {apply_result.get('reason', '')}")
                    
                # Human-like delay between applications to prevent bans
                await asyncio.sleep(auto.get("delay_between_applications_seconds", 30))
                
            except Exception as e:
                log(f"[Worker {worker_id}] ERROR on {job.get('company', '?')}: {e}")
            finally:
                application_queue.task_done()

    # Spawn 3 parallel Playwright workers to process the queue
    num_workers = 3
    workers = [asyncio.create_task(application_worker(i)) for i in range(num_workers)]
    await asyncio.gather(*workers)

    log(f"Pipeline done. Applied to {applied_this_run} jobs this run.")

    # Send email digest
    try:
        stats = await get_stats()
        apps = (await get_applications(limit=20))["applications"]
        send_email_digest(stats, apps)
    except Exception as e:
        log(f"Digest error: {e}")


# ─────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────

async def main():
    settings = load_settings()
    every_hours = settings["automation"].get("run_every_hours", 6)

    log(f"Scheduler started. Running every {every_hours} hours.")

    scheduler = AsyncIOScheduler()
    scheduler.add_job(run_pipeline, "interval", hours=every_hours, next_run_time=datetime.now())
    scheduler.start()

    try:
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, SystemExit, asyncio.CancelledError):
        log("Scheduler stopped.")
        if scheduler.running:
            scheduler.shutdown()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass