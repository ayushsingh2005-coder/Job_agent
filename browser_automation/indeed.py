"""
indeed.py - Indeed Easy Apply automation
"""
import asyncio, random, json
from pathlib import Path

async def human_delay(a=1.0, b=3.0):
    await asyncio.sleep(random.uniform(a, b))

async def human_type(page, selector, text):
    await page.click(selector)
    await human_delay(0.2, 0.5)
    for char in text:
        await page.type(selector, char, delay=random.randint(60, 140))

async def apply(page, job_url: str, resume_path: str, personal: dict) -> dict:
    await page.goto(job_url)
    await human_delay(2, 4)

    btn = await page.query_selector("button[id*='apply'], .jobsearch-IndeedApplyButton")
    if not btn:
        return {"status": "failed", "reason": "No apply button found"}
    await btn.click()
    await human_delay(2, 3)

    for _ in range(8):
        # Upload resume
        fi = await page.query_selector("input[type='file']")
        if fi and resume_path:
            await fi.set_input_files(resume_path)
            await human_delay(1, 2)

        # Fill fields
        fields = {
            "input[name='name.first'], input[id*='firstName']": personal["name"].split()[0],
            "input[name='name.last'], input[id*='lastName']": personal["name"].split()[-1],
            "input[type='email']": personal["email"],
            "input[type='tel']": personal["phone"],
        }
        for sel, val in fields.items():
            for s in sel.split(", "):
                el = await page.query_selector(s.strip())
                if el:
                    v = await el.get_attribute("value")
                    if not v:
                        await human_type(page, s.strip(), val)
                    break

        await human_delay(1, 2)
        done = False
        for txt in ["Continue", "Next", "Submit", "Apply"]:
            b = await page.query_selector(f"button:has-text('{txt}')")
            if b:
                await b.click()
                await human_delay(2, 3)
                if txt in ["Submit", "Apply"]:
                    done = True
                break
        if done:
            break

    return {"status": "applied", "platform": "indeed"}