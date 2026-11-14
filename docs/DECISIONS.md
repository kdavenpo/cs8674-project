# Implementation decisions

This document records the design decisions that are not fully defined in the design document and freeze memo. Decisions 2, 3 and 11 add rules to the freeze memo and are recorded in its addenda (§9, 2026-10-24; §10, 2026-10-25); decisions 15–21 change the scope (§11 and §12, 2026-10-30) 22–24 settle the larger system within it, and 33–37 (2026-11-01 and 11-02) settle details of the larger system, the evaluation and the app; the others apply the design or the memo without changing it.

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

### 20. Grafana k6 as the load generator (k6 part reversed by decision 31), and a second subject system (scope change, 2026-10-30)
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

### 23. JMS queues are part of the graph (2026-10-31; static weight settled by decision 33)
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

### 26. Clustering details: the seed check and HDBSCAN (step 1b, 2026-10-31; HDBSCAN part superseded by decision 28)
- **Choice.** *Leiden seed check (memo §3):* C1 and C2 are re-run under seeds 1–10, and the number of seeds that give exactly the same partition as seed 42 is saved with the decomposition. *HDBSCAN:* `min_cluster_size` 2 (`min_samples` defaults to the same); distance 1 − w / (largest w), and 1 between classes with no edge. Afterwards, each cluster is split into the parts its own edges hold together (edges between its members), and any part smaller than 2 becomes noise. Each noise class is saved as a one-class cluster labelled `noise`. The superclass placement (decision 2) applies to the Leiden arms only.
- **Why.** With 20 classes, a minimum of 2 is the only size that leaves most classes in clusters. HDBSCAN needs a distance for every pair, so "no edge" has to be some number, and every such pair ties at 1; at that level, classes with nothing in common fall into whichever cluster is there. On PetClinic's dynamic graph, `WelcomeController` and `CrashController`, which share no traffic with anything, landed in the vets cluster; on the static graph, `OwnerController`, `PetController` and `PetTypeFormatter` formed a cluster with no edge between any two of them. Leiden never does this (its communities are always connected), so the split puts both algorithms on the same footing. The rule uses only the graph, so it applies to any system.
- **Effect.** In H2, `WelcomeController` and `CrashController` are noise instead of members of the vets cluster. Noise classes count as one-class services in the metrics, like decision 14's controllers.

### 27. Endpoint unit: controllers split into their endpoints (2026-10-31; made the only unit by decision 29)
- **Choice.** The graphs and clustering can run at one of two units. *Class* (the default) is as before. *Endpoint* replaces each controller with one node per endpoint; all other classes stay classes. A controller's method belongs to every endpoint that reaches it (handler, hooks and helpers, from the method-level reach of decision 11), the controller class itself to all its endpoints, and calls inside one controller are left out, so endpoints are linked only through the classes they use. In the dynamic graph an endpoint node is reached by itself. (As first built, both units could be run, saving the endpoint results as C0e, C1e, …; decision 29 removed the class unit.)
- **Why.** Traffic is measured per endpoint, so the class unit forces a controller's endpoints together even when their traffic touches different classes; the endpoint unit lets both signals, and both algorithms, separate them. It is also the unit of C3's moves (decision 17), so parents and child share one node set.
- **Effect.** PetClinic has 30 nodes (14 classes, 16 endpoints), 58 static and 166 dynamic pairs. A decomposition can now split a controller across services (threat 19b), which the metrics count. The published reference decompositions are class-level, so comparing an endpoint-unit decomposition with them needs each split controller mapped back to one class (to be decided with the metrics).

