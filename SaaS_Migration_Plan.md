# SaaS Migration Plan (Multi-Tenant Architecture)

To implement **Upgrade 1 (User System)** and **Upgrade 2 (Queue Separation)**, the application must transition from a local SQLite-backed script into a distributed, multi-tenant web platform. Modifying your active SQLite database while the scheduler is running will cause database locks and corrupt your data. 

Follow this migration plan to execute the SaaS upgrade safely.

## Phase 1: Database Migration to PostgreSQL

Currently, your `jobs.db` has a single `applications` table. For SaaS, you must migrate to PostgreSQL (as provisioned in the new `docker-compose.yml`) and create a relational schema with `user_id` foreign keys.

### New Schema Structure:
```sql
-- 1. Users Table (Authentication)
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. User Configurations (Settings & Resume)
CREATE TABLE user_configs (
    user_id INT REFERENCES users(id) ON DELETE CASCADE,
    settings_json JSONB,
    master_resume_json JSONB,
    PRIMARY KEY (user_id)
);

-- 3. Applications Table (Now isolated per user)
CREATE TABLE applications (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id) ON DELETE CASCADE,
    company VARCHAR(255),
    job_title VARCHAR(255),
    platform VARCHAR(50),
    job_url TEXT,
    status VARCHAR(50),
    notes TEXT,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP
);
```

## Phase 2: User Authentication (Flask-Login / JWT)

In `dashboard/app.py`, replace the Basic Authentication with a secure session-based system.
1. `pip install flask-login werkzeug`
2. Update the API endpoints to use `@login_required`.
3. Modify all database queries to strictly filter by the logged-in user:
   ```python
   # DO THIS:
   query_db("SELECT * FROM applications WHERE user_id = ?", (current_user.id,))
   
   # NOT THIS (Data Leakage):
   query_db("SELECT * FROM applications")
   ```

## Phase 3: Distributed Queues (Celery + Redis)

Currently, `cron_job.py` uses `asyncio.Queue` which only exists in the server's RAM. If the server crashes, the queue is lost. Furthermore, `asyncio` runs in a single process, meaning one user's heavy tailoring workload could block another user's applications.

1. Configure **Celery** with the Redis broker provisioned in the `docker-compose.yml`.
   ```python
   from celery import Celery
   app = Celery('job_tasks', broker='redis://redis:6379/0')
   ```
2. Convert the Playwright workers into Celery Tasks:
   ```python
   @app.task(bind=True, rate_limit='10/m') # Rate limits per worker
   def apply_to_job_task(self, user_id, job_url, platform):
       # 1. Fetch user's settings_json from PostgreSQL
       # 2. Launch Playwright
       # 3. Apply
       # 4. Save to PostgreSQL
   ```
3. The "Scheduler" now simply discovers jobs and pushes them to Redis:
   ```python
   for job in discovered_jobs:
       apply_to_job_task.delay(user_id=1, job_url=job.url, platform=job.platform)
   ```

By implementing this architecture, you can spin up 50 separate Docker worker containers that all pull independently from the Redis queue, allowing you to serve thousands of users concurrently without IP bans or bottlenecking.
