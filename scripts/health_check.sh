#!/usr/bin/env bash
# scripts/health_check.sh — cumulative health check (masterbook Appendix B.2).
# Grows each week; run from repo root; save output to docs/checks/cumulative_weekNN.txt
set -u
# project interpreter: .venv on Windows or Linux/macOS, else whatever "python" is (override: PY=...)
if [ -z "${PY:-}" ]; then
  for c in .venv/Scripts/python.exe .venv/bin/python; do [ -x "$c" ] && PY=$c && break; done
  PY=${PY:-python}
fi
echo "== git ==";        git log -1 --oneline; git status --short | head
echo "== stack ==";      docker compose ps 2>&1 | head -20
echo "== api ==";        curl -s localhost:8000/health || echo "(api not running yet)"; echo
echo "== lint ==";       $PY -m ruff check . | tail -3
echo "== tests ==";      $PY -m pytest -q 2>&1 | tail -5
echo "== migrations =="; docker compose exec -T api alembic current 2>&1 | tail -3
echo "== data ==";       sha256sum -c docs/data.sha256 2>&1 | tail -3
echo "== ollama ==";     ollama list 2>&1 | head -10
echo "== parser =="; $PY ml/training/eval_parser.py --dataset HDFS --parser drain3 --quick; $PY ml/training/eval_parser.py --dataset HDFS --parser own --quick 2>&1 | tail -1
echo "== counts ==";   $PY scripts/verify_counts.py 2>&1 | tail -8
echo "== ledger ==";   $PY ml/evaluate.py --check-only
echo "== llm smoke ==";  $PY scripts/llm_smoke.py 2>&1 | grep -E "OK|FAIL|down-check" | tail -6   # from Week 9
echo "== e2e ==";        $PY scripts/run_e2e.py --n 3 --no-save 2>&1 | grep -E "^\||Final states|verified cause" | tail -9   # from Week 12
echo "== benchmark =="; $PY benchmark/score.py --report 2>&1 | grep -E "^\| test/|^Detection" | cut -c1-160; (cd data/benchmark && sha256sum -c SHA256SUMS 2>&1 | grep -c ": OK$")   # from Week 13: tables rebuilt from stored outputs, no model calls
git diff --quiet -I "Generated|generated_at" -- reports/benchmark/ && git checkout -q -- reports/benchmark/results.md reports/benchmark/results.json || echo "WARNING: rebuilt benchmark tables differ from the committed ones"   # leave the tree clean when only the timestamp changed
echo "== reproduce =="; $PY -c "import json; d = json.load(open('reports/reproduce/latest.json')); v = d.get('vs_previous_run', {}); print('last run', d['started'], 'ok', d['ok'], '| models', len(d['vs_ledger']), '| max |F1 - ledger|', max(r['abs_diff'] for r in d['vs_ledger'].values()), '| vs previous run', v.get('max_abs_diff'), 'within', v.get('within_tolerance'))"   # from Week 15: make reproduce takes ~9 min, so the check reads its last result
echo "== prod profile =="; UI_SECRET=placeholder-for-config-check-only-000000 docker compose -f docker-compose.prod.yml --profile prod config -q && echo "prod compose config OK"; $PY -m pytest -q -p no:cacheprovider tests/test_prod_compose.py 2>&1 | tail -1   # from Week 16: the production profile still parses and every prod process gets UI_SECRET
