# Deploying LogSentinel (Week 16, Q1)

This guide runs the production profile (`docker-compose.prod.yml`) on one machine. It was
followed step by step from a fresh clone on the reference laptop (Windows 11, i7-13700H, 16 GB,
CPU only, Docker Desktop); the record of that run is in `docs/checks/week16.txt`.

## 1. What you need

| Item | Why | Notes |
|---|---|---|
| Docker Engine + Compose v2 (Docker Desktop on Windows/macOS) | runs Postgres, Redis, the API and the two workers | `docker compose version` |
| Ollama on the host | runs the language models | https://docs.ollama.com |
| Python 3.12 on the host (optional) | only for `scripts/send_sample.py`, `scripts/tail_send.py` and for building model artefacts | the stack itself needs no host Python |
| RAM: 16 GB | see the table below | 8 GB is untested |
| Disk: ~15 GB | ~11 GB of models, images, the database | plus 1.6 GB if you download HDFS for the sample |

**Memory budget (measured, docs/HARDWARE.md and `ollama ps`).** The analysis runs one model at a
time except SCOUT, which stays loaded for 10 minutes:

| Part | Resident memory |
|---|---|
| SCOUT `llama3.2:3b` (kept loaded) | 2.6 GB |
| DETECTIVE `qwen3:8b` (unloaded after each call) | 6.7 GB |
| JUDGE `gemma3:4b` (unloaded after each call) | 3.1 GB |
| Compose limits: db 1 GB, Redis 256 MB, API 1 GB (4 processes), worker 2 GB, analysis 1 GB | at most 5.3 GB |

Peak while DETECTIVE runs: about 2.6 + 6.7 + the stack's actual use (well under its limits). On a
16 GB laptop with a browser open this fits; on 8 GB use the smaller model column of the README
(not tested in this project).

**Ollama on the host or in a container?** On the host (the default here): the models are several
GB and are shared with other tools, Ollama uses all host cores directly, and GPU drivers (if any)
need no container setup. In a container: one `docker compose up` starts everything and the
models live in a volume, but you need GPU passthrough for speed and the image + models add ~11 GB
to the Compose project. On CPU both run at the same speed.

**Hosting.** A free cloud tier is very unlikely to run even one 7-8B model on CPU at a usable
speed; this project did not test any hosted deployment. VERIFY the CPU, RAM and time limits on
the provider's pricing page before relying on one. A local run plus a recorded demo is the
supported way to show the system.

## 2. First run

All commands from the repository root. `PROD` below stands for
`docker compose -f docker-compose.prod.yml --profile prod`.

**Step 1. Configuration.**

```
cp .env.example .env
```

Edit `.env`: set a real `POSTGRES_PASSWORD` (and the same password inside `DATABASE_URL`, which
only the host tools use), and a real `UI_SECRET`:

```
python -c "import secrets; print(secrets.token_hex(32))"
```

Every service (migrate, API and workers) refuses to start in production with no `UI_SECRET`, a short one, or the example value.
Keep `UI_COOKIE_SECURE=false` until a TLS reverse proxy is in front (section 4).

**Step 2. Models in Ollama.**

```
ollama pull llama3.2:3b
ollama pull qwen3:8b
ollama pull gemma3:4b
ollama pull nomic-embed-text
```

(`phi4-mini` is only needed if you turn SCRIBE back on with `SCRIBE_ENABLED=true`.) Licences:
docs/MODELS.md.

**Step 3. Anomaly-model artefacts.** The worker loads its models only from `models/registry/`,
which is not in git (it is built from the dataset). Either:

- **A. copy them** from the machine where you trained: the folders `models/registry/` and
  `models/lstm/` (about 1 MB), or
