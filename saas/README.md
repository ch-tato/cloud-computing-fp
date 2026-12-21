# Linkwize: multi-tenant link shortener

Linkwize is a link-shortening service for multiple customers. Each customer registers and receives a separate workspace, and the links of one customer are not visible to another.

## Fulfilment of requirements
| Requirement | Implementation |
|---|---|
| Registration and per-customer data isolation | `app/app.py`: every query filters by the `tenant_id` held in the signed session. Verified by `tests/test_app.py::test_tenants_are_isolated`. |
| Runs on the PaaS with replicas | The application is stateless. All replicas use a shared database, configured through `DATABASE_URL`, and the same `SECRET_KEY`. The `X-Served-By` header identifies the replica that answered. |
| Health URL for the smoke test | `GET /health` checks the database and returns 503 if it is unavailable. |
| Usage per SaaS customer (metering) | `GET /usage` (see `usage-contract.json`); `GET /metrics` in JSON; `GET /metrics?format=text` for `vdc_meter.py` command metrics; `GET /api/usage` for the signed-in tenant. |
| Pipeline | `pipeline.yml` covers test, build, staging, production and rollback. |
| Deployment through the PaaS CLI only | `deploy.sh` |

## Running locally
```
pip install -r requirements.txt
python app/app.py          
```


## Configuration (environment variables)
| Variable | Description |
|---|---|
| `DATABASE_URL` | Database connection address. Use Postgres in the cluster; SQLite is intended for local use only. |
| `SECRET_KEY` | Must be identical on all replicas. |
| `METRICS_TOKEN` | Optional. Sent in the `X-Metrics-Token` header. |
| `USAGE_TOKEN` | Sent in the `X-Usage-Token` header for `GET /usage`. If it is not set, `/usage` responds with 401. |
| `APP_NAME` | The application name as it appears in `apps.json`. |
| `PORT` | The port on which the application listens. |

## Metering for vdc_meter.py
The `usage` table stores the number of requests and redirects per tenant per day. `/metrics?format=text` prints one `tenant_<id> <requests>` line for each customer. Ensure that the application-level usage report matches the router's request count.
