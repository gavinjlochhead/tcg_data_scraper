FROM python:3.12-slim

# System deps for lxml / bs4
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc \
        libxml2-dev \
        libxslt-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Volume-mounted at runtime; create to avoid startup errors
RUN mkdir -p /app/output /app/instance

ENV FLASK_APP=wsgi:app
ENV OUTPUT_DIR=/app/output
ENV DATABASE_URL=sqlite:////app/instance/tcg.db
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

EXPOSE 5000

# Use gunicorn for production; one worker is sufficient for a single-user
# internal tool and avoids SQLite write contention.
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "1",\
     "--timeout", "300", "--log-level", "info", "wsgi:app"]
