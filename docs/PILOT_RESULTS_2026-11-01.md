# PetClinic pilot results, 2026-11-01

Katie Davenport

Results of steps 1a–1d on the PetClinic pilot, following Section 15 of the report (working document v4), with the full member lists and per-endpoint data kept here as the record. **Re-run 2026-11-07** on static data from the bytecode extractor (DECISIONS 38): it reproduced the analyzer's data exactly, and then counted constructor calls, which the analyzer missed. That adds a `calls` edge to 11 static pairs and changes C1, Jaccard, the metrics and the sweep; the first run's results are in this file's git history (commit `df5782d`).

## Setup

| | |
|---|---|
| System | Spring PetClinic, two services: clinic-core and vets (frozen code, tag `freeze-2026-10-18`) |
| Static data | Bytecode extractor on `javap -v -p` of the frozen classes (`data/bytecode/2026-11-07`, facts in `data/static/2026-11-07`) |
| Dynamic data | Locust run `2026-10-25-run1`: 2,936 requests, 16 endpoints, all exercised |
| Nodes | 30: 16 endpoints and 14 classes (each controller replaced by its endpoints; DECISIONS 27, 29) |
| Static graph | 62 weighted pairs (Filippone et al.'s edge-type weights) |
| Dynamic graph | 166 weighted pairs (traffic-weighted co-reach) |
| Algorithm | Leiden: modularity, resolution 1.0, iterate until stable, seed 42 (memo §3); superclasses placed with most of their subclasses (DECISIONS 2) |
| Metrics | Jaccard C1–C2 (cut-off 0.35); SM, with its cohesion and coupling terms, and ICP, each measured against both graphs; remote calls per request; resolution sweep (DECISIONS 30, 32) |
| Code | `loader/extract_bytecode.py`, `loader/load_static.py`, `analysis/graphs.py`, `analysis/cluster.py`, `analysis/metrics.py`, `analysis/runtime.py` |

To reproduce:
```
python -m loader.extract_bytecode data/bytecode/2026-11-07 data/static/2026-11-07/facts.json
python -m loader.load_static data/static/2026-11-07/facts.json data/project.db
python -m loader.load_dynamic data/dynamic/2026-10-25-run1 data/project.db
python -m analysis.cluster data/project.db 2026-10-25-run1
python -m analysis.metrics data/project.db 2026-10-25-run1
python -m analysis.runtime data/project.db 2026-10-25-run1
python -m scratch.resolution_sweep 0.5      # also 0.75, 1.0, 1.5, 2.0
```

## 1. Decompositions (report §15.1, Figure 7)

Leiden, resolution 1.0, seed 42; re-running each decomposition under ten other seeds gave the same services every time. Both C1 and C2 have six services. They share three: the vets service (`GET /vets` and three classes) and the two isolated endpoints `GET /` and `GET /oups`, which have no edges in either graph. Otherwise they differ. C2 forms one large service of 18 nodes with smaller services broken off it: `GET /owners` on its own, and PetValidator with the four pet endpoints, separated from Pet. C1's services are more uniform in size (11, 9, 4 and 4 nodes), with owners, pets and visits each in a service of their own. C1 keeps every controller whole, whereas C2 separates `GET /owners` from the rest of OwnerController.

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
| 0 | `GET /owners`, `GET /owners/find`, `GET /owners/new`, `GET /owners/{ownerId}`, `GET /owners/{ownerId}/edit`, `POST /owners/new`, `POST /owners/{ownerId}/edit`, BaseEntity, Person, Owner, OwnerRepository |
| 1 | `GET /owners/{ownerId}/pets/new`, `GET /owners/{ownerId}/pets/{petId}/edit`, `POST /owners/{ownerId}/pets/new`, `POST /owners/{ownerId}/pets/{petId}/edit`, NamedEntity, Pet, PetType, PetTypeFormatter, PetValidator |
| 2 | `GET /owners/{ownerId}/pets/{petId}/visits/new`, `POST /owners/{ownerId}/pets/{petId}/visits/new`, Visit, Vet (clinic-core) |
| 3 | `GET /vets`, Specialty, Vet (vets), VetRepository |
| 4 | `GET /` |
| 5 | `GET /oups` |

### C2: Leiden, dynamic graph (6 services)

Same partition under 10 of 10 other seeds. Superclasses moved after Leiden: NamedEntity, Person. (Unchanged by the re-run: the dynamic graph is the same.)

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

Of the 435 possible pairs among the 30 nodes, C1 places 103 together and C2 places 169 together. 73 pairs are together in both, out of the 199 together in either, so **J(C1, C2) = 73 / 199 = 0.367**: just above the cut-off, so at the resolution fixed in advance the two signals produce similar boundaries, and the pilot does not support a yes for RQ1. The result is close to the cut-off and sensitive to how the static data is extracted: before constructor calls were counted, J was 0.315 (C1 then split PetController).

The result also depends on granularity: C1 and C2 are similar at 0.5 (J = 0.678) and stay just above the cut-off at 0.75 and 1.0; they fall below it only at 1.5 and 2.0, where C2 fragments into 13 and 18 services (section 5). The pilot therefore leaves RQ1 open; Cargo Tracking is the test that decides it.

## 3. Structural metrics (report §15.3, Figure 9)

Each decomposition is built from one graph and measured against both. SM is cohesion minus coupling (Jin et al., 2021): higher SM and cohesion are better, lower coupling is better. ICP is the share of the graph's total edge weight that crosses services: lower is better.

| Metric | C0 (starting system) | C1 (Leiden from code) | C2 (Leiden from traffic) |
|---|---|---|---|
| SM, measured against code | **0.089** | 0.081 | 0.040 |
| SM, measured against traffic | **0.219** | 0.082 | 0.079 |
| Cohesion, measured against code | **0.092** | 0.091 | 0.047 |
| Cohesion, measured against traffic | **0.219** | 0.099 | 0.086 |
| Coupling, measured against code | **0.003** | 0.010 | 0.007 |
| Coupling, measured against traffic | **0.000** | 0.017 | 0.007 |
| ICP, measured against code | **0.015** | 0.396 | 0.318 |
| ICP, measured against traffic | **0.000** | 0.572 | 0.160 |
| Services | 2 | 6 | 6 |
| Controllers split | none | none | OwnerController |

Cohesion minus coupling gives SM in every cell, to rounding.

- **C0 is best on every structural metric.** It has two services, each with many internal links; C1 and C2 have one-node services with no internal links (`GET /` and `GET /oups`, and in C2 also `GET /owners`), which pull their average cohesion down. C0's two services share a single link in the code (the shared Vet table) and none in the traffic.
- **Between C1 and C2, C1 is better on SM and cohesion, and C2 on coupling, against both graphs**, although against the traffic C1's lead on SM is small (0.082 against 0.079). C1 breaks the core of the system into three services (owners, pets and visits), each densely linked inside but with more links between them. C2 keeps most of the core in one service of 18 nodes, which cuts fewer links but is less densely linked inside, and it adds a third one-node service.

## 4. Runtime estimate (step 1d; report §15.4, Table 10)

For each endpoint, the calls a request can make that would cross a service boundary (DECISIONS 32), weighted by each endpoint's share of the traffic: remote calls per request = Σ n_e · r_e / Σ n_e, where n_e is the number of requests to endpoint e and r_e its remote calls. Calls to a data object's method (an entity or a class it extends) and constructor calls are not counted (DECISIONS 45; re-run 2026-11-14).

| Decomposition | Remote calls per request | Endpoints with remote calls | Estimated p95, traffic-weighted average (ms) | Largest contributors (remote calls; contribution to the per-request total) |
|---|---|---|---|---|
| C0 | 0.00 | 0 of 16 | 60.9 | — |
| C1 | 0.87 | 6 of 16 | 61.4 | `POST …/visits/new` (3; 0.28), `POST …/pets/new` (4; 0.26), `POST …/pets/:petId/edit` (4; 0.19) |
| C2 | 1.14 | 5 of 16 | 61.5 | `GET /owners` (3; 0.58), `POST …/pets/new` (4; 0.26), `POST …/pets/:petId/edit` (4; 0.19) |

Although the structural metrics show C2 with lower coupling than C1, C2 makes about 30% more remote calls per request. The difference comes mainly from one endpoint: C2 places `GET /owners` in a service of its own, and because it is the second-busiest endpoint (572 requests), its three remote calls make up half (0.58 of 1.14) of C2's total. Every remaining remote call, in both decompositions, is a call to `OwnerRepository`. (Before DECISIONS 45, C1 2.59 and C2 3.37: about two-thirds of the calls counted were calls to entity methods.) It is also the slowest endpoint (p95 156 ms, modification B's N + 1 read).

