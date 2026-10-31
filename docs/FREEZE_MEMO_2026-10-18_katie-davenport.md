# CS 8674: Freeze Memo, 10/18/2026

Katie Davenport

## Purpose

This memo fixes the four items listed in §5.5 before any algorithm runs or runtime measurement exists: (1) the reconciliation rules, (2) the reported weight preset, (3) the algorithm used to produce C3, and (4) how the starting system was built. It also fixes the static-extraction rules. None of these change after the first algorithm run.

## 1. Reconciliation rules

C3 reconciles the Leiden structural decomposition (C1) and the Leiden dynamic decomposition (C2). Each disagreement between them is settled by the author's judgment. The judgment is bounded by the fixed rules below, and the guidance after them is stated now so that departures from it are visible.

**Fixed rules**

1. **Starting parent.** C3 starts as a copy of whichever parent has the higher structural modularity (SM). SM is computed before any runtime measurement exists. A tie goes to C1.
2. **Unit of change.** C3 changes only by assigning an endpoint to a service, which moves the endpoint's entry class. Nothing is re-clustered.
3. **What the judgment may use:** the two parents, the static, dynamic, and domain data and the context map (the domain decomposition). It may not use any runtime result: no p95, throughput, or error rate from either experiment.
4. **Every move is recorded** with its reason and with whether it followed the guidance below. C3 is saved as a child of both parents.
5. **Clean-up.** A cluster that owns no endpoint merges into the service that persists its classes most; a one-class cluster is flagged as an outlier.

**Guidance for resolving each disagreement**

For each endpoint whose entry class C1 and C2 place in different services:

1. *Keep writes local.* Prefer the placement that keeps every table the endpoint writes inside one service, judged by where each parent places the endpoint's whole write path.
2. *Traffic decides hot paths.* Otherwise, for an endpoint with above-median load, prefer C2's placement.
3. *Otherwise,* keep the starting parent's placement.

Work from the highest-traffic endpoint to the lowest. For shared classes, the default owner is the service with the highest traffic share (§11.2), except that an entity class goes to the service that writes its table.

*Reported with C3:* the number of moves from each parent, and how many followed the guidance and how many departed from it, each with its reason. *Caveat for RQ3:* because C3 starts from the parent with the better SM, the structural comparison that matters is C3 against that starting parent. The runtime comparison is unaffected, since no runtime number informs C3.

## 2. Reported weight preset

The reported static weights are **Filippone et al.'s defaults**: `persists` 1.0, `calls` 0.8, `uses` 0.6, `references` 0.2, `extends` 0.0 (§9.2, Table 8). The equal-weight preset is a sensitivity check only. The one exception is fallback 1 in the risk plan: if C1 and C2 coincide, the two presets become the structural basis instead.

## 3. Algorithm for C3

C3 is built only from **Leiden** on the static graph (C1) and **Leiden** on the dynamic graph (C2), never from HDBSCAN or Louvain (§11.1). Both reported arms use the same settings:

