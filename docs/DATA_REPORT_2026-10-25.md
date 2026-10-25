# Data report, 2026-10-25

Katie Davenport. Oct 25 milestone: the system under load, and the data in one SQLite database.

## What was built

- **Schema:** the full §10 data model, eleven tables (`db/schema.sql`).
- **Static loader** (`loader/load_static.py`): reads the Oct 18 analyzer snapshot and the bytecode capture of the frozen code into nodes, edge facts and endpoint reach, applying freeze memo §5 and its addenda (§9, §10) and the choices in `docs/DECISIONS.md`.
- **Load test:** one 10-minute Locust run of both services on the shared database (`load/locustfile.py`, profile in DECISIONS 12).
- **Dynamic loader** (`loader/load_dynamic.py`): reads the run's access logs into `endpoint_load` (DECISIONS 13) and cross-checks Actuator's endpoint list.
- **Report** (`loader/report.py`): the counts below.

The database is not committed; it is rebuilt from the committed data in three commands (README, Usage). 31 tests pass.

## Rows per table

| Table | Rows | |
|---|---|---|
| `node` | 172 | 2 services, 20 classes (7 of them entities), 127 methods, 16 endpoints, 7 tables |
| `edge_fact` | 157 | static: 77 `calls`, 51 `uses`, 17 `persists`, 5 `references`, 7 `extends` |
| `endpoint_reach` | 256 | 126 class rows, 130 method rows |
| `endpoint_load` | 16 | run `2026-10-25-run1`, one row per endpoint |
| `endpoint_call` | 0 | deferred feature (Future Work) |
| `decomposition`, `decomp_parent`, `cluster`, `assignment`, `metric_result`, `annotation` | 0 | filled from Nov 1 |

Where each signal lives: static evidence is in `edge_fact`; dynamic evidence is `endpoint_load` (traffic) with `endpoint_reach` (which classes each endpoint reaches), from which the dynamic weight is computed when the graph is built (design §10: weights are not stored); the domain graph is the static graph filtered to entities and their `references` and `extends` edges (design §9.3).

## Endpoint coverage, run 2026-10-25-run1

2,936 requests in 10 minutes (14:04:15–14:14:14 EDT), 0 Locust failures, 68.5 % reads and 31.5 % writes.

| Endpoint | Requests | Share | Errors | p95 ms | Classes reached |
|---|---:|---:|---:|---:|---:|
| `GET /` | 118 | 4.0 % | 0 | 7.4 | 1 |
| `GET /oups` | 36 | 1.2 % | 36 | 14.2 | 1 |
| `GET /owners` | 572 | 19.5 % | 0 | 156.3 | 10 |
| `GET /owners/find` | 114 | 3.9 % | 0 | 11.8 | 8 |
| `GET /owners/new` | 65 | 2.2 % | 0 | 9.3 | 8 |
| `GET /owners/{ownerId}` | 575 | 19.6 % | 0 | 51.4 | 8 |
| `GET /owners/{ownerId}/edit` | 66 | 2.2 % | 0 | 31.3 | 8 |
| `GET /owners/{ownerId}/pets/new` | 49 | 1.7 % | 0 | 40.1 | 10 |
| `GET /owners/{ownerId}/pets/{petId}/edit` | 55 | 1.9 % | 0 | 49.7 | 10 |
| `GET /owners/{ownerId}/pets/{petId}/visits/new` | 63 | 2.1 % | 0 | 27.2 | 9 |
| `POST /owners/new` | 204 | 6.9 % | 0 | 26.2 | 9 |
| `POST /owners/{ownerId}/edit` | 122 | 4.2 % | 0 | 41.8 | 9 |
| `POST /owners/{ownerId}/pets/new` | 190 | 6.5 % | 0 | 63.7 | 11 |
| `POST /owners/{ownerId}/pets/{petId}/edit` | 137 | 4.7 % | 0 | 61.0 | 11 |
| `POST /owners/{ownerId}/pets/{petId}/visits/new` | 272 | 9.3 % | 0 | 55.9 | 9 |
| `GET /vets` (vets service) | 298 | 10.1 % | 0 | 6.7 | 4 |

Errors are responses with status 400 or above; the only ones are `GET /oups`'s deliberate 500s. p95 is server-side, from the access logs.

**Coverage:** 16 of 16 endpoints exercised; 20 of 20 classes reached by an exercised endpoint (COV = 1.0).

## Findings

- **The log counts equal Locust's exactly** (clinic-core 2,638, vets 298), so each service's log is a complete record of its traffic.
- **Actuator's endpoint list matches the 16 endpoints found in the code**, by method, path and controller.
- **Modification B is visible at runtime.** `GET /owners` has a p95 of 156 ms against 51 ms for a single owner's page, from one visits query per listed owner. The static graph sees one call; the run sees the cost.
- **The two services are linked in the static graph only through the shared `vets` table** (DECISIONS 10); no call crosses them.
- **Most clinic-core endpoints reach 8–11 of the same classes**, because loading an owner loads its pets, visits and vets eagerly. The dynamic graph will be dense, and traffic, not reach, is what has to separate C2 from C1 (threats #13a, #19).
- **Sellami's analyzer needed five corrections** (threat 11a); the compiled classes supply each directly, recorded as future work.

## Changes from the plan

- The **jdeps cross-check** (memo §5.5) moves to the Nov 15 milestone; its input is already captured (`data/bytecode/2026-10-25/`).
- **Added:** the receiver correction from the bytecode (memo §9) and the endpoint-reach rules (memo §10), both before any clustering run.
- Optional features moved to Future Work (plan, updated 10/25).

## Next: Nov 1

Build the static, dynamic and domain graphs over the one class node set; run Leiden, Louvain and HDBSCAN; compute SM, ICP, IFN, COV and the C1–C2 Jaccard; report the go / no-go.