For each endpoint, the estimate adds its remote calls times the cost of one remote call to its measured p95; the figure for a decomposition is the average of these per-endpoint estimates, weighted by each endpoint's share of the traffic (DECISIONS 40). C0 adds no remote calls, so its estimate is the measured baseline, 60.9 ms. One remote call, measured as the median of 2,000 calls over localhost to an endpoint that does no work, costs 0.473 ms (`data/dynamic/2026-11-08-remote-call`), so C1's 0.87 remote calls per request add about 0.4 ms (61.4 ms) and C2's 1.14 add about 0.5 ms (61.5 ms). On one machine, a remote call costs little next to the endpoints' own latency; the deployed C3 of Cargo Tracking, with its services in separate containers, tests whether that holds.

The count of remote calls has three limits: a call inside a loop counts once (modification B's N + 1 read adds no remote calls); every call a request can reach is counted, whether or not its branch runs; and calls are assumed to run one after another.

Per endpoint (run `2026-10-25-run1`, re-run 2026-11-14 with DECISIONS 45; not in the report):

| Endpoint | Requests | p50 ms | p95 ms | Remote calls C0 | C1 | C2 |
|---|---|---|---|---|---|---|
| `GET /` | 118 | 3.5 | 7.4 | 0 | 0 | 0 |
| `GET /oups` | 36 | 5.7 | 14.2 | 0 | 0 | 0 |
| `GET /owners` | 572 | 69.4 | 156.3 | 0 | 0 | 3 |
| `GET /owners/find` | 114 | 6.1 | 11.8 | 0 | 0 | 0 |
| `GET /owners/new` | 65 | 4.8 | 9.3 | 0 | 0 | 0 |
| `GET /owners/{ownerId}` | 575 | 25.3 | 51.4 | 0 | 0 | 0 |
| `GET /owners/{ownerId}/edit` | 66 | 18.2 | 31.3 | 0 | 0 | 0 |
| `GET /owners/{ownerId}/pets/new` | 49 | 22.7 | 40.1 | 0 | 3 | 3 |
| `GET /owners/{ownerId}/pets/{petId}/edit` | 55 | 28.5 | 49.7 | 0 | 3 | 3 |
| `GET /owners/{ownerId}/pets/{petId}/visits/new` | 63 | 17.1 | 27.2 | 0 | 2 | 0 |
| `GET /vets` | 298 | 3.5 | 6.7 | 0 | 0 | 0 |
| `POST /owners/new` | 204 | 16.9 | 26.2 | 0 | 0 | 0 |
| `POST /owners/{ownerId}/edit` | 122 | 22.5 | 41.8 | 0 | 0 | 0 |
| `POST /owners/{ownerId}/pets/new` | 190 | 34.7 | 63.7 | 0 | 4 | 4 |
| `POST /owners/{ownerId}/pets/{petId}/edit` | 137 | 33.1 | 61.0 | 0 | 4 | 4 |
| `POST /owners/{ownerId}/pets/{petId}/visits/new` | 272 | 34.9 | 55.9 | 0 | 3 | 0 |

## 5. Resolution sweep (report §15.2 and Figure A1)

Leiden at each resolution on both graphs, scored the same way (`python -m scratch.resolution_sweep <resolution>`). 1.0 is the reported setting. Values are C1 / C2.

| Resolution | C1 services | C2 services | Jaccard C1–C2 | SM vs code, C1 / C2 | SM vs traffic, C1 / C2 | ICP vs code, C1 / C2 | ICP vs traffic, C1 / C2 | Remote calls per request, C1 / C2 |
|---|---|---|---|---|---|---|---|---|
| 0.5 | 4 | 4 | 0.678 | 0.038 / 0.048 | 0.037 / 0.112 | 0.176 / 0.015 | 0.313 / 0.000 | 0.32 / 0.00 |
| 0.75 | 5 | 5 | 0.372 | 0.051 / 0.049 | 0.035 / 0.101 | 0.381 / 0.286 | 0.572 / 0.098 | 0.87 / 0.55 |
| **1.0** | 6 | 6 | **0.367** | 0.081 / 0.040 | 0.082 / 0.079 | 0.396 / 0.318 | 0.572 / 0.160 | 0.87 / 1.14 |
| 1.5 | 7 | 13 | 0.242 | 0.094 / −0.033 | 0.096 / −0.037 | 0.515 / 0.884 | 0.646 / 0.826 | 2.15 / 2.15 |
| 2.0 | 8 | 18 | 0.210 | 0.075 / −0.040 | 0.081 / −0.037 | 0.548 / 0.905 | 0.669 / 0.825 | 2.15 / 2.15 |

C0 for comparison: SM 0.089 and ICP 0.015 measured against code; SM 0.219 and ICP 0.000 measured against traffic; no remote calls. At 0.5, C2 is C0's two services with `GET /` and `GET /oups` each on its own, while C1 joins the visit endpoints, Visit and clinic-core's Vet to the vets service, which shares the vets table with clinic-core's Vet. At 1.5 and above, C2 fragments (13–18 services) and its SM turns negative: its coupling rises and its cohesion falls (at 1.5, coupling 0.056 against code and 0.081 against traffic; cohesion 0.023 against code). C1 splits PetController only at 2.0. Remote calls level off at 2.15 for both from 1.5: once `OwnerRepository` is in a service of its own, every call to it is remote, and those are the only remote calls left (DECISIONS 45). The SM terms at every resolution are printed by the sweep script.

![Resolution sweep](figures/resolution_sweep.jpg)

## 6. The expert's reconciliation, C3 (RQ3; report §15.5, Table 11)

Made in the app on 2026-11-14 by the author, 11:21–11:35, starting from C1 (the rule's pick). Goals: containing failures and fast responses. Moves: `moves/petclinic_c3.csv`; decisions and reasons, including the declined suggestions: `moves/petclinic_c3_notes.md`.

- **Suggestions:** 8 (21 nodes placed differently by C1 and C2; 13 already placed as the guidance says). Followed 1: the new-visit POST into the owners service (−0.28 remote calls per request). Declined 7: `GET /owners` alone (+0.58) and `OwnerRepository` into the pets service (+0.73) add remote calls; the other five change neither remote calls nor latency.
- **Own moves (departed), 2:** `GET /` and `GET /oups` into the owners service ("a single endpoint shouldn't be alone"). Both parents leave them alone, so the guidance does not cover them.

| Metric | C0 | C1 | C2 | C3 |
|---|---|---|---|---|
| Services | 2 | 6 | 6 | 4 |
| SM, against code | 0.089 | 0.081 | 0.040 | 0.098 |
| SM, against traffic | 0.219 | 0.082 | 0.079 | 0.108 |
| ICP, against code | 0.015 | 0.396 | 0.318 | 0.405 |
| ICP, against traffic | 0.000 | 0.572 | 0.160 | 0.569 |
| Remote calls per request | 0.00 | 0.87 | 1.14 | 0.59 |
| Estimated p95 (ms) | 60.9 | 61.4 | 61.5 | 61.2 |
| Controllers split | 0 | 0 | 1 (OwnerController) | 1 (VisitController) |
| Jaccard with C1 / C2 | | | 0.367 / — | 0.719 / 0.356 |

C3's SM gain comes from the two merges: SM averages over services, and a one-endpoint service with no internal links pulls it down. With the followed suggestion alone, SM against code is 0.075 (C1 0.081) and against traffic 0.085; the merges alone give 0.107 and 0.107 and change neither ICP nor remote calls.

## 7. Summary of pilot findings (report §15.6)

The pilot study does not give a clear answer to RQ1. At the resolution fixed in advance (1.0), the Jaccard coefficient between the decompositions built from the code (C1) and from the traffic (C2) is 0.367, just above the 0.35 cut-off, so by the pre-set criterion they are similar. The result is close to the cut-off, it moved with how the static data was extracted (0.315 before constructor calls were counted), and C1 and C2 differ clearly only at finer resolutions, where C2 fragments. The starting system outperforms both C1 and C2 on the evaluation metrics; however, comparing its two services with the six of C1 and C2 is not like-for-like. Further, the metrics measure the costs of a split rather than its benefits, such as scaling, deploying or owning each service independently, which this study does not measure. Comparing C1 with C2, C1 is more cohesive whereas the coupling results are mixed: C2 cuts fewer links but makes more remote calls per request, because it isolates a busy endpoint.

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
- 2026-11-07: static data from the bytecode extractor instead of the analyzer; constructor calls counted; the pilot re-run (DECISIONS 38).