### 28. HDBSCAN dropped; Leiden is the only algorithm (2026-10-31)
- **Choice.** HDBSCAN is removed from the code and the plan (it was the second algorithm of decision 15; the HDBSCAN part of decision 26 no longer applies). Each run saves C0, C1 and C2 at the chosen level (C0e, C1e and C2e at endpoint level). RQ1 asks whether the static and dynamic signals disagree, at class and at endpoint level, measured against seed-to-seed variation.
- **Why.** On the pilot, HDBSCAN found 2 clusters and 12 noise classes on the static class graph, and 1 cluster and 23 noise nodes on the static endpoint graph. It is a density method for points in space; a small, sparse code graph gives it one distance (1) for most pairs, so it either finds almost nothing or, before the decision 26 split, groups nodes with no edge between them (`GET /` with `GET /oups`; `GET /owners/{ownerId}/edit` with `GET /vets` and `Specialty`). Graph shortest-path distances, the usual alternative, swing the other way: one cluster of 25 of the 30 endpoint-level nodes. Making it work would be a study of its own. The plan had it first in the cut order; the scope has since grown (endpoint level, DDDSample, queues), and the code is smaller without it.
- **Effect.** Fewer decompositions and comparisons (one Jaccard, C1–C2, per level); no noise handling in the metrics. RQ1 loses its change-of-algorithm check (threat 19c); a second algorithm is future work. The pilot's HDBSCAN results are recorded here and in the go/no-go note, not in the database.

