FROM mcr.microsoft.com/playwright/python:v1.42.0-jammy

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Additional dependencies for SaaS scaling
RUN pip install gunicorn psycopg2-binary redis celery flask-login

COPY . .

# Default to running the dashboard
CMD ["gunicorn", "--bind", "0.0.0.0:80", "dashboard.app:app"]
