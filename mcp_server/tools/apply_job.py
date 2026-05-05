"""
apply_job.py
------------
Browser automation to actually submit applications.
Uses Playwright with human-like delays to avoid detection.
"""

import asyncio
import random
from pathlib import Path


# ─────────────────────────────────────────
# HUMAN-LIKE HELPERS
# ─────────────────────────────────────────

async def human_delay(min_s=1.0, max_s=3.0):
    await asyncio.sleep(random.uniform(min_s, max_s))

async def human_type(page, selector, text):
    """Type like a human — character by character with random delays."""
    await page.click(selector)
    await human_delay(0.3, 0.8)
    for char in text:
        await page.type(selector, char, delay=random.randint(50, 150))

async def check_captcha(page):
    """Security Upgrade 3: Detect CAPTCHA escalation to gracefully fail and prevent bans."""
    captcha_selectors = [
        "iframe[src*='recaptcha']",
        "iframe[src*='hcaptcha']",
        "iframe[src*='arkoselabs']",
        "#px-captcha",
        ".cf-turnstile",
        "div[id*='challenge-stage']" # Cloudflare
    ]
    for sel in captcha_selectors:
        if await page.locator(sel).count() > 0:
            raise Exception(f"CAPTCHA Block Detected ({sel}). Halting application to prevent permanent IP ban.")


# ─────────────────────────────────────────
# INDEED EASY APPLY
# ─────────────────────────────────────────

async def apply_indeed(page, job_url: str, resume_path: str, settings: dict) -> dict:
    personal = settings["personal"]

    await page.goto(job_url)
    await human_delay(2, 4)
    await check_captcha(page)

    # Click Apply button
    apply_btn = await page.query_selector("button[id*='apply'], a[id*='apply'], .jobsearch-IndeedApplyButton")
    if not apply_btn:
        return {"status": "failed", "reason": "No apply button found"}

    await apply_btn.click()
    await human_delay(2, 4)

    # Handle multi-step form
    for step in range(10):
        # Upload resume if input exists
        resume_input = await page.query_selector("input[type='file']")
        if resume_input and resume_path:
            await resume_input.set_input_files(resume_path)
            await human_delay(1, 2)

        # Fill name
        for selector in ["input[name='name.first']", "input[id*='firstName']"]:
            el = await page.query_selector(selector)
            if el:
                await human_type(page, selector, personal["name"].split()[0])

        for selector in ["input[name='name.last']", "input[id*='lastName']"]:
            el = await page.query_selector(selector)
            if el:
                await human_type(page, selector, personal["name"].split()[-1])

        # Fill email
        for selector in ["input[type='email']", "input[name='email']"]:
            el = await page.query_selector(selector)
            if el:
                val = await el.get_attribute("value")
                if not val:
                    await human_type(page, selector, personal["email"])

        # Fill phone
        for selector in ["input[type='tel']", "input[name='phone']"]:
            el = await page.query_selector(selector)
            if el:
                val = await el.get_attribute("value")
                if not val:
                    await human_type(page, selector, personal["phone"])

        await human_delay(1, 2)

        # Click Continue / Next / Submit
        for btn_text in ["Continue", "Next", "Submit", "Apply"]:
            btn = await page.query_selector(f"button:has-text('{btn_text}')")
            if btn:
                await btn.click()
                await human_delay(2, 3)
                break
        else:
            break  # No more buttons = done

    return {"status": "applied", "platform": "indeed"}


# ─────────────────────────────────────────
# LINKEDIN EASY APPLY
# ─────────────────────────────────────────

async def apply_linkedin(page, job_url: str, resume_path: str, settings: dict) -> dict:
    import os
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent.parent / ".env")

    # Login first if needed
    await page.goto("https://www.linkedin.com/login")
    await human_delay(2, 3)

    email_input = await page.query_selector("#username")
    if email_input:
        await human_type(page, "#username", os.getenv("LINKEDIN_EMAIL", ""))
        await human_type(page, "#password", os.getenv("LINKEDIN_PASSWORD", ""))
        await page.click("button[type='submit']")
        await human_delay(3, 5)
        await check_captcha(page)

    await page.goto(job_url)
    await human_delay(2, 4)
    await check_captcha(page)

    # Click Easy Apply
    easy_apply = await page.query_selector("button.jobs-apply-button")
    if not easy_apply:
        return {"status": "failed", "reason": "No Easy Apply button (not Easy Apply job)"}

    await easy_apply.click()
    await human_delay(2, 3)

    # Multi-step modal
    for step in range(10):
        # Upload resume
        resume_input = await page.query_selector("input[type='file']")
        if resume_input and resume_path:
            await resume_input.set_input_files(resume_path)
            await human_delay(1, 2)

        # Fill phone if needed
        phone_input = await page.query_selector("input[id*='phoneNumber']")
        if phone_input:
            val = await phone_input.get_attribute("value")
            if not val:
                await human_type(page, "input[id*='phoneNumber']", settings["personal"]["phone"])

        await human_delay(1, 2)

        # Next / Review / Submit
        submitted = False
        for btn_text in ["Submit application", "Review", "Next"]:
            btn = await page.query_selector(f"button:has-text('{btn_text}')")
            if btn:
                await btn.click()
                await human_delay(2, 3)
                if btn_text == "Submit application":
                    submitted = True
                break

        if submitted:
            break

    return {"status": "applied", "platform": "linkedin"}