### 29. Endpoints are the only unit (2026-10-31)
- **Choice.** The graphs and the clustering use one node set: every endpoint, and every analyzed class except the controllers, which their endpoints replace (decision 27's rules). The class unit and the `unit` option are removed; each run saves C0, C1 and C2 at this level. Where a class-level comparison is needed (the published reference decompositions, Filippone et al.), it is made on the classes the two share, which are all classes except the controllers; if a controller must be placed, it goes where most of its endpoints went.
- **Why.** Which controller an endpoint sits in is often the developer's convenience, not a design decision; the endpoint is the unit traffic measures and the unit a person moves in C3 (decision 17), so the parents and C3 now share one node set. On the pilot the endpoint level was also the more informative: static and dynamic split different controllers (C1 splits `PetController` into its form pages and its saves; C2 splits `GET /owners` from the rest of `OwnerController`), which the class level cannot show. One unit keeps the code and the results small.
- **Effect.** The class-level pilot results (C1: six clusters, including `OwnerRepository` with `Visit` and `VisitController`; C2: one large clinic-core cluster plus `PetController` with `PetValidator`) are recorded in the go/no-go note, not in the database. Decision 14 now concerns the endpoints `GET /` and `GET /oups`. The study does not replicate Filippone et al.'s class graph exactly (threat 21d).

### 30. The metrics for step 1c (2026-10-31)
- **Choice.** Each decomposition (C0, C1, C2) is scored on both graphs, static and dynamic: six sets of two metrics. *SM* (structural modularity, Jin et al.): mean cohesion of the services minus mean coupling between them, using the graph's weights divided by its largest weight; higher is better. *ICP* (cross-service coupling): the share of the graph's total weight that crosses services; lower is better. Also reported: *Jaccard* (pair-counting) between C1 and C2, against δ = 0.35; the *controllers each decomposition splits*; and a *resolution sweep* (0.5, 0.75, 1.0, 1.5, 2.0) scoring C1 and C2 at each setting the same way (`scratch/resolution_sweep.py`; printed, not saved as decompositions). Results go to `metric_result`.
- **Dropped:** IFN (at endpoint level it is the number of endpoints per service, which mostly restates the cluster count); Q (the score Leiden itself maximizes, so circular, and SM covers cohesion against coupling); COV as a per-run metric (all 16 endpoints were exercised; coverage stays in the loader's data report); Jaccard against C0 (C0 has two clusters, so it mostly measures cluster count).
- **Why.** Scoring every decomposition on both graphs shows directly whether the static and dynamic signals pull in different directions (does C1 win on the static graph and C2 on the dynamic one?). *ICP simplification:* Sellami et al.'s ICP counts call edges only, with a log weighting; using the graph's own weights lets one definition serve both graphs. The sweep checks that the C1–C2 disagreement does not hinge on resolution 1.0, which stays the reported setting (memo §3).
- **Effect.** The runtime estimate is step 1d. A resolution slider is added to the app (Nov 12).

### 31. Trims: Locust stays, fewer extras (2026-10-31)
- **Choice.** k6 is dropped: the larger system's load test uses Locust, like PetClinic's, and there is no PetClinic k6 re-run (reverses the k6 part of decision 20). The app's per-endpoint flow picture is dropped. Porting to k6 is future work.
- **Why.** Locust already works end to end and the loader reads its output; k6 would cost a port and a loader change for no research gain, and the counts come from the access logs either way (decision 13). The flow picture is drawing work beyond what C3 needs. Both trims keep the study small enough to understand fully.
- **Effect.** Threat 14a no longer applies. Converting to k6 later is easy, since only the loader's run window depends on the load tool.

### 32. Step 1d: remote calls per request (2026-10-31)
- **Choice.** For each endpoint and each decomposition, the calls a request can make are the static `calls` edges whose calling method is in the endpoint's reach (decision 11); a controller's methods stand for the endpoint itself, any other method for its class. A call whose two ends are in different services counts as one remote call. Weighting each endpoint by its measured requests gives the expected remote calls per request. Both are saved to `metric_result` (`remote_calls` per endpoint, `remote_calls_per_request` per decomposition), next to each endpoint's measured p50 and p95.
- **Why.** It turns a decomposition into the runtime cost it would add if deployed, using only the data already collected (decision 16). Turning remote calls into milliseconds needs the measured cost of one remote call, which comes later (Nov 12 milestone).
- **Effect.** Each distinct call (caller method to callee) counts once: a loop counts once (threat 12a), and every call the request can reach counts, whichever branch it takes (threat 13a). The metrics of step 1c now replace only their own rows, so the two steps can be re-run in any order. Calls are assumed to run one after another: true within a PetClinic request, but a service that makes remote calls in parallel waits only for the slowest, so the count would overstate its latency. Work behind a queue runs after the request returns (DECISIONS 23); for DDDSample, the remote calls of queue consumers are counted separately as background calls, which add load but not request latency (threat 19a).

### 33. A queue links its sender and consumer with a `calls` edge (2026-11-01)
- **Choice.** A queue is not a graph node, just as a table is not one. The class that sends to a queue and each class that consumes from it get a `calls` edge (λ 0.8), as two classes that map the same table get a `persists` edge (decision 10). `publishes` and `subscribes` stay as stored facts in `edge_fact`, and reach still follows publisher → queue → consumer (decision 23). Settles decision 23's "proposed 0.8, as `calls`"; the planned sensitivity check on C1 is dropped.
- **Why.** Sending a message is an asynchronous call. Using Filippone's existing `calls` type keeps Table 7 to his five types instead of inventing a λ for messaging, which no study supports.
- **Effect.** Because the static weight sums distinct edge types, a sender and consumer that also call each other directly gain nothing from the queue. Design §9.2 and §6.2 updated (report working doc v3). Threat 21c revised.

### 34. A service view in the app; the database is the export (2026-11-02)
- **Choice.** For a chosen service, the app lists what is needed to build it: its members (classes and endpoints, with requests per endpoint), the methods other services call into it (the API it provides), the methods it calls in other services (the clients it needs), and the tables and queues it uses, flagging any table shared with another service. No separate export: the decomposition and its moves are in the SQLite database, which can be queried directly; the README documents its tables with example queries.
- **Why.** The tool does not change the code, so its output must be enough for a team to build the services. The service's boundary (provides, needs, shared data) is that; a per-endpoint reach table answers a narrower question and is not built. The provides/needs lists are the calls whose ends fall in different services, the same set the remote-call estimate counts (decision 32), so the view and the metric agree.
- **Effect.** About ½–1 day, Nov 12 milestone. It is the build sheet for deploying Cargo Tracking's C3 (Nov 28). Replaces the flow picture dropped in decision 31.

### 35. No comparison with Cargo Tracking's published decompositions (2026-11-02)
- **Choice.** C1, C2 and C3 are not compared with the two published decompositions of Cargo Tracking (Filippone et al., 2023, which also reports Baresi et al.'s; Sun et al., 2024). The report names them in §6 as context only. Future work.
- **Why.** They group mainly domain classes, so any comparison covers only a handful of the graph's nodes or rests on assignments invented for the rest; they describe an older version of the code (104 classes against this fork's 94); and they are not needed for RQ1–RQ3. The time goes to the service view (decision 34) and the request ID (decision 37) instead.

### 36. "Cargo Tracking" in the report (2026-11-01)
- **Choice.** The report calls the main-study system Cargo Tracking, introduced once as "Cargo Tracking (the DDDSample project)". Code, folders, the repository and these decisions keep `dddsample`.
- **Why.** Cargo Tracking is the name the decomposition literature uses (Filippone et al.; Service Cutter; Sun et al. say "Cargo Application"); DDDSample is the repository's name.

### 37. A request ID in the deployed C3: remote calls measured per endpoint (2026-11-02)
- **Choice.** In the deployed C3 of Cargo Tracking, a small servlet filter gives each external request an ID (or keeps one it receives) and the HTTP client passes it on to downstream calls; each service's access-log pattern records it. The loader groups the calls between services by ID, giving the measured remote calls per request to each endpoint. Measured latency per endpoint comes from the entry service's access log, as before (decision 13).
- **Why.** RQ2 asks whether *statically computed* coupling predicts runtime cost. Comparing the static count of remote calls with the measured count tests that directly, and separates an error in the count (branches never taken, loops counted once; threats 12a, 13a) from an error in the cost per call (parallel calls, the network). Latency alone cannot tell them apart.
- **Effect.** About ½ day, Nov 28 milestone, first on the cut list; without it, remote calls are compared system-wide (calls between services ÷ external requests). Replaces the deferred `X-Caller` header for the deployed system. PetClinic is not deployed and needs nothing.

### 38. The bytecode extractor replaces the analyzer; the regression check; constructor calls (2026-11-07)
- **Choice.** `loader/extract_bytecode.py` reads `javap -v -p` output of the compiled classes (`data/bytecode/2026-11-07`) into `facts.json`, and `loader/load_static.py` loads that instead of the analyzer's output (decisions 19, 25). Decision 25's interface rule is built; the three PetClinic workarounds it names are gone, replaced by rules on the bytecode: a call's receiver is read from the call itself (decision 3 without the separate javap pass), a call to a method inherited from outside the analyzed classes counts against the receiver's class (memo 5.3, now for any such method, not only for the one repository field a class holds), and a call is a write when the method it reaches is Spring Data's own `save…` or `delete…`. Four further choices, each made on method rather than to match the analyzer:
  - **Inherited methods.** A class keeps a method node for each method it inherits from an analyzed superclass (`Owner::getId()`); a call through the subclass counts against that node (decision 3: the code depends on the receiver, and crediting the declaring class would make BaseEntity a hub), and the endpoint closure goes on into the inherited code.
  - **Constructor calls count as calls** (`new PetValidator()` in PetController's `initPetBinder` hook). Creating an object is a code dependency, and in the bytecode an ordinary call; the analyzer missed them only because a Java source parser does not treat `new` as a method call. Left out: a constructor's call to its superclass's constructor, which is inheritance, already an `extends` edge. Remote calls treat a constructor like any other call, the same simplification already made for an entity's getters (threat 19a).
  - **`@ConfigurationProperties` classes, and the classes nested in an excluded class, are excluded** with the configuration classes (memo 5.2): they hold settings. This leaves out `VetsProperties` and its `Cache` record, which the analyzer did not list (it skips records).
  - **The types a method names** are its own parameter, return and local types, the classes it creates, casts or checks, and the fields it touches; not the parameter and return types of the methods it calls, which the source need not name (`pet.getType() == null` names no PetType). Local types come from the debug information Maven compiles in by default (threat 22).
- **Why.** The pipeline must run unchanged on Cargo Tracking, which the analyzer was not built for; where the analyzer's output reflected a limit of source parsing rather than a choice, the bytecode's fact is used.
- **Effect (regression check, 2026-11-07).** With constructor calls left out, the load matched the pilot's `project.db` exactly in every `edge_fact` row (157), both graphs (58 and 166 pairs), the class-level endpoint reach and remote calls per request, so the extractor and the other three rules are checked. Counting constructor calls then adds 5 call rows: 11 static pairs gain a `calls` edge (the PetController endpoints and OwnerController's form endpoints with the entities they create, 0.6 to 1.4; the four pet endpoints with PetValidator, 0 to 0.8), giving 62 static pairs; the dynamic graph is unchanged. The pilot was re-run on this load (2026-11-07): C2 is unchanged; C1 no longer splits PetController (all four pet endpoints join Pet and PetValidator), and J(C1, C2) moved from 0.315 to 0.367, just above the 0.35 cut-off. The cut-off and resolution stay as fixed in advance; the pilot is reported as borderline (threat 22a; `docs/PILOT_RESULTS_2026-11-01.md` revised). Differences not used by the analysis: 12 more method nodes (the constructors javac writes where the source has none); in `endpoint_reach`, a superclass is reached one hop later and its inherited methods are listed; `node.file_path` is no longer filled. The capture was rebuilt with `mvnw clean compile`: the earlier classes came from the IDE's Eclipse compiler (see `data/bytecode/2026-11-07/README.md`).

### 39. C3's starting parent: the higher average SM over both graphs (2026-11-07)
- **Choice.** C3 starts from the parent (C1 or C2) whose SM, averaged over its two scores (measured against the code and against the traffic), is higher; a tie goes to C1. Refines memo §1 rule 1, written when SM had one score.
- **Why.** Each decomposition is now measured against both graphs (decision 30), and the memo does not say which SM picks the parent. Fixed before Cargo Tracking's results exist, so the choice cannot follow them. Both scores are computed before any runtime measurement, as rule 1 requires.
- **Effect.** Pilot: C1 averages 0.081 (0.081 code, 0.082 traffic) and C2 0.059 (0.040, 0.079), so C1 starts; it would under either single score too.

### 40. The cost of one remote call, and the latency estimate (2026-11-08)
- **Choice.** One remote call costs the median time of a GET to an endpoint that does no work (`/actuator/info` on the running vets service), called over localhost from one client connection: 2,000 timed calls after 200 warm-up calls (`load/remote_call_cost.py`). For each endpoint, the estimate adds its remote calls (decision 32) times that cost to its measured p95; the figure for a decomposition is the average of these per-endpoint estimates, weighted by each endpoint's share of the traffic. It is an average of per-endpoint p95s, not the p95 of all requests.
- **Why.** When in-process code moves to another service, the call adds the HTTP round trip and the framework's dispatch; the callee's own work is done either way. An endpoint that does no work isolates what is added. The median resists the occasional slow call on this hybrid CPU (ENVIRONMENT.md). Fixed before Cargo Tracking's deployment, which tests the estimate (decision 16).
- **Limits.** The client is Python, not the Java HTTP client a service would use; the body is an empty JSON object, so serializing a real payload is not counted; the call stays on loopback rather than crossing a container network; and adding remote calls × the median to a p95 assumes the calls add no tail of their own. `GET /vets`, a real endpoint, is timed alongside for comparison. The deployed C3 of Cargo Tracking shows how far these leave the estimate off.

### 41. Teams are the starting services (2026-11-13)
- **Choice.** For the app's team view, each node's team is the starting service that owns it (clinic-core or vets; for Cargo Tracking, cargo-core or pathfinder). Replaces the plan's synthetic mapping file.
- **Why.** In the starting system each service is run by the team that owns it, so this is the one assignment that is not invented. A service that mixes both teams' code needs them to coordinate (Conway's law).
- **Effect.** Coloring by team matches C0; each decomposition lists the services that span teams. At resolution 1.0 no PetClinic service does; at 0.5, C1's merge of the visits with the vets service would.

### 42. The memo's guidance as suggested moves (2026-11-13)
- **Choice.** The app turns the memo's guidance (§1) into a suggested move for each node that C1 and C2 place differently, worked through as the memo says: endpoints from the highest traffic down, then classes (`analysis/guidance.py`). The expert switches a suggestion on, recorded as following the guidance (the app shows each suggestion's change to every metric and can ring its node in the graph), or adds a different move, recorded as a departure with its reason. Three readings the memo leaves open:
  - **"Placed differently"** means the node's service-mates differ between C1 and C2; the two parents' service ids cannot be compared.
  - **A parent's placement inside C3** is the C3 service holding most of the node's service-mates in that parent, or a service of its own when it has none there. This works whichever parent C3 starts from.
  - **An endpoint's write path** is the repositories whose inherited `save…` or `delete…` its request reaches, and the entities they write (cascades included). "Keep writes local" prefers the parent whose service holds all of it. Superclasses get no suggestion: they follow their subclasses (decision 2).