- **Objective: modularity.** Modularity, unlike igraph's default (CPM), does not depend on the scale of the weights, so one setting is fair to both the static weights (about 0.2 to 2.6) and the dynamic weights (0 to 1).
- **Resolution 1.0.** This is standard modularity, the objective Louvain and Filippone et al. use.
- **Iterate until stable.** The algorithm repeats until further iterations no longer change the decomposition (`n_iterations = -1`; igraph's default is 2).
- **Seed 42.** This commonly used seed is recorded with every saved decomposition. C1 and C2 are also re-run under several different seeds to confirm their difference exceeds seed-to-seed variation (§11.1).

In code: `community_leiden(objective_function="modularity", resolution=1.0, weights=…, n_iterations=-1)`, seed 42. The resolution sweep in the tool is for exploration; it is used for reported arms only under fallback 2, if C1 and C2 coincide.

## 4. Construction of the starting system

| | |
|---|---|
| `clinic-core` | `kdavenpo/spring-petclinic`, branch `subject-system`, tag **`freeze-2026-10-18`** = **`6291cdc`**; last code change `eeb94ca`. Built on upstream `4a021e4` (Spring Boot 3.4.2). |
| `vets` | `kdavenpo/spring-petclinic-microservices`, branch `subject-system`, tag **`freeze-2026-10-18`** = **`eef2dd4`**; last settings change `04c0877`. Built on upstream tag `v3.4.1` (`f9fd559`), which is also the ground truth and stays untouched. |
| Shared schema | One MySQL database, `mysql:9.3@sha256:b9d8b7ec6e6aced08b1cfe50776f8e323c0a625adf4e10e69f90fc686ea10807`, created from upstream's MySQL scripts plus modification A's column. Neither service creates tables. |
| Size | **27** classes (`clinic-core` 20, `vets` 7) and **16** endpoints (`clinic-core` 15, `vets` 1). |

**How it was built:** `clinic-core` is the monolith with the vet package moved out to `vets`, except a read-only `Vet` mapping of the shared `vets` table that is required for modification A. `vets` is the published service with no code change; a settings profile replaces the config server, Eureka, and Zipkin.

**The two modifications** (Table 5), each a single commit:
- **A** (`0dd0ee7`) — each visit records its attending vet: `Visit` gains a `@ManyToOne Vet` and `visits` gains a foreign key into `vets`. Corrects artificial decoupling.
- **B** (`157b065`) — the owner list fetches each owner's visits one owner at a time. N + 1 / chatty cross-domain read: one static call edge, one extra query per owner listed at runtime.

**Data collection, settings only:** both services write an access log that records each request's endpoint template; the endpoint inventory is `GET /actuator/mappings`.

Full statements of changes: `MODIFICATIONS.md` in each fork. The 16 endpoints are listed in `clinic-core`'s `MODIFICATIONS.md`.

## 5. Static-extraction rules

Static data comes from Sellami's `decomp-java-analysis-service` (`8a433f1`) and `decomp-parsing-service` (fork `kdavenpo/decomp-parsing-service`, `559570f`: upstream `84318d7` plus a one-line fix to a bug that made it write no output). Both ran on the frozen code on 10/18: 26 classes analyzed, 188 of 209 invocations resolved.

1. **Shared-table edge.** Two classes that map the same table are coupled, and the static graph gets an edge between them. On this system that is `clinic-core`'s `Vet` and `vets`'s `Vet` (table `vets`), the only link between the two services in code. The edge type and weight are set with the `persists` pass.
2. **Node set.** The six application, configuration and native-hint classes are excluded: `PetClinicApplication`, `PetClinicRuntimeHints`, `CacheConfiguration`, `WebConfiguration`, `VetsServiceApplication`, `CacheConfig`. All controllers stay, since they own endpoints. This follows the treatment already set for the ground truth, whose config, discovery and admin servers are excluded as infrastructure.
3. **Inherited repository calls.** A call that the analyzer cannot resolve because the method is inherited from Spring Data (`save`, `findAll`, `findById`, `delete…`) is credited as a `calls` edge to the domain repository the calling class holds. This restores 6 of the 21 unresolved calls; the other 15 are framework calls and are dropped. The design already anticipated this gap (Spring Data generates the repositories, so `owners.save(…)` has no target in the source) and planned to resolve it by call name.
4. **Only analyzed classes are nodes.** A referenced type counts only if it is one of the analyzed classes; the analyzer's invented names for unresolved annotations are dropped.
5. **Cross-check.** On 10/25 the static class-to-class pairs are compared with `jdeps` (JDK 17) and the agreement is reported.

## 6. Changes from the plan and design (design document updated)

- **Endpoint count:** 16, not 19, so 48 paired points, not 57. The earlier figure counted `@*Mapping` annotations.
- **Endpoint inventory:** Actuator's mappings instead of OpenAPI. springdoc lists only endpoints that return data, and 15 of the 16 return pages.
- **Access-log template field:** no code required. The `X-Caller` header stays deferred.
- **Analyzer mode:** normal mode rather than `-d`, which mislabels services on Windows. Each class's service comes from its package.

## 7. Known limitations

- The analyzer skips Java records, so `VetsProperties` (a two-field settings holder in `vets`) is not analyzed. This would be excluded under rule 2 regardless.

## 8. Reproduction

Machine, OS, and tool versions are recorded in `SETUP_dev-environment-checklist.md` §9 (Lenovo i7-1370P, 32 GB, Windows 11 Pro 26200; Temurin 17.0.20.1 and 11.0.32.1; Maven 3.10.0; Python 3.12.10; Docker Compose v5.5.1). Three settings are required:

- Windows **Smart App Control off**: it blocks numpy's compiled modules.
- User environment variable **`DOCKER_API_VERSION=1.44`**: Testcontainers otherwise fails against current Docker.
- **UTF-8 flags:** `java "-Dfile.encoding=UTF-8" …` for the analyzer, and `python -X utf8 …` for the parsing service.

## 9. Addendum, 2026-10-24

Two rules added while building the loader, before any clustering or data-collection run. Details in `docs/DECISIONS.md` (entries 2 and 3).

1. **Static extraction (adds to §5).** A call to an inherited method counts against the class of the object it is called on (its receiver), not the class that declares it: `owner.getId()` is a call to `Owner`, not `BaseEntity`. Receiver types are read from the compiled classes of the frozen code with `javap` (JDK 17).
2. **C1 and C2 (adds to §3).** After Leiden, each `@MappedSuperclass` (`BaseEntity`, `NamedEntity`, `Person`) is placed in the cluster holding most of its subclasses. Otherwise these classes, which keep only `extends` edges (weight 0 under the default preset), would form one-class clusters.

## 10. Addendum, 2026-10-25

One rule added while building the loader, before any clustering or data-collection run. Details in `docs/DECISIONS.md` (entry 11).

3. **Endpoint reach (adds to §5).** An endpoint's reach starts at its handler and at the controller's `@ModelAttribute` and `@InitBinder` methods, and follows `calls`, `uses`, `persists` and `references` edges, every analyzed class a reached method names, and a Spring `Formatter<T>` wherever `T` is reached. Without this, three classes the endpoints need (`PetValidator`, `PetTypeFormatter`, `Specialty`) would be reached by no endpoint.

## 11. Addendum, 2026-10-30: change of scope

Made before any clustering run. The plan of 2026-10-30 (`PROJECT_PLAN_2026-10-30_katie-davenport.md`) and `docs/DECISIONS.md` entries 15–20 give the details. Unchanged: §1 (reconciliation rules), §2 (reported weight preset) and §3 (Leiden settings).

1. **Domain graph, Louvain and the Filippone calibration are dropped** (moved to future work). RQ1 uses the static and dynamic graphs, clustered with Leiden and HDBSCAN.
2. **RQ2 is simplified.** The runtime cost of each decomposition is estimated from the measured traffic, latency and cost of one remote call; only C3 is deployed, to test the estimate. The full E2 matrix moves to future work.
3. **C3 may move single endpoints as well as classes** (extends §1 rule 2). Moving an endpoint moves its handler method, which can split a controller; metrics are computed at method level.
4. **The static source changes.** Sellami's analyzer and parsing service (§5) are replaced by an extractor that reads the compiled classes. The §5 rules that corrected the analyzer then fall away; the node rules (§5.2, §5.4) and the shared-table edge (§5.1) stay.
5. **The load generator changes** from Locust to Grafana k6, with the same load profile.
6. **A second subject system** with a service layer is added, for static and dynamic graphs only.
7. **The jdeps cross-check (§5.5) is dropped** (moved to future work).

## 12. Addendum, 2026-10-30 (later the same day): pilot and main study

Made before any clustering run. `docs/DECISIONS.md` entry 21.

8. **PetClinic becomes the pilot** for working out the method and tooling; it is not deployed. A larger Spring + JPA system with a service layer becomes the main study, run through the same, unchanged pipeline; **its C3 is the decomposition deployed** (replaces §11 items 2 and 6 on where the deployment happens).
