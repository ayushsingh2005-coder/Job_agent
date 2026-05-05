"""
generic_form.py - Generic career page form filler
"""
import asyncio, random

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

    field_map = {
        "input[name*='first'], input[placeholder*='First']": personal["name"].split()[0],
        "input[name*='last'], input[placeholder*='Last']": personal["name"].split()[-1],
        "input[type='email'], input[name*='email']": personal["email"],
        "input[type='tel'], input[name*='phone']": personal["phone"],
        "input[name*='linkedin']": personal.get("linkedin", ""),
    }

    for sel, val in field_map.items():
        for s in sel.split(", "):
            el = await page.query_selector(s.strip())
            if el and val:
                v = await el.get_attribute("value")
                if not v:
                    await human_type(page, s.strip(), val)
                break

    fi = await page.query_selector("input[type='file']")
    if fi and resume_path:
        await fi.set_input_files(resume_path)
        await human_delay(1, 2)

    for txt in ["Submit", "Apply", "Send Application"]:
        b = await page.query_selector(f"button:has-text('{txt}')")
        if b:
            await b.click()
            await human_delay(2, 3)
            break

    return {"status": "applied", "platform": "generic"}