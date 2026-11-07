# PetClinic pilot results, 2026-11-01

Katie Davenport

Results of steps 1a–1d on the PetClinic pilot. Revised 2026-11-07 to follow Section 15 of the report (working document v4): the same results, tables and wording, with the full member lists and per-endpoint data kept here as the record.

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
| Metrics | Jaccard C1–C2 (cut-off 0.35); SM, with its cohesion and coupling terms, and ICP, each measured against both graphs; remote calls per request; resolution sweep (DECISIONS 30, 32) |
| Code | `analysis/graphs.py`, `analysis/cluster.py`, `analysis/metrics.py`, `analysis/runtime.py` |

To reproduce:
```
python -m loader.load_static data/static/2026-10-18 data/bytecode/2026-10-25 data/project.db
python -m loader.load_dynamic data/dynamic/2026-10-25-run1 data/project.db
python -m analysis.cluster data/project.db 2026-10-25-run1
python -m analysis.metrics data/project.db 2026-10-25-run1
python -m analysis.runtime data/project.db 2026-10-25-run1
python -m scratch.resolution_sweep 0.5      # also 0.75, 1.0, 1.5, 2.0
```

## 1. Decompositions (report §15.1, Figure 7)

Leiden, resolution 1.0, seed 42; re-running each decomposition under ten other seeds gave the same services every time. Both C1 and C2 have six services. They share three: the vets service (`GET /vets` and three classes) and the two isolated endpoints `GET /` and `GET /oups`, which have no edges in either graph. Otherwise they differ. C2 forms one large service of 18 nodes with smaller services broken off it: `GET /owners` on its own, and PetValidator with the four pet endpoints, separated from Pet. C1's services are more even in size (13, 7, 4 and 4 nodes), with visits in a service of their own. Each decomposition splits one controller: C1 separates PetController's GET forms (with owners) from its POST saves (with pets), and C2 separates `GET /owners` from the rest of OwnerController.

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

**Superclass placement:** BaseEntity's three direct subclasses (NamedEntity, Person, Visit) fall in three different C1 services; the tie went to the larger service (DECISIONS 2).

## 2. How different are C1 and C2? (RQ1; report §15.2)

Pair-counting Jaccard: with P(C) the set of node pairs that decomposition C places in the same service, J(C1, C2) = |P(C1) ∩ P(C2)| / |P(C1) ∪ P(C2)|. Two decompositions count as different when J is below 0.35 (Ren et al., 2018).

Of the 435 possible pairs among the 30 nodes, C1 places 111 together and C2 places 169 together. Only 67 pairs are together in both, out of the 213 together in either, so **J(C1, C2) = 67 / 213 = 0.315**: below the cut-off, so for the pilot the answer to RQ1 is yes.

The difference depends on granularity: C1 and C2 are identical at resolution 0.5 and similar at 0.75 (J = 0.498), and differ from 1.0 upward (section 5).

## 3. Structural metrics (report §15.3, Figure 9)

Each decomposition is built from one graph and measured against both. SM is cohesion minus coupling (Jin et al., 2021): higher SM and cohesion are better, lower coupling is better. ICP is the share of the graph's total edge weight that crosses services: lower is better.

| Metric | C0 (starting system) | C1 (Leiden from code) | C2 (Leiden from traffic) |
|---|---|---|---|
| SM, measured against code | **0.085** | 0.069 | 0.026 |
| SM, measured against traffic | **0.219** | 0.087 | 0.079 |
| Cohesion, measured against code | **0.088** | 0.079 | 0.032 |
| Cohesion, measured against traffic | **0.219** | 0.105 | 0.086 |
| Coupling, measured against code | **0.003** | 0.010 | 0.007 |
| Coupling, measured against traffic | **0.000** | 0.018 | 0.007 |
| ICP, measured against code | **0.017** | 0.421 | 0.339 |
| ICP, measured against traffic | **0.000** | 0.577 | 0.160 |
| Services | 2 | 6 | 6 |

Cohesion minus coupling gives SM in every cell, to rounding.

- **C0 is best on every structural metric.** It has two services, each with many internal links; C1 and C2 have one-node services with no internal links (`GET /` and `GET /oups`, and in C2 also `GET /owners`), which pull their average cohesion down. C0's two services share a single link in the code (the shared Vet table) and none in the traffic.
- **Between C1 and C2, C1 is better on SM and cohesion, and C2 on coupling, against both graphs.** C1 breaks the core of the system into several services of similar size (owners, pet saves and visits), each densely linked inside but with more links between them. C2 keeps most of the core in one service of 18 nodes, which cuts fewer links but is less densely linked inside, and it adds a third one-node service.

## 4. Runtime estimate (step 1d; report §15.4, Table 10)

For each endpoint, the calls a request can make that would cross a service boundary (DECISIONS 32), weighted by each endpoint's share of the traffic: remote calls per request = Σ n_e · r_e / Σ n_e, where n_e is the number of requests to endpoint e and r_e its remote calls.

| Decomposition | Remote calls per request | Endpoints with remote calls | Estimated p95, traffic-weighted average (ms) | Largest contributors (remote calls; contribution to the per-request total) |
|---|---|---|---|---|
| C0 | 0.00 | 0 of 16 | 61 | — |
| C1 | 2.43 | 6 of 16 | TBD | `POST …/visits/new` (9; 0.83), `POST …/pets/new` (12; 0.78), `POST …/pets/:petId/edit` (13; 0.61) |
| C2 | 3.01 | 5 of 16 | TBD | `GET /owners` (7; 1.36), `POST …/pets/:petId/edit` (18; 0.84), `POST …/pets/new` (10; 0.65) |

