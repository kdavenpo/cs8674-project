# Cost of one remote call, measured 2026-11-08

The cost of one remote call for the runtime estimate (DECISIONS 40): the time an HTTP call adds when code that ran in-process runs in another service.

## How it was measured

| | |
|---|---|
| Machine | the load-test laptop (Windows 11, i7-1370P; see `docs/ENVIRONMENT.md`) |
| Target | the `vets` service from the frozen code (tag `freeze-2026-10-18`, jar rebuilt with `mvnw -q -pl spring-petclinic-vets-service -am package -DskipTests`), run with `java -jar … --spring.profiles.active=production,subject` on port 8083, with the shared MySQL database up (`docker compose -f subject-system-compose.yml up -d`) |
| Client | `load/remote_call_cost.py`: Python `http.client`, one reused connection, calls one after another |
| Calls | 200 warm-up, then 2,000 timed, to each path |

```
python -m load.remote_call_cost data/dynamic/2026-11-08-remote-call --also /vets
```

## Result

| Path | Median (ms) | Mean | p95 | p99 | Min | Max |
|---|---|---|---|---|---|---|
| `GET /actuator/info` (the cost used) | **0.473** | 0.727 | 1.431 | 2.428 | 0.200 | 23.8 |
| `GET /vets` (for comparison) | 0.324 | 0.503 | 0.588 | 1.860 | 0.164 | 26.3 |

The cost of one remote call is the median of `GET /actuator/info`: **0.473 ms**. `GET /vets` came out faster: with the `production` profile its result is cached, while the actuator endpoint passes through more framework code. Both are well under a millisecond on loopback.

With this cost, `python -m analysis.runtime data/project.db 2026-10-25-run1 data/dynamic/2026-11-08-remote-call/summary.json` gives the estimated p95, traffic-weighted: C0 60.9 ms, C1 62.2 ms, C2 62.5 ms.

## Files

| File | What |
|---|---|
| `summary.json` | the statistics above; `call_ms` is the cost the runtime estimate reads |
| `samples.csv` | every timed call: path, call number, milliseconds |
