"""
search_jobs.py
--------------
Searches multiple job platforms and returns unified results.
Each platform returns jobs in the same format so the rest
of the system doesn't care where the job came from.
"""

import httpx
import json
import os
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent.parent / ".env")

BASE_DIR = Path(__file__).parent.parent.parent

# ─────────────────────────────────────────
# UNIFIED JOB FORMAT
# ─────────────────────────────────────────

def make_job(title, company, location, url, platform, description="", salary="", posted=""):
    return {
        "title": title,
        "company": company,
        "location": location,
        "url": url,
        "platform": platform,
        "description": description,
        "salary": salary,
        "posted": posted or datetime.now().strftime("%Y-%m-%d"),
    }


# ─────────────────────────────────────────
# PLATFORM: ADZUNA (free API)
# Get keys at: https://developer.adzuna.com
# ─────────────────────────────────────────

async def search_adzuna(query: str, location: str, max_results: int = 10) -> list:
    app_id = os.getenv("ADZUNA_APP_ID")
    api_key = os.getenv("ADZUNA_API_KEY")

    if not app_id or not api_key:
        return [{"error": "Adzuna keys missing in .env"}]

    country = "in"  # India
    url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/1"

    params = {
        "app_id": app_id,
        "app_key": api_key,
        "what": query,
        "where": location,
        "results_per_page": max_results,
        "content-type": "application/json"
    }

    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(url, params=params)
        data = r.json()

    jobs = []
    for j in data.get("results", []):
        jobs.append(make_job(
            title=j.get("title", ""),
            company=j.get("company", {}).get("display_name", ""),
            location=j.get("location", {}).get("display_name", ""),
            url=j.get("redirect_url", ""),
            platform="adzuna",
            description=j.get("description", ""),
            salary=f"{j.get('salary_min', '')} - {j.get('salary_max', '')}",
            posted=j.get("created", "")[:10] if j.get("created") else ""
        ))
    return jobs


# ─────────────────────────────────────────
# PLATFORM: REMOTEOK (free, no key needed)
# ─────────────────────────────────────────

async def search_remoteok(query: str, max_results: int = 10) -> list:
    async with httpx.AsyncClient(timeout=15, headers={"User-Agent": "JobAgent/1.0"}) as client:
        r = await client.get("https://remoteok.com/api")
        data = r.json()

    query_lower = query.lower()
    jobs = []

    for j in data[1:]:  # first item is metadata
        tags = " ".join(j.get("tags", [])).lower()
        title = j.get("position", "").lower()

        if query_lower in title or query_lower in tags:
            jobs.append(make_job(
                title=j.get("position", ""),
                company=j.get("company", ""),
                location="Remote",
                url=j.get("url", ""),
                platform="remoteok",
                description=j.get("description", ""),
                salary=j.get("salary", ""),
                posted=j.get("date", "")[:10] if j.get("date") else ""
            ))

        if len(jobs) >= max_results:
            break

    return jobs


# ─────────────────────────────────────────
# PLATFORM: LINKEDIN (scraping - careful)
# Uses public job search page, no login needed
# ─────────────────────────────────────────

async def search_linkedin(query: str, location: str, max_results: int = 10) -> list:
    from bs4 import BeautifulSoup

    url = "https://www.linkedin.com/jobs/search"
    params = {
        "keywords": query,
        "location": location,
        "f_TPR": "r86400",  # last 24 hours
        "position": 1,
        "pageNum": 0
    }

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }

    async with httpx.AsyncClient(timeout=15, headers=headers) as client:
        r = await client.get(url, params=params)

    soup = BeautifulSoup(r.text, "lxml")
    job_cards = soup.find_all("div", class_="base-card", limit=max_results)

    jobs = []
    for card in job_cards:
        title_el = card.find("h3", class_="base-search-card__title")
        company_el = card.find("h4", class_="base-search-card__subtitle")
        location_el = card.find("span", class_="job-search-card__location")
        link_el = card.find("a", class_="base-card__full-link")
        time_el = card.find("time")

        jobs.append(make_job(
            title=title_el.text.strip() if title_el else "",
            company=company_el.text.strip() if company_el else "",
            location=location_el.text.strip() if location_el else "",
            url=link_el["href"] if link_el else "",
            platform="linkedin",
            posted=time_el.get("datetime", "") if time_el else ""
        ))

    return jobs


# ─────────────────────────────────────────
# PLATFORM: INDEED (scraping)
# ─────────────────────────────────────────

async def search_indeed(query: str, location: str, max_results: int = 10) -> list:
    from bs4 import BeautifulSoup

    url = "https://www.indeed.co.in/jobs"
    params = {"q": query, "l": location, "fromage": "1"}  # last 1 day
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    async with httpx.AsyncClient(timeout=15, headers=headers, follow_redirects=True) as client:
        r = await client.get(url, params=params)

    soup = BeautifulSoup(r.text, "lxml")
    cards = soup.find_all("div", class_="job_seen_beacon", limit=max_results)

    jobs = []
    for card in cards:
        title_el = card.find("h2", class_="jobTitle")
        company_el = card.find("span", {"data-testid": "company-name"})
        location_el = card.find("div", {"data-testid": "text-location"})
        link_el = card.find("a", id=lambda x: x and x.startswith("job_"))
        salary_el = card.find("div", {"data-testid": "attribute_snippet_testid"})

        href = ""
        if link_el and link_el.get("href"):
            href = "https://www.indeed.co.in" + link_el["href"]

        jobs.append(make_job(
            title=title_el.text.strip() if title_el else "",
            company=company_el.text.strip() if company_el else "",
            location=location_el.text.strip() if location_el else "",
            url=href,
            platform="indeed",
            salary=salary_el.text.strip() if salary_el else ""
        ))

    return jobs


# ─────────────────────────────────────────
# MAIN ENTRY — called by MCP server
# ─────────────────────────────────────────

async def search_jobs(
    query: str,
    location: str = "Remote",
    platforms: list = None,
    max_results: int = 20
) -> dict:

    # Load settings for defaults
    settings_path = BASE_DIR / "config" / "settings.json"
    with open(settings_path) as f:
        settings = json.load(f)

    enabled = settings["automation"]["platforms"]

    if platforms is None:
        platforms = [p for p, on in enabled.items() if on]

    per_platform = max(5, max_results // len(platforms))
    all_jobs = []
    errors = []

    for platform in platforms:
        try:
            if platform == "adzuna":
                jobs = await search_adzuna(query, location, per_platform)
            elif platform == "remoteok":
                jobs = await search_remoteok(query, per_platform)
            elif platform == "linkedin":
                jobs = await search_linkedin(query, location, per_platform)
            elif platform == "indeed":
                jobs = await search_indeed(query, location, per_platform)
            else:
                continue

            # filter errors
            jobs = [j for j in jobs if "error" not in j]
            all_jobs.extend(jobs)

        except Exception as e:
            errors.append(f"{platform}: {str(e)}")

    # Deduplicate by URL
    seen = set()
    unique = []
    for j in all_jobs:
        if j["url"] and j["url"] not in seen:
            seen.add(j["url"])
            unique.append(j)

    return {
        "total": len(unique),
        "jobs": unique[:max_results],
        "errors": errors
    }