# ─────────────────────────────────────────
# GENERIC FORM FILLER
# For external career pages
# ─────────────────────────────────────────

async def apply_generic(page, job_url: str, resume_path: str, settings: dict) -> dict:
    personal = settings["personal"]

    await page.goto(job_url)
    await human_delay(2, 4)

    # Try common field patterns
    field_map = {
        "input[name*='first'], input[id*='first'], input[placeholder*='First']": personal["name"].split()[0],
        "input[name*='last'], input[id*='last'], input[placeholder*='Last']": personal["name"].split()[-1],
        "input[type='email'], input[name*='email']": personal["email"],
        "input[type='tel'], input[name*='phone']": personal["phone"],
        "input[name*='linkedin'], input[id*='linkedin']": personal["linkedin"],
    }

    for selector, value in field_map.items():
        for sel in selector.split(", "):
            el = await page.query_selector(sel.strip())
            if el:
                val = await el.get_attribute("value")
                if not val:
                    await human_type(page, sel.strip(), value)
                break

    # Upload resume
    file_input = await page.query_selector("input[type='file']")
    if file_input and resume_path:
        await file_input.set_input_files(resume_path)
        await human_delay(1, 2)

    # Submit
    for btn_text in ["Submit", "Apply", "Send Application"]:
        btn = await page.query_selector(f"button:has-text('{btn_text}'), input[value='{btn_text}']")
        if btn:
            await btn.click()
            await human_delay(2, 3)
            break

    return {"status": "applied", "platform": "generic"}


# ─────────────────────────────────────────
# MAIN ENTRY — called by MCP server
# ─────────────────────────────────────────

async def apply_to_job(
    platform: str,
    job_url: str,
    tailored_resume_path: str = "",
    job_id: str = ""
) -> dict:
    from playwright.async_api import async_playwright
    import json
    import os

    settings_path = Path(__file__).parent.parent.parent / "config" / "settings.json"
    with open(settings_path) as f:
        settings = json.load(f)

    # Security Upgrade 5: Anti-ban System (Proxy Rotation)
    proxy_server = os.getenv("PROXY_SERVER")
    proxy_user = os.getenv("PROXY_USER")
    proxy_pass = os.getenv("PROXY_PASS")
    
    proxy_config = None
    if proxy_server:
        proxy_config = {"server": proxy_server}
        if proxy_user and proxy_pass:
            proxy_config["username"] = proxy_user
            proxy_config["password"] = proxy_pass

    # Playwright Scaling: Check for remote Browserless container
    browserless_url = os.getenv("BROWSERLESS_URL")

    async with async_playwright() as p:
        if browserless_url:
            # Upgrade 2: Playwright Scaling (Connect to heavy remote browser cluster)
            browser = await p.chromium.connect_over_cdp(browserless_url)
        else:
            # Local fallback
            browser = await p.chromium.launch(
                headless=True,
                proxy=proxy_config,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--disable-infobars",
                    "--no-sandbox",
                    "--disable-dev-shm-usage"
                ]
            )
            
        context = await browser.new_context(
            viewport={"width": 1920, "height": 1080},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            locale="en-US",
            timezone_id="America/New_York",
            extra_http_headers={"Accept-Language": "en-US,en;q=0.9"}
        )
        page = await context.new_page()
        
        # Override webdriver property to evade bot detection
        await page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        try:
            if platform == "indeed":
                result = await apply_indeed(page, job_url, tailored_resume_path, settings)
            elif platform == "linkedin":
                result = await apply_linkedin(page, job_url, tailored_resume_path, settings)
            else:
                result = await apply_generic(page, job_url, tailored_resume_path, settings)

        except Exception as e:
            result = {"status": "error", "reason": str(e)}
        finally:
            await browser.close()

    return result