Although the structural metrics show C2 with lower coupling than C1, C2 makes about 24% more remote calls per request. The difference comes from one endpoint: C2 places `GET /owners` in a service of its own, and because it is the second-busiest endpoint (572 requests), its seven remote calls make up 45% (1.36 of 3.01) of C2's total. It is also the slowest endpoint (p95 156 ms, modification B's N + 1 read).

The 61 ms for C0 is the average of the endpoints' p95 latencies, each weighted by its number of requests; C0 adds no remote calls, so its estimate is this measured baseline. **TO DO (Nov 12):** add C1's and C2's estimates once the cost of one remote call is measured (estimated p95 = baseline p95 + remote calls × that cost).

The count of remote calls has three limits: a call inside a loop counts once (modification B's N + 1 read adds no remote calls); every call a request can reach is counted, whether or not its branch runs; and calls are assumed to run one after another.

Per endpoint (run `2026-10-25-run1`; not in the report):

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

## 5. Resolution sweep (report §15.2 and Figure A1)

Leiden at each resolution on both graphs, scored the same way (`python -m scratch.resolution_sweep <resolution>`). 1.0 is the reported setting. Values are C1 / C2.

| Resolution | C1 services | C2 services | Jaccard C1–C2 | SM vs code, C1 / C2 | SM vs traffic, C1 / C2 | ICP vs code, C1 / C2 | ICP vs traffic, C1 / C2 | Remote calls per request, C1 / C2 |
|---|---|---|---|---|---|---|---|---|
| 0.5 | 4 | 4 | 1.000 (identical) | 0.045 / 0.045 | 0.112 / 0.112 | 0.017 / 0.017 | 0.000 / 0.000 | 0.00 / 0.00 |
| 0.75 | 4 | 5 | 0.498 | 0.036 / 0.032 | 0.043 / 0.101 | 0.161 / 0.301 | 0.311 / 0.098 | 0.56 / 1.65 |
| **1.0** | 6 | 6 | **0.315** | 0.069 / 0.026 | 0.087 / 0.079 | 0.421 / 0.339 | 0.577 / 0.160 | 2.43 / 3.01 |
| 1.5 | 8 | 13 | 0.158 | 0.071 / −0.041 | 0.066 / −0.037 | 0.606 / 0.935 | 0.692 / 0.826 | 3.38 / 5.65 |
| 2.0 | 10 | 18 | 0.250 | 0.054 / −0.041 | 0.061 / −0.037 | 0.651 / 0.945 | 0.694 / 0.825 | 3.40 / 5.65 |

C0 for comparison: SM 0.085 and ICP 0.017 measured against code; SM 0.219 and ICP 0.000 measured against traffic; no remote calls. At 0.5, C1 and C2 are the same four services: C0's two services, with `GET /` and `GET /oups` each on its own. At 1.5 and above, C2 fragments (13–18 services) and its SM turns negative: its coupling rises and its cohesion falls (at 1.5, coupling 0.054 against code and 0.081 against traffic; cohesion 0.013 against code). The SM terms at every resolution are printed by the sweep script.

![Resolution sweep](figures/resolution_sweep.png)

## 6. Summary of pilot findings (report §15.5)

The pilot answered yes to RQ1: with a Jaccard coefficient of 0.315 (below 0.35), the decompositions built from the code (C1) and from the traffic (C2) differ when Leiden is run at a resolution of 1.0. The starting system outperforms both C1 and C2 on the evaluation metrics; however, comparing its two services with the six of C1 and C2 is not like-for-like. Further, the metrics measure the costs of a split rather than its benefits, such as scaling, deploying or owning each service independently, which this study does not measure. Comparing C1 with C2, C1 is more cohesive. The coupling results are mixed: C2 cuts fewer links but makes more remote calls per request, because it isolates a busy endpoint. Reporting these metrics separately shows clearly how each decomposition performs on each goal.

RQ2 and RQ3: to be added after the C3 tooling (Nov 12).

## Tried and dropped

HDBSCAN (`min_cluster_size` 2, distance 1 − w / largest w) was run before it was dropped (DECISIONS 28). At the endpoint level it found 1 cluster and 23 noise nodes on the static graph, and 4 clusters and 12 noise nodes on the dynamic graph. These results are recorded here and are not in the database.

## Scope changes made during the pilot

Recorded in `docs/DECISIONS.md`:

- 2026-10-31: nodes are endpoints and the classes other than controllers (DECISIONS 27, 29).
- 2026-10-31: HDBSCAN dropped; Leiden is the only algorithm (DECISIONS 26, 28).
- 2026-10-31: metrics are SM and ICP on both graphs, Jaccard C1–C2, controllers split and the resolution sweep; IFN, Q, per-run COV and Jaccard against C0 dropped (DECISIONS 30).
- 2026-10-31: load testing stays with Locust; k6 and the app's flow picture dropped (DECISIONS 31).
- 2026-11-06: SM's cohesion and coupling terms saved and reported alongside SM (`SM_cohesion`, `SM_coupling`).
