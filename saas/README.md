# Linkwize: multi-tenant link shortener (SaaS, Part 2)

Customers sign up, each gets a workspace, and their links are kept apart.

## How the requirements are met
| Requirement | Where |
|---|---|
| Sign-up, data kept apart per customer | `app/app.py`: every query filters `tenant_id` from the signed session; `tests/test_app.py::test_tenants_are_isolated` |
| Runs on the PaaS with replicas | Stateless; shared DB via `DATABASE_URL`; same `SECRET_KEY` on all replicas; `X-Served-By` header shows the replica |
| Health URL for smoke test | `GET /health` (checks the DB, 503 if down) |
| Usage per SaaS customer (metering) | `GET /metrics` JSON, `GET /metrics?format=text` for `vdc_meter.py` command metrics; `GET /api/usage` per tenant |
| Pipeline | `pipeline.yml` (test, build, staging, production, rollback) |
| Deploy with PaaS CLI only | `deploy.sh` |

## Run locally
```
pip install -r requirements.txt
python app/app.py            # http://localhost:8000 , SQLite file by default
python -m pytest -q
```

## Rehearse the cluster setup locally (Docker)
```
./local-test.sh up 2     # Postgres + 2 replicas on ports 8080, 8081
./local-test.sh status
./local-test.sh down
```
Sign up on 8080, then open 8081: you stay logged in and see the same links. That proves
the replicas share state. In the cluster, run Postgres as one container in your tenant,
and pass its address as `DATABASE_URL` (`postgresql+psycopg2://user:pass@host:5432/db`).

## Settings (env)
`DATABASE_URL` (use Postgres in the cluster; SQLite is for local only),
`SECRET_KEY` (identical on all replicas), `METRICS_TOKEN` (optional, header `X-Metrics-Token`), `USAGE_TOKEN` (header `X-Usage-Token` for `GET /usage`; without it `/usage` answers 401), `APP_NAME` (the name in `apps.json`), `PORT`.

## Metering for vdc_meter.py
Per-tenant requests and redirects per day are stored in the `usage` table.
`/metrics?format=text` prints `tenant_<id> <requests>` lines, one per customer.
Make sure the usage report at app level matches the router request count.

## Before the demo
- Point `DATABASE_URL` at one Postgres container shared by all replicas. Replicas with SQLite would each hold different data.
- Put the Google Fonts link in `base.html` behind your own static copy if the cluster has no internet.
