# PetClinic pilot results, 2026-11-01

Katie Davenport

Results of steps 1a–1c on the PetClinic pilot. This document lists results only; the interpretation is to be written after step 1d (runtime estimate), whose results will be added below.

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
| Code | `analysis/graphs.py`, `analysis/cluster.py`, `analysis/metrics.py` |

To reproduce:
```
python -m loader.load_static data/static/2026-10-18 data/bytecode/2026-10-25 data/project.db
python -m loader.load_dynamic data/dynamic/2026-10-25-run1 data/project.db
python -m analysis.cluster data/project.db 2026-10-25-run1
python -m analysis.metrics data/project.db 2026-10-25-run1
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

SM: higher is better. ICP: lower is better.

| | SM static | SM dynamic | ICP static | ICP dynamic | Services | Controllers split |
|---|---|---|---|---|---|---|
| C0 | 0.085 | 0.219 | 0.017 | 0.000 | 2 | none |
| C1 | 0.069 | 0.087 | 0.421 | 0.577 | 6 | PetController |
| C2 | 0.026 | 0.079 | 0.339 | 0.160 | 6 | OwnerController |

**Jaccard C1–C2:** 0.315 (cut-off 0.35).

**Superclass placement:** BaseEntity's three direct subclasses (NamedEntity, Person, Visit) fall in three different C1 services; the tie went to the larger service (DECISIONS 2).

## Resolution sweep

Leiden at each resolution on both graphs, superclasses placed as above; 1.0 is the reported setting.

| Resolution | C1 services | C2 services | Jaccard C1–C2 |
|---|---|---|---|
| 0.5 | 4 | 4 | 1.000 |
| 0.75 | 4 | 5 | 0.498 |
| 1.0 | 6 | 6 | 0.315 |
| 1.5 | 8 | 13 | 0.158 |
| 2.0 | 10 | 18 | 0.250 |

## Tried and dropped

HDBSCAN (`min_cluster_size` 2, distance 1 − w / largest w) was run before it was dropped (DECISIONS 28). At the endpoint level it found 1 cluster and 23 noise nodes on the static graph, and 4 clusters and 12 noise nodes on the dynamic graph. These results are recorded here and are not in the database.

## Scope changes made during the pilot

All on 2026-10-31, recorded in `docs/DECISIONS.md`:

- Nodes are endpoints and the classes other than controllers (DECISIONS 27, 29).
- HDBSCAN dropped; Leiden is the only algorithm (DECISIONS 26, 28).
- Metrics: SM and ICP on both graphs, Jaccard C1–C2, controllers split, resolution sweep; IFN, Q, per-run COV and Jaccard against C0 dropped (DECISIONS 30).
- Load testing stays with Locust; k6 and the app's flow picture dropped (DECISIONS 31).

## Step 1d: runtime estimate

*To be added.*

## Interpretation

*To be written (Katie).*
