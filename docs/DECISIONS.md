# Implementation decisions

This document records the design decisions that are not fully defined in the design document and freeze memo. Decisions 2, 3 and 11 add rules to the freeze memo and are recorded in its addenda (§9, 2026-10-24; §10, 2026-10-25); decisions 15–21 change the scope (§11 and §12, 2026-10-30) and 22–24 settle the larger system within it; the others apply the design or the memo without changing it.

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

### 14. `WelcomeController` and `CrashController` stay in clusters of their own (Nov 1, 2026-10-30)
- **Choice.** No rule places these two controllers. Where Leiden leaves each in a one-class cluster, it is reported as it is.
- **Why.** Neither calls, uses or reaches any other class (the home page and a deliberate error page), so no signal says where they belong; a placement rule would invent one. Placing them is left to the human, in C3.
- **Effect.** C1 and C2 each likely include two one-class clusters, flagged as outliers under memo §1 rule 5, and counted in the metrics as they stand.

### 15. Two graphs and two algorithms (scope change, 2026-10-30)
- **Choice.** The domain graph, the context map, Louvain and the Filippone calibration are dropped. RQ1 uses the static and dynamic graphs, each clustered with Leiden and HDBSCAN.
- **Why.** None of the three research questions needs the domain graph; the time goes to the critical path.
- **Effect.** Four decompositions (C1, C2 and two HDBSCAN arms) plus the starting system as baseline. HDBSCAN is the first thing to cut if the schedule slips.

### 16. RQ2 by estimate, tested on one deployment (scope change, 2026-10-30)
- **Choice.** Each decomposition's runtime cost is estimated: every endpoint's measured baseline latency plus its remote hops times the measured cost of one remote call, weighted by its traffic. C3 alone is deployed as real services on PetClinic, and its measured latency is compared with its estimate. Deploying C1 and C2 is a stretch goal.
- **Why.** Deploying every decomposition means rewriting every boundary-crossing call for each one, which was most of E2's cost. One deployment shows real behaviour and tests whether the estimates can be trusted.
- **Effect.** RQ2 reports estimated cost for all decompositions and measured cost for C3. The full E2 matrix moves to future work.

### 17. C3 moves endpoints or classes, measured at method level (scope change, 2026-10-30)
- **Choice.** A move names an endpoint or a class. Moving an endpoint moves its handler method, which may split its controller between services. C3 starts from the parent with the higher SM (memo §1 rule 1). Metrics are computed at method level: each method belongs to its class's service unless a move places it elsewhere.
- **Why.** A controller can combine endpoints that belong in different services, and moving whole classes cannot separate them. Calls are stored method to method, so method-level metrics need no new data.
- **Effect.** Splitting a controller goes slightly beyond lift and shift; it is recorded as a small exception. Clustering itself stays at class level.

### 18. A Streamlit app in place of the interactive canvas (scope change, 2026-10-30)
- **Choice.** A small Streamlit app shows C1 and C2 side by side on one fixed layout, lets the user pick the algorithm, takes moves through a form (saved to the moves file), and redraws C3 with its updated metrics and estimated cost after each move. Endpoints appear as small nodes on their controllers, tables optionally; a separate picture shows one endpoint's full flow.
- **Why.** RQ3 needs a human to make and see moves, not a drag-and-drop canvas. Streamlit keeps the tool in Python with no front-end code.
- **Effect.** The FastAPI layer, Cytoscape canvas, overlays and drill-down move to future work.

### 19. A bytecode extractor replaces Sellami's tools (scope change, 2026-10-30)
- **Choice.** The static data comes from `javap` output of the compiled classes: classes and methods, calls with their receivers, field types with generics, annotations, and constructor calls. It is checked against the current PetClinic database.
- **Why.** Five corrections were needed to Sellami's analyzer (threat 11a), and the compiled classes record each directly. One source also makes the second system simpler to extract.
- **Effect.** When it lands, decisions 3, 7, 8 and 9 and memo §5.3 describe workarounds that are no longer needed; they stay as the record of the PetClinic data loaded before.

### 20. Grafana k6 as the load generator, and a second subject system (scope change, 2026-10-30)
- **Choice.** Load tests move from Locust to k6, run in Docker from an image pinned by version and digest, with the profile of decision 12; the PetClinic baseline is run again with k6 (run 2) and compared with run 1. A second Spring + JPA system with a service layer is added (candidate `citerus/dddsample-core`): bytecode extraction, one k6 run, static and dynamic graphs, Leiden and HDBSCAN; its decompositions are not deployed.
- **Why.** k6 is the tooling used at work. The counts and latencies come from the access logs (decision 13), so the load tool does not change what is measured. The second system tests the clustering and graphs on a richer structure than PetClinic.
- **Effect.** Run 1 stays as the Locust record. The second system's deployment is a stretch goal.

