# Cargo Tracking: C3 deployed, against its estimate (RQ2), 2026-11-22

C3 (`moves/cargo_c3.csv`) deployed as five services and the starting system (C0) in the same setup, each run three times, alternating (DECISIONS 65). Produced by:

```
python -m analysis.deployment data/cargo.db C3 data/dynamic/2026-11-08-remote-call/summary.json data/dynamic/2026-11-22-remote-call-docker/summary.json \
    --baseline data/dynamic/2026-11-22-cargo-c0-docker-run1 data/dynamic/2026-11-22-cargo-c0-docker-run2 data/dynamic/2026-11-22-cargo-c0-docker-run3 \
    --deployed data/dynamic/2026-11-22-cargo-c3-docker-run1 data/dynamic/2026-11-22-cargo-c3-docker-run2 data/dynamic/2026-11-22-cargo-c3-docker-run3
```

## Setup

| | |
|---|---|
| Code | C3: `kdavenpo/dddsample-core`, branch `c3-deployment` (one jar wired per service, DECISIONS 65 A). C0: branch `c0-deployment` (`subject-system` plus the `java.time` line) |
| Containers | HSQLDB server, ActiveMQ Classic 6.1.2, nginx router; 1 CPU and 768 MB each. C3 adds a seed step |
| Load | `load/locustfile_cargo.py` (DECISIONS 54), 10 users, 10 minutes, after a 1-minute warm-up not kept; about 2,990 requests per run, no failures in any run |
| Latency | each endpoint's p95 from the front service's access log (Tomcat's time to serve the request), as for the estimate's baseline; the router's hop is outside it |
| Cost of one call | 0.473 ms, fixed before (localhost, 2026-11-08); 1.268 ms between containers, measured as a diagnostic (`data/dynamic/2026-11-22-remote-call-docker`) |

## Remote calls per request, C3 beyond C0 (counted against measured)

| Endpoint | Requests | Counted | Measured |
|---|---|---|---|
| `POST /admin/assignItinerary` | 1014 | 6 | 12.37 |
| `POST /admin/changeDestination` | 541 | 4 | 4.00 |
| `ANY /admin/list` | 1383 | 0 | 0.00 |
| `ANY /admin/pickNewDestination` | 498 | 2 | 2.00 |
| `POST /admin/register` | 1262 | 3 | 3.00 |
| `ANY /admin/registration` | 553 | 1 | 1.00 |
| `ANY /admin/selectItinerary` | 1842 | 5 | 35.99 |
| `ANY /admin/show` | 1866 | 0 | 0.00 |
| `GET /api/track/{trackingId}` | 2540 | 0 | 0.00 |
| `POST /handlingReport` | 2805 | 0 | 0.00 |
| `POST /track` | 2628 | 2 | 2.00 |
| `GET /track` | 948 | 0 | 0.00 |
| **Per request, traffic-weighted** | | **1.57** | **5.12** |

Behind a queue, per request: counted 1.09, measured 1.02.
Rank correlation (Spearman), counted against measured, over 12 endpoints: 0.99

## Added latency, p95 (ms): C3 minus C0, mean of 3 and 3 runs

| Endpoint | C0 p95 (runs) | C3 p95 (runs) | Measured added | Estimated (0.473 ms) | Estimated (1.268 ms) | Measured calls x 1.268 ms |
|---|---|---|---|---|---|---|
| `POST /admin/assignItinerary` | 19.6 (20/19/20) | 57.7 (56/57/60) | +38.1 | +2.84 | +7.61 | +15.69 |
| `POST /admin/changeDestination` | 12.9 (13/13/13) | 25.0 (26/24/24) | +12.1 | +1.89 | +5.07 | +5.07 |
| `ANY /admin/list` | 81.6 (85/74/85) | 79.1 (81/73/84) | -2.5 | +0.00 | +0.00 | +0.00 |
| `ANY /admin/pickNewDestination` | 10.8 (10/11/11) | 19.6 (20/19/20) | +8.8 | +0.95 | +2.54 | +2.54 |
| `POST /admin/register` | 12.0 (11/12/13) | 20.8 (20/21/22) | +8.8 | +1.42 | +3.81 | +3.81 |
| `ANY /admin/registration` | 8.2 (8/9/8) | 14.4 (14/15/14) | +6.2 | +0.47 | +1.27 | +1.27 |
| `ANY /admin/selectItinerary` | 32.5 (34/32/32) | 135.5 (139/124/143) | +103.0 | +2.37 | +6.34 | +45.66 |
| `ANY /admin/show` | 9.5 (9/10/10) | 9.4 (10/9/9) | -0.0 | +0.00 | +0.00 | +0.00 |
| `GET /api/track/{trackingId}` | 10.2 (10/11/10) | 9.4 (9/9/10) | -0.8 | +0.00 | +0.00 | +0.00 |
| `POST /handlingReport` | 25.0 (24/25/26) | 28.3 (27/29/29) | +3.3 | +0.00 | +0.00 | +0.00 |
| `POST /track` | 12.6 (12/13/13) | 23.2 (22/23/24) | +10.6 | +0.95 | +2.54 | +2.54 |
| `GET /track` | 2.9 (3/3/3) | 4.5 (4/5/5) | +1.6 | +0.00 | +0.00 | +0.00 |
| **Traffic-weighted** | 20.9 | 37.0 | **+16.1** | **+0.74** | +1.99 | +6.50 |

Rank correlation (Spearman), estimated against measured added latency: 0.94
Error per endpoint (measured - estimated, ms): median +6.5, range -2.5 to +100.6

## Findings

1. **The count is right where it can be, and wrong in loops.** Five of the seven endpoints with remote calls make exactly the counted number on every request (change destination, pick new destination, register, registration, POST /track). The two routing pages make far more: select itinerary 36 against 5 counted, assign itinerary 12.4 against 6, because the routing code looks up a location for each leg of each route candidate inside a loop, which the static count treats as one call (report §14.4, threat 12a). Per request, the measured calls are 3.3 times the counted ones; the ranking of endpoints is almost exact (Spearman 0.99). Behind the queue, counted and measured agree closely (1.09 against 1.02).
2. **The estimate ranks the endpoints but misses the size by a factor of about 20.** Estimated added latency +0.74 ms per request against +16.1 ms measured; Spearman 0.94 across endpoints. Endpoints with no remote calls add nothing measurable (within ±3 ms).
3. **Most of the gap is the cost of a call, not only the count.** With the measured counts and the cost between containers, the estimate rises to +6.5 ms, still well short of +16.1. Where the count is exact, each remote call adds about 3–6 ms, against 1.27 ms for an empty call: the calls carry domain objects as JSON (a cargo with its itinerary and voyages' schedules is about 48 KB), so serialization and the work of loading the full object dominate.
4. **Decomposing the error:** about ×2.7 from running between containers rather than on localhost (0.473 → 1.268 ms), ×3.3 from calls in loops, and the rest (about ×2.5) from payload: each factor is an assumption of the estimate (threats 12a, 19a, 21f) that the deployment measured.
