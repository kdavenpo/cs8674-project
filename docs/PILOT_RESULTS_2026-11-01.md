# PetClinic pilot results, 2026-11-01

Katie Davenport

Results of steps 1a–1d on the PetClinic pilot. This document lists results only; the interpretation follows at the end.

## Setup

| | |
|---|---|
| System | Spring PetClinic, two services: clinic-core and vets (frozen code, tag `freeze-2026-10-18`) |
| Static data | Analyzer snapshot 2026-10-18, receivers from the compiled classes (bytecode 2026-10-25) |
| Dynamic data | Locust run `2026-10-25-run1`: 2,936 requests, 16 endpoints, all exercised |
| Nodes | 30: 16 endpoints and 14 classes (each controller replaced by its endpoints; DECISIONS 27, 29) |
| Static graph | 58 weighted pairs (Filippone et al.'s edge-type weights) |
| Dynamic graph | 166 weighted pairs (traffic-weighted co-reach) |
| Algorithm | Leiden: modularity, resolution 1.0, iterate until stable, seed 42 (memo §3); superclasses placed with most of their subclasses (DECISIONS 2) |
| Metrics | SM and ICP on both graphs; Jaccard C1–C2 (cut-off 0.35); controllers split; resolution sweep (DECISIONS 30) |
| Code | `analysis/graphs.py`, `analysis/cluster.py`, `analysis/metrics.py`, `analysis/runtime.py` |

To reproduce:
```
python -m loader.load_static data/static/2026-10-18 data/bytecode/2026-10-25 data/project.db
python -m loader.load_dynamic data/dynamic/2026-10-25-run1 data/project.db
python -m analysis.cluster data/project.db 2026-10-25-run1
python -m analysis.metrics data/project.db 2026-10-25-run1
python -m analysis.runtime data/project.db 2026-10-25-run1
```

## Decompositions

Endpoint paths are shown without their service; `Vet (clinic-core)` and `Vet (vets)` are the two `Vet` classes.

### C0: starting system (2 services)

| | Members |
|---|---|
| 0 (clinic-core) | `GET /`, `GET /oups`, `GET /owners`, `GET /owners/find`, `GET /owners/new`, `GET /owners/{ownerId}`, `GET /owners/{ownerId}/edit`, `GET /owners/{ownerId}/pets/new`, `GET /owners/{ownerId}/pets/{petId}/edit`, `GET /owners/{ownerId}/pets/{petId}/visits/new`, `POST /owners/new`, `POST /owners/{ownerId}/edit`, `POST /owners/{ownerId}/pets/new`, `POST /owners/{ownerId}/pets/{petId}/edit`, `POST /owners/{ownerId}/pets/{petId}/visits/new`, BaseEntity, NamedEntity, Person, Owner, OwnerRepository, Pet, PetType, PetTypeFormatter, PetValidator, Visit, Vet (clinic-core) |
| 1 (vets) | `GET /vets`, Specialty, Vet (vets), VetRepository |

### C1: Leiden, static graph (6 services)

Same partition under 10 of 10 other seeds. Superclasses moved after Leiden: NamedEntity, Person, BaseEntity.

| | Members |
|---|---|
| 0 | `GET /owners`, `GET /owners/find`, `GET /owners/new`, `GET /owners/{ownerId}`, `GET /owners/{ownerId}/edit`, `GET /owners/{ownerId}/pets/new`, `GET /owners/{ownerId}/pets/{petId}/edit`, `POST /owners/new`, `POST /owners/{ownerId}/edit`, BaseEntity, Person, Owner, OwnerRepository |
| 1 | `POST /owners/{ownerId}/pets/new`, `POST /owners/{ownerId}/pets/{petId}/edit`, NamedEntity, Pet, PetType, PetTypeFormatter, PetValidator |
| 2 | `GET /owners/{ownerId}/pets/{petId}/visits/new`, `POST /owners/{ownerId}/pets/{petId}/visits/new`, Visit, Vet (clinic-core) |
| 3 | `GET /vets`, Specialty, Vet (vets), VetRepository |
| 4 | `GET /` |
| 5 | `GET /oups` |

### C2: Leiden, dynamic graph (6 services)

Same partition under 10 of 10 other seeds. Superclasses moved after Leiden: NamedEntity, Person.

| | Members |
|---|---|
| 0 | `GET /owners/find`, `GET /owners/new`, `GET /owners/{ownerId}`, `GET /owners/{ownerId}/edit`, `GET /owners/{ownerId}/pets/{petId}/visits/new`, `POST /owners/new`, `POST /owners/{ownerId}/edit`, `POST /owners/{ownerId}/pets/{petId}/visits/new`, BaseEntity, NamedEntity, Person, Owner, OwnerRepository, Pet, PetType, PetTypeFormatter, Visit, Vet (clinic-core) |
| 1 | `GET /owners/{ownerId}/pets/new`, `GET /owners/{ownerId}/pets/{petId}/edit`, `POST /owners/{ownerId}/pets/new`, `POST /owners/{ownerId}/pets/{petId}/edit`, PetValidator |
| 2 | `GET /vets`, Specialty, Vet (vets), VetRepository |
| 3 | `GET /` |
| 4 | `GET /oups` |
| 5 | `GET /owners` |

## Metrics

Each decomposition is built from one graph and then measured against both. *Built from* says which graph Leiden clustered: C1 from the code structure (static graph), C2 from the traffic (dynamic graph). *Measured against* says which graph's edges the metric uses: the same SM and ICP formulas, computed once with the static graph and once with the dynamic graph.

Which direction is better:
- **SM** (structural modularity): higher is better. SM is cohesion minus coupling (Jin et al.), and the two terms are also reported: **cohesion** (how densely each service is linked inside), higher is better; **coupling** (how densely services are linked to each other), lower is better.
- **ICP** (share of the graph's weight that crosses services): lower is better.
- **Remote calls per request**: lower is better. Weighted by each endpoint's requests; per endpoint in the step 1d section below.
- **Endpoints with remote calls**: lower is better.

| Decomposition | Resolution | SM, measured against code | ICP, measured against code | SM, measured against traffic | ICP, measured against traffic | Remote calls per request | Endpoints with remote calls | Services | Controllers split |
|---|---|---|---|---|---|---|---|---|---|
| C0 (starting system) | — | 0.085 | 0.017 | 0.219 | 0.000 | 0.00 | 0 of 16 | 2 | none |
| C1 (Leiden, built from code structure) | 1.0 | 0.069 | 0.421 | 0.087 | 0.577 | 2.43 | 6 of 16 | 6 | PetController |
| C2 (Leiden, built from traffic) | 1.0 | 0.026 | 0.339 | 0.079 | 0.160 | 3.01 | 5 of 16 | 6 | OwnerController |
| C1 and C2 (identical) | 0.5 | 0.045 | 0.017 | 0.112 | 0.000 | 0.00 | 0 of 16 | 4 | none |

SM's two terms (added 2026-11-06; `SM_cohesion` and `SM_coupling` in `metric_result`). In every cell, cohesion minus coupling gives the SM above, to rounding.

| Decomposition | Resolution | Cohesion, measured against code | Coupling, measured against code | Cohesion, measured against traffic | Coupling, measured against traffic |
|---|---|---|---|---|---|
| C0 (starting system) | — | 0.088 | 0.003 | 0.219 | 0.000 |
| C1 (Leiden, built from code structure) | 1.0 | 0.079 | 0.010 | 0.105 | 0.018 |
| C2 (Leiden, built from traffic) | 1.0 | 0.032 | 0.007 | 0.086 | 0.007 |
| C1 and C2 (identical) | 0.5 | 0.046 | 0.001 | 0.112 | 0.000 |

Resolution 1.0 is the reported setting (memo §3); the 0.5 row is an additional check, produced by a one-off script (`python -m scratch.resolution_sweep 0.5`). At 0.5, C1 and C2 are the same 4 services: C0's two services, with `GET /` and `GET /oups` each in a service of its own.

| Service at resolution 0.5 | Members |
|---|---|
| 0 | all 13 owner, pet and visit endpoints (`GET /owners` … `POST /owners/{ownerId}/pets/{petId}/visits/new`), BaseEntity, NamedEntity, Person, Owner, OwnerRepository, Pet, PetType, PetTypeFormatter, PetValidator, Visit, Vet (clinic-core) |
| 1 | `GET /vets`, Specialty, Vet (vets), VetRepository |
| 2 | `GET /` |
| 3 | `GET /oups` |

**Jaccard C1–C2:** 0.315. This is below the 0.35 cut-off, so C1 and C2 count as different decompositions (a Jaccard below 0.35 means different; Ren et al.).

**Superclass placement:** BaseEntity's three direct subclasses (NamedEntity, Person, Visit) fall in three different C1 services; the tie went to the larger service (DECISIONS 2).

## Resolution sweep

Leiden at each resolution on both graphs, superclasses placed as above, scored the same way as the metrics table (`python -m scratch.resolution_sweep <resolution>`). 1.0 is the reported setting.

| Resolution | Decomposition | Services | SM, measured against code | ICP, measured against code | SM, measured against traffic | ICP, measured against traffic | Remote calls per request | Endpoints with remote calls | Controllers split | Jaccard C1–C2 |
|---|---|---|---|---|---|---|---|---|---|---|
| 0.5 | C1 | 4 | 0.045 | 0.017 | 0.112 | 0.000 | 0.00 | 0 of 16 | none | 1.000 |
| 0.5 | C2 | 4 | 0.045 | 0.017 | 0.112 | 0.000 | 0.00 | 0 of 16 | none | |
| 0.75 | C1 | 4 | 0.036 | 0.161 | 0.043 | 0.311 | 0.56 | 1 of 16 | VisitController | 0.498 |
| 0.75 | C2 | 5 | 0.032 | 0.301 | 0.101 | 0.098 | 1.65 | 4 of 16 | none | |
| 1.0 | C1 | 6 | 0.069 | 0.421 | 0.087 | 0.577 | 2.43 | 6 of 16 | PetController | 0.315 |
| 1.0 | C2 | 6 | 0.026 | 0.339 | 0.079 | 0.160 | 3.01 | 5 of 16 | OwnerController | |
| 1.5 | C1 | 8 | 0.071 | 0.606 | 0.066 | 0.692 | 3.38 | 9 of 16 | OwnerController, PetController | 0.158 |
| 1.5 | C2 | 13 | −0.041 | 0.935 | −0.037 | 0.826 | 5.65 | 13 of 16 | OwnerController | |
| 2.0 | C1 | 10 | 0.054 | 0.651 | 0.061 | 0.694 | 3.40 | 9 of 16 | OwnerController, PetController, VisitController | 0.250 |
| 2.0 | C2 | 18 | −0.041 | 0.945 | −0.037 | 0.825 | 5.65 | 13 of 16 | OwnerController, VisitController | |

SM's two terms at each resolution (added 2026-11-06, from the same script):

| Resolution | Decomposition | Cohesion, measured against code | Coupling, measured against code | Cohesion, measured against traffic | Coupling, measured against traffic |
|---|---|---|---|---|---|
| 0.5 | C1 = C2 | 0.046 | 0.001 | 0.112 | 0.000 |
| 0.75 | C1 | 0.039 | 0.003 | 0.051 | 0.008 |
| 0.75 | C2 | 0.038 | 0.006 | 0.103 | 0.002 |
| 1.0 | C1 | 0.079 | 0.010 | 0.105 | 0.018 |
| 1.0 | C2 | 0.032 | 0.007 | 0.086 | 0.007 |
| 1.5 | C1 | 0.088 | 0.017 | 0.096 | 0.030 |
| 1.5 | C2 | 0.013 | 0.054 | 0.044 | 0.081 |
| 2.0 | C1 | 0.077 | 0.023 | 0.085 | 0.024 |
| 2.0 | C2 | 0.007 | 0.047 | 0.033 | 0.070 |

C0 for comparison: cohesion 0.088 and coupling 0.003 measured against code; 0.219 and 0.000 measured against traffic.

For comparison, C0 (starting system): 2 services; SM 0.085 and ICP 0.017 measured against code; SM 0.219 and ICP 0.000 measured against traffic; 0.00 remote calls per request.

![Resolution sweep](figures/resolution_sweep.png)

## Tried and dropped

HDBSCAN (`min_cluster_size` 2, distance 1 − w / largest w) was run before it was dropped (DECISIONS 28). At the endpoint level it found 1 cluster and 23 noise nodes on the static graph, and 4 clusters and 12 noise nodes on the dynamic graph. These results are recorded here and are not in the database.

## Scope changes made during the pilot

All on 2026-10-31, recorded in `docs/DECISIONS.md`:

- Nodes are endpoints and the classes other than controllers (DECISIONS 27, 29).
- HDBSCAN dropped; Leiden is the only algorithm (DECISIONS 26, 28).
- Metrics: SM and ICP on both graphs, Jaccard C1–C2, controllers split, resolution sweep; IFN, Q, per-run COV and Jaccard against C0 dropped (DECISIONS 30).
- Load testing stays with Locust; k6 and the app's flow picture dropped (DECISIONS 31).

## Step 1d: remote calls per endpoint

For each endpoint, the calls a request can make that would cross a service boundary in each decomposition, i.e. remote calls if it were deployed (DECISIONS 32). Each distinct call counts once (a loop is one call), and every call the request can reach is counted. Requests, p50 and p95 are measured in run `2026-10-25-run1`.

| Endpoint | Requests | p50 ms | p95 ms | Remote calls C0 | C1 | C2 |
|---|---|---|---|---|---|---|
| `GET /` | 118 | 3.5 | 7.4 | 0 | 0 | 0 |
| `GET /oups` | 36 | 5.7 | 14.2 | 0 | 0 | 0 |
| `GET /owners` | 572 | 69.4 | 156.3 | 0 | 0 | 7 |
| `GET /owners/find` | 114 | 6.1 | 11.8 | 0 | 0 | 0 |
| `GET /owners/new` | 65 | 4.8 | 9.3 | 0 | 0 | 0 |
| `GET /owners/{ownerId}` | 575 | 25.3 | 51.4 | 0 | 0 | 0 |
| `GET /owners/{ownerId}/edit` | 66 | 18.2 | 31.3 | 0 | 0 | 0 |
| `GET /owners/{ownerId}/pets/new` | 49 | 22.7 | 40.1 | 0 | 3 | 5 |
| `GET /owners/{ownerId}/pets/{petId}/edit` | 55 | 28.5 | 49.7 | 0 | 2 | 4 |
| `GET /owners/{ownerId}/pets/{petId}/visits/new` | 63 | 17.1 | 27.2 | 0 | 6 | 0 |
| `GET /vets` | 298 | 3.5 | 6.7 | 0 | 0 | 0 |
| `POST /owners/new` | 204 | 16.9 | 26.2 | 0 | 0 | 0 |
| `POST /owners/{ownerId}/edit` | 122 | 22.5 | 41.8 | 0 | 0 | 0 |
| `POST /owners/{ownerId}/pets/new` | 190 | 34.7 | 63.7 | 0 | 12 | 10 |
| `POST /owners/{ownerId}/pets/{petId}/edit` | 137 | 33.1 | 61.0 | 0 | 13 | 18 |
| `POST /owners/{ownerId}/pets/{petId}/visits/new` | 272 | 34.9 | 55.9 | 0 | 9 | 0 |

The totals (remote calls per request, weighted by the 2,936 requests) are in the metrics table above.

Estimated latency (remote calls × the measured cost of one remote call) is to be added once that cost is measured (Nov 12 milestone).

## Interpretation

*To be written (Katie).*
