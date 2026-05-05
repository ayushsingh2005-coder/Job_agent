"""
track_jobs.py
-------------
SQLite database for logging every application.
Stores company, title, platform, status, timestamps.
"""

import aiosqlite
import hashlib
from pathlib import Path
from datetime import datetime

DB_PATH = Path(__file__).parent.parent.parent / "database" / "jobs.db"


# ─────────────────────────────────────────
# SETUP
# ─────────────────────────────────────────

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS applications (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                idempotency_key TEXT UNIQUE,
                company     TEXT NOT NULL,
                job_title   TEXT NOT NULL,
                platform    TEXT NOT NULL,
                job_url     TEXT,
                status      TEXT DEFAULT 'applied',
                notes       TEXT,
                resume_path TEXT,
                applied_at  TEXT DEFAULT (datetime('now')),
                updated_at  TEXT DEFAULT (datetime('now'))
            )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_status ON applications(status)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_company ON applications(company)")
        await db.commit()


# ─────────────────────────────────────────
# TOOLS
# ─────────────────────────────────────────

async def log_application(
    company: str,
    job_title: str,
    platform: str,
    job_url: str,
    status: str = "applied",
    notes: str = "",
    resume_path: str = ""
) -> dict:
    await init_db()
    
    # 1. Generate Idempotency Key (Hash of URL/Job to prevent duplicates)
    idemp_str = f"{platform}_{company}_{job_title}_{job_url}"
    idemp_key = hashlib.md5(idemp_str.encode()).hexdigest()

    async with aiosqlite.connect(DB_PATH) as db:
        # 2. Strict Database Transaction to prevent race conditions from Parallel Workers
        await db.execute("BEGIN IMMEDIATE")
        try:
            cursor = await db.execute(
                "SELECT id FROM applications WHERE idempotency_key = ?", (idemp_key,)
            )
            existing = await cursor.fetchone()
            if existing:
                await db.rollback()
                return {"status": "duplicate", "message": "Already applied to this job", "id": existing[0]}

            cursor = await db.execute("""
                INSERT INTO applications (idempotency_key, company, job_title, platform, job_url, status, notes, resume_path)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (idemp_key, company, job_title, platform, job_url, status, notes, resume_path))
            await db.commit()
            last_id = cursor.lastrowid
        except Exception as e:
            await db.rollback()
            raise e

    return {
        "status": "logged",
        "id": last_id,
        "company": company,
        "job_title": job_title,
        "platform": platform,
        "applied_at": datetime.now().strftime("%Y-%m-%d %H:%M")
    }


async def get_applications(status: str = None, limit: int = 50) -> dict:
    await init_db()

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        if status:
            cursor = await db.execute(
                "SELECT * FROM applications WHERE status = ? ORDER BY applied_at DESC LIMIT ?",
                (status, limit)
            )
        else:
            cursor = await db.execute(
                "SELECT * FROM applications ORDER BY applied_at DESC LIMIT ?",
                (limit,)
            )

        rows = await cursor.fetchall()
        apps = [dict(row) for row in rows]

    return {"total": len(apps), "applications": apps}


async def get_stats() -> dict:
    await init_db()

    async with aiosqlite.connect(DB_PATH) as db:
        # Total by status
        cursor = await db.execute("""
            SELECT status, COUNT(*) as count FROM applications GROUP BY status
        """)
        status_rows = await cursor.fetchall()

        # Total by platform
        cursor = await db.execute("""
            SELECT platform, COUNT(*) as count FROM applications GROUP BY platform
        """)
        platform_rows = await cursor.fetchall()

        # Today's count
        cursor = await db.execute("""
            SELECT COUNT(*) FROM applications WHERE DATE(applied_at) = DATE('now')
        """)
        today = (await cursor.fetchone())[0]

        # This week
        cursor = await db.execute("""
            SELECT COUNT(*) FROM applications
            WHERE applied_at >= datetime('now', '-7 days')
        """)
        this_week = (await cursor.fetchone())[0]

    return {
        "today": today,
        "this_week": this_week,
        "by_status": {row[0]: row[1] for row in status_rows},
        "by_platform": {row[0]: row[1] for row in platform_rows},
        "total": sum(row[1] for row in status_rows)
    }


async def update_application_status(job_id: int, status: str, notes: str = "") -> dict:
    await init_db()

    valid = ["applied", "viewed", "interview", "rejected", "offer", "withdrawn"]
    if status not in valid:
        return {"error": f"Invalid status. Use one of: {valid}"}

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            UPDATE applications
            SET status = ?, notes = ?, updated_at = datetime('now')
            WHERE id = ?
        """, (status, notes, job_id))
        await db.commit()

    return {"status": "updated", "job_id": job_id, "new_status": status}