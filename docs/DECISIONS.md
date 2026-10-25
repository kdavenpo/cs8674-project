# Implementation decisions

This document records the design decisions that are not fully defined in the design document and freeze memo. Decisions 2, 3 and 11 add rules to the freeze memo and are recorded in its addenda (§9, 2026-10-24; §10, 2026-10-25); the others apply the design or the memo without changing it.

Note that "the analyzer" is Sellami's `decomp-java-analysis-service` (`8a433f1`) and "the parsing service" is `decomp-parsing-service` (fork `559570f`).

## Settled

### 1. The @MappedSuperclass classes are not entities (step 2a, 2026-10-20)
- **Choice.** The `@MappedSuperclass` classes (`BaseEntity`, `NamedEntity`, `Person`) won't count as entities.
- **Why.** A `@MappedSuperclass` only adds columns to its subclasses' tables rather than mapping to a table of its own.
- **Effect.** This will impact the domain graph, which reflects only the entity nodes and relationships. Because the `uses` relationship targets entities only, these classes will not generate `uses` rows.

### 2. The @MappedSuperclass classes stay with their subclasses (graph build, 2026-10-24)
- **Choice.** The `@MappedSuperclass` classes (`BaseEntity`, `NamedEntity`, `Person`) stay with their subclasses: each is placed in the cluster that holds most of its subclasses.
- **Why.** Without a rule, these classes would likely end up in clusters of their own, since they keep only their `extends` edges (weight 0 under the default preset). Modularity gives an isolated class no reason to join any cluster.
- **Effect.** No one-class services from inheritance alone, so the metrics are not distorted by them. Applied after clustering, from Nov 1; the `extends` check still flags any subclass placed in another service.

### 3. An inherited getter counts against its receiver (step 3, 2026-10-24)
- **Choice.** An inherited getter counts against the class of the object it is called on (its receiver) rather than the class that declares it. For example, `owner.getId()` counts as a call to `Owner`, not `BaseEntity`.
- **Why.** This more accurately reflects the true nature of the relationship and prevents `BaseEntity` from becoming a hub.
- **Effect.** It corrects the analyzer's attribution and remains consistent with the design's rejection of inheritance propagation. Receiver types are read from the compiled classes with `javap`. This changes the step 2b call edges that point at the three superclasses.

### 4. `uses` targets entities only (step 2c, 2026-10-24)
- **Choice.** The `uses` relationship targets entity classes only.
- **Why.** Follows Filippone et al.'s definition. The Table 8 weights are set for these definitions, so we should be consistent.
- **Effect.** We lose the connection between `PetController` and `PetValidator`.

### 5. The analyzer's JSON is the source; the parquet files are not loaded (step 2a, 2026-10-20)
- **Choice.** We use the analyzer's JSON files as the data source and don't load the parquet files.
- **Why.** The JSON is the analyzer's method-level output, which matches the database design. The parquet files are the parsing service's class-level roll-ups of the same data.
- **Effect.** The database only requires the analyzer's output. The parquet files remain in the snapshot as a possible validation check.

### 6. Node IDs are the analyzer's names (step 2a, 2026-10-20)
- **Choice.** Use the analyzer's names (`Class::method(params)`) for node IDs.
- **Why.** Every node matches the raw JSON with no translation required.
- **Effect.** A conversion will be required to join Actuator data, which names handlers as `Class#method` (step 2e). Note that we will need to update the design doc, whose example uses `#`.

### 7. Entities are matched on the short @Entity name (step 2a, 2026-10-20)
- **Choice.** Entities are matched on the `@Entity` name rather than `@jakarta.persistence.Entity`.
- **Why.** The analyzer could not locate the JPA annotations in the vets service and recorded them under a made-up name in the class's own package.
- **Effect.** Both vets entities (`Vet`, `Specialty`) are detected; matching the full name would find 5 of the 7.