- **Why.** Applying the guidance by hand is slow and error-prone, and the memo asks for the number of moves that followed or departed from it. The decision stays the expert's: nothing is moved unless the expert switches it on.
- **Limits.** A repository called through an inherited read (`findAll`) and an inherited write is counted as written by both kinds of caller; PetClinic has no such repository. Seeing a suggestion first may anchor the expert's judgment (threats to validity). *Added 2026-11-14:* each suggestion lists the goals it helps and hurts (`explore.GOALS`): a goal is helped when every one of its metrics that changes moves the better way, and hurt when every one moves the worse way. The goals only label the suggestions; they do not add or rank moves (goal-driven suggestions are future work). Pilot, starting from C1: 8 suggestions (`GET /owners` to a service of its own; the new-visit POST, Owner, OwnerRepository and Visit toward the services that write them; PetType, PetTypeFormatter and clinic-core's Vet toward the owners service); starting from C2, none.

### 43. The expert may start C3 from the other parent (2026-11-14)
- **Choice.** C3 still starts from the parent with the higher average SM (decision 39), but the app lets the expert start from the other one instead, for instance when ICP or remote calls matter more to them than SM. C3's saved parameters record the parent used and the one the rule picks; `analysis.reconcile` takes it as an optional third argument. Switching clears the moves, because they name the starting parent's service numbers.
- **Why.** Which parent is the better start depends on which metric the expert weighs most, and that is the expert's judgment, not the tool's. The default keeps decision 39, so a run that does not switch is unchanged.
- **Effect.** The pilot's C3 is reported with the parent it started from and whether that was the rule's pick. Starting from C2 gives no suggested moves: for PetClinic the guidance already places every node as C2 does, so every move from C2 is the expert's own.

### 44. The expert sees the runtime estimate while building C3 (2026-11-14)
- **Choice.** The app shows remote calls per request and the estimated p95 (decision 40) for C3 and for each suggested move, beside SM and ICP. Memo §1 rule 3 is read as banning measured results of a deployed decomposition (p95, throughput, error rate); the estimate is not one, because it uses only the starting system's load test, which the judgment may use as dynamic data, and the measured cost of one call.
- **Why.** Recomputing the evaluation metrics on the expert's revision is part of the tool's design (report §5.4) and RQ3 includes estimated runtime cost; hiding these rows would leave the expert without the cost a split adds at runtime, which is often what a move trades against SM.
- **Limits.** The estimate stands in for the outcome Cargo Tracking's deployment measures, so the expert can steer toward it; C3 doing better than its parents on the metrics shown is partly expected (threats 20c). The measured runtime of the deployed C3 stays unseen until C3 is fixed, so the test of the estimate is unaffected.