- **B. build them** (needs the HDFS data, docs/DATA.md, and about an hour on CPU):

  ```
  python -m venv .venv            # then activate it; install exactly as docs/REPRODUCE.md says:
  python -m pip install --no-deps -r requirements-lock.txt --extra-index-url https://download.pytorch.org/whl/cpu
  python -m pip install --no-deps -e .
  sha256sum -c --ignore-missing docs/data.sha256   # HDFS lines must say OK
  python ml/training/build_sessions.py --dataset HDFS
  python ml/training/build_features.py --dataset HDFS
  python ml/training/train_lstm.py --reproduce --seeds 0 --save-missing-weights --dataset HDFS
  python ml/training/export_models.py --dataset HDFS --version 1
  ```

**Step 4. Start the stack.**

```
PROD up -d --build
PROD ps
```

`migrate` runs the database migrations once and exits (`Exited (0)`); then `api`, `worker` and
`analysis` start. Check:

```
curl http://127.0.0.1:8000/health          # {"status":"ok","version":"..."}
curl http://127.0.0.1:8000/health/ready    # 200 when the database answers
```

**Step 5. Register the anomaly models** (inside the worker: the database has no host port).

```
PROD exec worker python scripts/register_models.py logreg:1 lstm:1 --activate
```

**Step 6. Load the runbooks** (embeds them through Ollama; about a minute).

```
PROD exec analysis python scripts/ingest_runbooks.py --no-export
```

**Step 7. Create an API key** (printed once; only its hash is stored).

```
PROD exec api python scripts/create_api_key.py --name demo
```

**Step 8. Send sample data and watch the first incident.** With the HDFS log downloaded to
`data/raw/HDFS_v1/HDFS.log` (docs/DATA.md):

```
python scripts/send_sample.py --lines 20000 --key <KEY>
```

The worker parses and scores the lines within a minute or two. A flagged session becomes an
incident once it has been quiet for 2 minutes (`INCIDENT_QUIET_SECONDS`), at the next detection
pass (every 60 s). Open http://127.0.0.1:8000/ui, log in with the key, and the incident is
listed as `pending`, then `analysing`; the analysis takes several minutes on CPU
(docs/PERFORMANCE.md). With Ollama stopped the incident still appears, with a deterministic
summary and a banner (docs/RELIABILITY.md).

The same through the API:

```
curl -H "X-API-Key: <KEY>" "http://127.0.0.1:8000/v1/incidents?limit=5"
```

**Step 9 (optional). Send logs continuously.** `send_sample.py` sends one slice and stops. A real
server keeps writing its log; `scripts/tail_send.py` follows such a file (like `tail -F`) and posts
new lines as they appear, one copy per server:

```
python scripts/tail_send.py --file /var/log/app.log --source web-1 --key <KEY>
```

It sends a batch when 500 lines are waiting or the oldest has waited 2 s, sends only complete
lines, and keeps its place in `<file>.tailsend.json`, so a restart skips nothing and sends
nothing twice (a batch is recorded before it is sent and resent unchanged after a crash, which
the API answers as a replay). 429 and 5xx answers and network errors are waited out; a wrong
key (401) or a refused request stops it with exit code 1. Rotation (a new file at the same path)
and truncation start again at the top of the new file; lines written to the old file after the
last read are not sent. `--once` sends what is there and exits; `--from-end` skips what a new
file already holds. The docstring lists every option.

To watch it live without a real server, let `scripts/write_demo_log.py` play one: it appends
real HDFS test-period lines to a file (default 200 per second).

```
python scripts/write_demo_log.py --out logs/demo.log --lines 6000          # terminal 1
python scripts/tail_send.py --file logs/demo.log --source demo-live --key <KEY>   # terminal 2
```

An off-the-shelf shipper (Fluent Bit, Vector, OpenTelemetry Collector) would need its
output reshaped into the ingest body (`source`, `idempotency_key`, `events[{ts, line}]`); none
was tested with LogSentinel. Run record of the sender against the production profile:
`docs/checks/tail_send_run.txt`.

## 3. Operating it

**Logs.** Every container logs JSON lines to stdout, rotated by Docker (10 MB x 5):
`PROD logs -f api analysis`.

**Upgrades.**

```
git pull
PROD build
PROD up -d          # migrate runs first; the API starts only if it succeeded
```