### 8. Inherited Spring Data calls are credited to the held repository (step 2b, 2026-10-21)
- **Choice.** A call to an inherited Spring Data method (`save`, `findAll`) counts as a call to the repository that the calling class holds, when it holds exactly one.
- **Why.** Memo §5.3 credits these calls to the repository the class holds. Spring Data generates the method, which means it has no node, so the repository class is the target. The exactly-one rule avoids guessing when a class holds two.
- **Effect.** Adds 6 call edges. Without this rule, `VetResource` wouldn't have a call edge to its repository.

### 9. `references` come from the source text (step 2c, 2026-10-24)
- **Choice.** `references` relationships come from the field declarations in the source text.
- **Why.** The analyzer records field types without their generic parameters (`List<Pet>` is recorded as `java.util.List`).
- **Effect.** Without this, the domain graph loses 3 of the 5 domain associations (`Owner → Pet`, `Pet → Visit`, vets `Vet → Specialty`).

### 10. The shared-table edge is built from table rows, with weight 1.0 (step 2d, 2026-10-24)
- **Choice.** Two classes that map the same table get a `persists` edge with weight 1.0. The edge is built from the entity-to-table rows when the class graph is built, not stored.
- **Why.** Memo §5.1 left the edge's type and weight to the persists pass. A shared table is the strongest coupling (Newman ranks it above shared classes), and the design stores raw evidence rather than combined edges.
- **Effect.** The two `Vet` classes (table `vets`) are linked: the only edge in C1 that crosses the two services.

### 11. What an endpoint reaches (step 2f, 2026-10-25)
- **Choice.** An endpoint's reach starts at its handler and at the controller's `@ModelAttribute` and `@InitBinder` methods. It follows `calls`, `uses`, `persists` and `references` edges, every analyzed class a reached method names, and a Spring `Formatter<T>` wherever `T` is reached.
- **Why.** Reach sets both the dynamic weight and each service's required classes, so it must include every class a request needs. Spring runs the hooks before every handler, JPA loads eager associations, and a validator created with `new` or a formatter that Spring calls itself is invisible to a walk over calls alone.
- **Effect.** Every class is reached by at least one endpoint. Without these rules, `PetValidator`, `PetTypeFormatter` and `Specialty` were reached by none: singletons in C2, missing from every service outline, and wrongly flagged as dead code. Reach sets are larger and more alike (126 class rows), so the dynamic graph is denser.

### 12. The load profile for the data-collection run (step 4, 2026-10-25)
- **Choice.** One Locust user type covering all 16 endpoints, weighted 70 reads to 30 writes: owner list and owner detail 20 each; vet list and new visit 10 each; new owner and new pet 6 each; welcome 5; find form 4; owner edit and pet edit 4 each; the five GET forms 2 each; `/oups` 1. 10 users, 1–3 s between requests, 10 minutes, seed 42. Redirects are not followed, and the expected status (200, 302, or 500 for `/oups`) counts as success. Edits resubmit the existing data, and each run starts from a fresh database.
- **Why.** The design's mix (70 % reads: owner search, owner detail, vet list; 30 % writes: new owner, new visit), with small weights so every endpoint is covered (COV). Not following redirects keeps the measured mix equal to the scripted mix. Fixed before the run because the profile shapes C2. k6 was considered and not chosen (see the working log).
- **Effect.** About 3,000 requests per run, every endpoint exercised. The owner list's N+1 cost (modification B) grows slightly as new owners are added during the run.

### 13. `endpoint_load` comes from the access logs (step 5, 2026-10-25)
- **Choice.** Each service's access log is the source: only lines inside the Locust run's window count; a request whose template is an error page (`GET /oups` is logged as `/error`) is matched to its endpoint by its path; `failures` counts responses with status 400 or above; `p50_ms` and `p95_ms` are server-side, from the log's duration field.
- **Why.** The design makes each service's log the authoritative count. The design's note to take latency from Locust's CSV is not followed for this table: the logs time each request inside the service, the same way for every service, and Locust's client-side figures stay in the run folder.
- **Effect.** Counts equal Locust's exactly (2,936; clinic-core 2,638, vets 298). `GET /oups` shows 36 failures, all its deliberate 500s. Latencies are lower than Locust's by the network and client time.
