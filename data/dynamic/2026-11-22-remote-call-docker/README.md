# Cost of one call between containers, measured 2026-11-22

A diagnostic for the deployment (DECISIONS 65, choice 5), not the cost the estimate uses (0.473 ms, `../2026-11-08-remote-call`).

| | |
|---|---|
| Target | C3's `service-0` (branch `c3-deployment`), `GET /dddsample/internal/ping`, which does no work |
| Client | `load/remote_call_cost.py` in a `python:3.12.8-slim` container on the Compose network (1 CPU, 768 MB), one reused connection, 200 warm-up calls then 2,000 timed |

```
docker run --rm --network cargo-c3_default --cpus 1 -m 768m -v "${PWD}:/w" -w /w python:3.12.8-slim python -m load.remote_call_cost data/dynamic/2026-11-22-remote-call-docker --url http://service-0:8080 --path /dddsample/internal/ping
```

Result: median **1.268 ms** (mean 1.840, p95 4.177, p99 11.630), 2.7 times the cost on localhost.
