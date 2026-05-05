"""
linkedin.py - LinkedIn Easy Apply automation
"""
import asyncio, random, os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).parent.parent / ".env")

async def human_delay(a=1.0, b=3.0):
    await asyncio.sleep(random.uniform(a, b))

async def human_type(page, selector, text):
    await page.click(selector)
    await human_delay(0.2, 0.5)
    for char in text:
        await page.type(selector, char, delay=random.randint(60, 140))

async def login(page):
    await page.goto("https://www.linkedin.com/login")
    await human_delay(2, 3)
    email_el = await page.query_selector("#username")
    if email_el:
        await human_type(page, "#username", os.getenv("LINKEDIN_EMAIL", ""))
        await human_type(page, "#password", os.getenv("LINKEDIN_PASSWORD", ""))
        await page.click("button[type='submit']")
        await human_delay(3, 5)

async def apply(page, job_url: str, resume_path: str, personal: dict) -> dict:
    await login(page)
    await page.goto(job_url)
    await human_delay(2, 4)

    btn = await page.query_selector("button.jobs-apply-button")
    if not btn:
        return {"status": "failed", "reason": "Not an Easy Apply job"}
    await btn.click()
    await human_delay(2, 3)

    for _ in range(10):
        fi = await page.query_selector("input[type='file']")
        if fi and resume_path:
            await fi.set_input_files(resume_path)
            await human_delay(1, 2)

        ph = await page.query_selector("input[id*='phoneNumber']")
        if ph:
            v = await ph.get_attribute("value")
            if not v:
                await human_type(page, "input[id*='phoneNumber']", personal["phone"])

        await human_delay(1, 2)
        submitted = False
        for txt in ["Submit application", "Review", "Next"]:
            b = await page.query_selector(f"button:has-text('{txt}')")
            if b:
                await b.click()
                await human_delay(2, 3)
                if txt == "Submit application":
                    submitted = True
                break
        if submitted:
            break

    return {"status": "applied", "platform": "linkedin"}