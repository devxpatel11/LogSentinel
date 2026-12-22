# LogSentinel API image (B1). Build from the repository root:
#   docker build -f docker/Dockerfile -t logsentinel-api .

# Slim official Python base: small image, Debian packages. 3.12 = the laptop Python that trains and
# exports the model artefacts (I2: numpy 2.5 needs 3.12; a pickle should load where it was saved).
FROM python:3.12-slim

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

# 1b) Inference dependencies, only for the worker image (I2): the worker scores sessions with the
#     registered models (scikit-learn via joblib, PyTorch CPU). The API never imports them, so its
#     image stays small. CPU-only torch wheel: no CUDA libraries (~4x smaller). Versions pinned
#     to the ones the artefacts were exported with (meta.json "libraries"): a pickle is only
#     guaranteed to load correctly with the scikit-learn version that wrote it, so the loader
#     refuses a mismatch.
ARG INSTALL_ML=0
RUN if [ "$INSTALL_ML" = "1" ]; then \
      pip install "torch==2.15.0" --index-url https://download.pytorch.org/whl/cpu \
   && pip install "numpy==2.5.5" "scipy==1.18.1" "scikit-learn==1.9.1" ; \
    fi

# 1c) LLM client dependencies, only for the analysis-worker image (Week 16 production profile):
#     the [llm] extra of pyproject.toml (LiteLLM pinned exactly there, see the supply-chain note).
ARG INSTALL_LLM=0
RUN if [ "$INSTALL_LLM" = "1" ]; then \
      python -c "import tomllib; d = tomllib.load(open('pyproject.toml', 'rb')); \
print('\n'.join(d['project']['optional-dependencies']['llm']))" > /tmp/llm.txt \
   && pip install -r /tmp/llm.txt ; \
    fi

# 2) Application code (changes often, so it comes after the dependency layer).
COPY README.md alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY scripts ./scripts
COPY configs ./configs
COPY runbooks ./runbooks
RUN pip install --no-deps .

USER app
EXPOSE 8000

# Healthcheck without curl (not in the slim image): Python's standard library is enough.
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