A new model version: export it as version 2 on the training machine, copy the folder, then
`register_models.py logreg:2 --activate`; the worker picks up the active version within one sweep
interval (30 s). Roll back by activating the old version.

**Backups.** Postgres holds everything that matters (events, incidents, feedback, keys, the
model registry). Redis holds only queues; lost jobs are found again by the sweepers.

```
PROD exec -T db pg_dump -U <POSTGRES_USER> -d <POSTGRES_DB> -Fc > logsentinel.dump
# restore into an empty database:
PROD exec -T db pg_restore -U <POSTGRES_USER> -d <POSTGRES_DB> --clean --if-exists < logsentinel.dump
```

Keep a copy of `models/registry/` with the dump (artefacts are checked against the SHA-256 stored
in the database before every load).

**Stopping.** `PROD down` keeps the data volumes; `PROD down -v` deletes them.

**Showing the home page on Vercel (optional).** Vercel can host the explainer page, not
LogSentinel itself: the API, the workers, PostgreSQL, Redis and the Ollama models need a machine
that keeps running. `site/` is a static copy of the home page, generated from the same templates
(on the copy, "Log in" and "Open the dashboard" point to the source code and to "Try it yourself").

1. After changing a template or the stylesheet, regenerate it: `python scripts/export_site.py`
   (tests/test_showcase_site.py fails while `site/` is out of date). Commit and push.
2. On vercel.com: **Add New → Project**, import the GitHub repository, set **Root Directory** to
   `site`, leave **Framework Preset** on "Other" with no build command, and press **Deploy**.
   Every push to `main` redeploys it.

`site/vercel.json` sends the app's security headers (no script, nothing from other sites, no
framing). Without a Vercel account: `cd site && python -m http.server 8020` shows the same page.

## 4. Security notes for a real deployment

- Ports are bound to 127.0.0.1. For any LAN or internet use, put a TLS reverse proxy (for
  example Caddy or nginx) in front of port 8000 and set `UI_COOKIE_SECURE=true`.
- The API runs 4 uvicorn processes (`API_WORKERS`). Clients that keep one connection open stick
  to one process (Week 15 load test: 12 of 20 connections on one process). The load targets were
  met anyway; spreading load evenly (for example several API containers behind a load-balancing
  proxy) was not tested in this project.
- Postgres and Redis have no published ports; containers run as uid 10001 with a read-only root
  filesystem, no new privileges and no Linux capabilities (except what the Postgres and Redis
  entrypoints need to switch user).
- Secrets come only from `.env` (git-ignored). Rotate an API key with
  `create_api_key.py --name new` then `--revoke <old id>`.
- Outbound network: besides Ollama on the host, the one outbound connection in the code is from
  the analysis worker to Hugging Face, to download the public Qwen3 `tokenizer.json` used to
  count prompt tokens (`app/llm/tokens.py`); LiteLLM's own price-list download is switched off
  (`LITELLM_LOCAL_MODEL_COST_MAP`, `app/llm/client.py`). No log data is sent. The file is cached
  in `/tmp/hf`, a tmpfs, so it is downloaded again after each restart of the container, and the
  log shows a harmless "You are sending unauthenticated requests to the HF Hub" warning. Without
  internet access the worker falls back to a deliberately high token estimate by design
  (post-release manual run, `docs/checks/demo_run.txt`).
- Threat model, OWASP LLM Top 10 mapping and known gaps: docs/SECURITY.md.

## 5. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `migrate` exits 1 (`PROD logs migrate` shows "UI_SECRET") and nothing else starts | every process refuses a missing, short or example secret in production: set a real one in `.env` (step 3) and run `PROD up -d` again |
| `/health/ready` is 503 | the database is not reachable yet: `PROD ps db`, `PROD logs db` |
| incidents stay `pending` | the analysis worker is not running or cannot reach Ollama: `PROD logs analysis`; check `ollama ps` on the host |
| incidents end as `fallback` | Ollama was unreachable or too slow for the 15-minute deadline; the summary is built by code |
| no incidents at all | no active model (step 5), or no session was flagged yet; check `GET /v1/models` |
