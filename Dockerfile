# TrialMatch AI web app: one container for Render or Hugging Face Spaces (plan1.1 S5.4).
# The databases stay on Supabase; configure everything with environment variables (see docs/DEPLOY.md).
# Nothing secret is baked in: .dockerignore is a whitelist, so .env, data/ and generated CSVs never enter the image.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATABASE_MODE=supabase \
    AI_PROVIDER=disabled \
    COOKIE_SECURE=true \
    TRUSTED_PROXY_HOPS=1 \
    PORT=8000

WORKDIR /srv/trialmatch
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app/ app/
COPY docs/reports/*.json docs/reports/

# Unprivileged user (uid 1000 also matches what Hugging Face Spaces expects). data/ holds only runtime scratch.
RUN useradd --create-home --uid 1000 trialmatch && mkdir -p data && chown trialmatch:trialmatch data
USER trialmatch

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT','8000'), timeout=4)"

# $PORT is set by Render (and can be set to 7860 on Hugging Face). Client IPs come from X-Forwarded-For via
# TRUSTED_PROXY_HOPS in the app, so uvicorn's own proxy-header rewriting is not used.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