### 21. PetClinic is the pilot; a larger system is the main study (scope change, 2026-10-30)
- **Choice.** PetClinic is used to work out the method and the tooling: graphs, clustering, C3 in the app and the runtime estimate, but no deployment. A larger Spring + JPA system with a service layer (candidate `citerus/dddsample-core`, to be checked) goes through the same pipeline, unchanged, and its C3 is the one deployed. This replaces the PetClinic deployment in decision 16 and the 'not deployed' second system in decision 20.
- **Why.** PetClinic has one shared table, no calls between services and no service layer, so its decompositions have little to show and deploying one would mostly confirm that a tiny app still works when split. The larger system has real cross-service calls, so its deployment measures something, and running it through unchanged code tests that the tool works on any Spring + JPA project.
- **Effect.** RQ1 and RQ3 are reported on both systems; RQ2's estimates on both, its deployment on the larger system. The larger system probably starts as a monolith, so its comparisons are between decompositions rather than before and after. If it slips, the study falls back to PetClinic with estimates only.

### 22. DDDSample is the larger system (2026-10-31)
- **Choice.** `citerus/dddsample-core` (Cargo Tracking), forked and pinned. DayTrader (`WASdev/sample.daytrader7`) was considered and set aside; SpringBlog and JPetStore were ruled out.
- **Why.** DDDSample passes every must-have: Spring Boot 3.3, Java 17, Spring Data JPA, MIT licence, maintained (June 2025), in-memory HSQLDB with sample data. 94 classes, 6 entities and 3 embedded values, 12 endpoints, a service layer, five JMS queues, and two published reference decompositions (Baresi et al. via Filippone; Sun). DayTrader is Java EE 7 with no Spring, and one servlet serves most operations through an `action` parameter, so the access log cannot tell its endpoints apart; supporting it needs a Java EE adapter (future work). SpringBlog is Boot 1.5 from 2018; JPetStore uses MyBatis, not JPA.
- **Effect.** The extractor must also handle method-level `@RequestMapping(method = ...)`, which DDDSample uses.

### 23. JMS queues are part of the graph (2026-10-31)
- **Choice.** Each queue is a `queue` node. A method that sends to it (`JmsOperations`/`JmsTemplate` `send` or `convertAndSend`) gets a `publishes` edge to it; each consumer (`@JmsListener`, a `MessageListener`, or a listener bean wired to a named queue, as in DDDSample's `InfrastructureMessagingJmsConfig`) gets a `subscribes` edge from it. Senders and consumers are joined by queue name or bean name. Reach follows publisher → queue → consumer. The static weight for the class pair publisher–consumer is set before clustering (proposed 0.8, as `calls`), with a sensitivity check on C1.
- **Why.** Asynchronous messaging is real coupling between business areas and is barely covered in the decomposition corpus. The schema already has the node and edge types.
- **Effect.** Consumers run outside HTTP requests, so their dynamic weight is inferred from the publishing endpoint's traffic (threat 21b). Deployment adds an ActiveMQ container.

### 24. DDDSample starts as two running services: cargo-core and pathfinder (2026-10-31)
- **Choice.** The route finder (`com.pathfinder`, 7 classes, no database) moves into its own module and Spring Boot app with one endpoint. `ExternalRoutingService` calls it over HTTP instead of in-process. No other split is made by hand.
- **Why.** DDDSample's own notes describe `com.pathfinder` as a separate application kept in the source tree for developer convenience, so this is the analogue of PetClinic's clinic-core and vets. It gives the tooling a real service-to-service call, which PetClinic does not have, and a starting baseline (`parent_service`) with two services.
- **Effect.** Replaces "probably starts as a monolith" in decision 21. The extractor finds the HTTP client call, so the link is known statically. Behaviour is checked before and after the split (threat 21a). If time runs short, the fallback is a module split inside one app.

### 25. Rules made general: calls through interfaces (2026-10-31; built with the bytecode extractor, decision 19)
- **Choice.** One rule is added: a call to an interface method also counts as a call to that method in every analyzed class that implements the interface, including interfaces that extend it and supply a default method. With receivers read from the bytecode, this replaces three PetClinic-specific rules, which are removed: the credit of an inherited Spring Data call to the one repository field a class holds (memo §5.3, decision 8); read or write judged by the repository method's own name (a call is a write when it reaches one of Spring Data's own `save…` or `delete…` methods); and the analyzer corrections (decisions 7 and 9).
- **Why.** The tooling must run unchanged on any Spring + JPA system. DDDSample calls almost everything through interfaces (facade, booking, routing, events) and reaches its repositories through plain domain interfaces (`CargoRepository`) extended by Spring Data ones (`CargoRepositoryJPA`), whose default `store()` calls `save`; under the old rules most of its calls and every database link would be lost. PetClinic has no such interfaces, so its re-extracted database must be identical, which serves as the regression check.
- **Not built (limitations, recorded in threat 22):** an `@Embeddable` is not treated as mapping its owner's table (it is already linked to the owner through fields and calls); an entity with no `@Table` gets no table node (JPA's default name is not applied); `uses` still points only at entities (decision 4), so value classes with no other link become single-class clusters for the human to place (as in decision 14).
