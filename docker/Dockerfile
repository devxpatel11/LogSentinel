# LogSentinel API image (B1). Build from the repository root:
#   docker build -f docker/Dockerfile -t logsentinel-api .

# Slim official Python base: small image, Debian packages, matches CI's Python 3.11.
FROM python:3.11-slim

# No .pyc files, unbuffered stdout (logs appear immediately), no pip cache in the layer.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Unprivileged user: a compromised process cannot modify the image or bind privileged ports.
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin app

# 1) Dependencies first. This layer is rebuilt only when pyproject.toml changes, not on every
#    code edit (layer caching). tomllib is in the standard library from Python 3.11.
COPY pyproject.toml ./
RUN python -c "import tomllib; d = tomllib.load(open('pyproject.toml', 'rb')); \
print('\n'.join(d['project']['dependencies']))" > /tmp/requirements.txt \
 && pip install -r /tmp/requirements.txt

# 2) Application code (changes often, so it comes after the dependency layer).
COPY README.md alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY scripts ./scripts
COPY configs ./configs
RUN pip install --no-deps .

USER app
EXPOSE 8000

# Healthcheck without curl (not in the slim image): Python's standard library is enough.
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
