# Cargo Tracking results, 2026-11-16

Katie Davenport

Results of steps 1a–1d on Cargo Tracking (DDDSample), the study's second system, following Section 15 of the report and the PetClinic pilot (`PILOT_RESULTS_2026-11-01.md`), with the full member lists and per-endpoint data kept here as the record. C3 is in section 6; its deployment, measured against the estimate (RQ2), is in `CARGO_DEPLOYMENT_2026-11-22.md`.

## Setup

| | |
|---|---|
| System | DDDSample split into two running services, cargo-core and pathfinder (DECISIONS 24, 47); fork `kdavenpo/dddsample-core`, branch `subject-system`, static capture at `257299b`, run at `4c65403` (DECISIONS 54) |
| Static data | Bytecode extractor on `javap -v -p` of both apps (`data/bytecode/2026-11-15`, facts in `data/static/2026-11-15`), with DDDSample's data-object markers (`data-markers.txt`, DECISIONS 52) |
| Dynamic data | Locust run `2026-11-16-cargo-run1`: 3,042 requests to cargo-core's 12 endpoints, all exercised; 322 calls from cargo to pathfinder's `GET /paths`, told apart by request ID (DECISIONS 54) |
| Nodes | 107: 13 endpoints and 94 classes (each controller replaced by its endpoints). The run reached 89 of them; the scores below are taken over those 89 (DECISIONS 56) |
| Static graph | 316 weighted pairs (265 among the 89 reached nodes) |
| Dynamic graph | 2,060 weighted pairs |
| Algorithm | As for the pilot: Leiden, modularity, resolution 1.0, iterate until stable, seed 42; superclasses placed with most of their subclasses. Seed check reported as exact matches and as Jaccard with seed 42 (DECISIONS 55) |
| Metrics | As for the pilot: Jaccard C1–C2 (cut-off 0.35); SM with its terms and ICP, each against both graphs; remote calls per request and estimated p95; resolution sweep |

To reproduce:
```
python -m loader.extract_bytecode data/bytecode/2026-11-15 data/static/2026-11-15/facts.json
python -m loader.load_static data/static/2026-11-15/facts.json data/cargo.db data/bytecode/2026-11-15/data-markers.txt
python -m loader.load_dynamic data/dynamic/2026-11-16-cargo-run1 data/cargo.db
python -m analysis.cluster data/cargo.db 2026-11-16-cargo-run1
python -m analysis.metrics data/cargo.db 2026-11-16-cargo-run1
python -m analysis.runtime data/cargo.db 2026-11-16-cargo-run1 data/dynamic/2026-11-08-remote-call/summary.json
python -m scratch.resolution_sweep 1.0 data/cargo.db 2026-11-16-cargo-run1     # also 0.5, 0.75, 1.5, 2.0
```

## 1. Decompositions (report §15.2)

C1 has 10 services and C2 has 18, but only 8 and 5 of them hold a node the run reached. The rest are classes no request reached, which the traffic graph cannot place: C2 leaves each in a service of its own (13 one-class services), and C1 places them with related code (two of its services hold only such classes). The 18 classes the run did not reach are code that runs at startup or on a schedule (`SampleDataGenerator`, `UploadDirectoryScanner`), classes nothing uses (the five Specification classes), interfaces with no calls through them (`DomainEntity`, `DomainEvent`, `ValueObject`, `HandlingReportService`) and a few helpers. They are marked * below.

The two splits agree on one thing: pathfinder's code, the contract and cargo's `PathfinderClient` form a service. Otherwise they cut the system differently. **C1 follows the code's layers and aggregates**: tracking and handling (cargo, handling events and the services that record them), the admin web layer (all eight admin endpoints and the booking facade), routing (itinerary, location, the routing service), the delivery view, voyages, and the handling-report parser; it keeps every controller whole. **C2 follows the requests**: one large service of 41 nodes holds the domain model with the busiest pages (list, show, register, change destination, the tracking API); routing a cargo (select itinerary and assign route) joins pathfinder with the booking service; handling reports form a service with the handling service and the queue consumers; the tracking pages form another; and the two admin form pages a fifth. C2 splits CargoAdminController three ways.

Leiden's result depends more on the seed here than in the pilot (section 1.4).

### C0: starting system (2 services)

| | Members |
|---|---|
| 0 (cargo-core) | all 12 cargo-core endpoints and the 87 other classes not listed under 1 |
| 1 (pathfinder) | `GET /paths`, GraphTraversalService, TransitEdge, TransitPath, GraphDAO, GraphDAOStub, GraphTraversalServiceImpl |

The three `com.pathfinder.api` classes are compiled into both apps; they are one node each, placed with pathfinder (DECISIONS 53).

### C1: Leiden, static graph (10 services; 8 with a node the run reached)

Superclasses moved after Leiden: BookingService, HandlingEventService, VoyageRepository, RoutingService, DomainEntity, DomainEvent, ValueObject.

| | Members |
|---|---|
| 0 | `GET /api/track/{trackingId}`, `GET /track`, `POST /handlingReport`, `POST /track`, ApplicationEvents, BookingService, CargoInspectionService, HandlingEventService, BookingServiceImpl, CargoInspectionServiceImpl, HandlingEventServiceImpl, Cargo, CargoFactory, CargoRepository, TrackingId, HandlingEvent, HandlingEventRepository, HandlingHistory, DomainEntity*, DomainEvent*, CargoHandledConsumer, JmsApplicationEventsImpl, SimpleLoggingConsumer, CargoRepositoryJPA, HandlingEventRepositoryJPA, TrackCommand, TrackCommandValidator |
| 1 | `ANY /admin/list`, `ANY /admin/pickNewDestination`, `ANY /admin/registration`, `ANY /admin/selectItinerary`, `ANY /admin/show`, `POST /admin/assignItinerary`, `POST /admin/changeDestination`, `POST /admin/register`, BookingServiceFacade, LocationDTO, RouteCandidateDTO, BookingServiceFacadeImpl, LocationDTOAssembler, RegistrationCommand, RouteAssignmentCommand, RouteAssignmentCommand$LegCommand |
| 2 | Itinerary, Leg, RouteSpecification, Location, LocationRepository, UnLocode, RoutingService, LocationRepositoryJPA, ExternalRoutingService, SampleDataGenerator$1*, SampleLocations*, CargoRoutingDTO, LegDTO, CargoRoutingDTOAssembler, ItineraryCandidateDTOAssembler |
| 3 | Delivery, Delivery$1, HandlingActivity, RoutingStatus, TransportStatus, HandlingEvent$Type, ValueObject*, CargoTrackingViewAdapter, CargoTrackingViewAdapter$1*, CargoTrackingDTO, CargoTrackingDTOConverter, CargoTrackingDTOConverter$1, HandlingEventDTO |
| 4 | DateUtils*, CarrierMovement, Schedule*, Voyage, Voyage$Builder*, VoyageNumber, VoyageRepository, VoyageRepositoryJPA, SampleVoyages*, CargoTrackingViewAdapter$HandlingEventViewAdapter |
| 5 | `GET /paths`, GraphTraversalService, TransitEdge, TransitPath, GraphDAO, GraphDAOStub, GraphTraversalServiceImpl, PathfinderClient, PathfinderClient$1 |
| 6 | CannotCreateHandlingEventException, HandlingEventFactory, UnknownCargoException, UnknownLocationException, UnknownVoyageException, SampleDataGenerator* |
| 7 | AbstractSpecification*, AndSpecification*, NotSpecification*, OrSpecification*, Specification* |
| 8 | HandlingEventRegistrationAttemptConsumer, HandlingEventRegistrationAttempt, HandlingReportParser, UploadDirectoryScanner*, HandlingReport |
| 9 | HandlingReportService* |

### C2: Leiden, dynamic graph (18 services; 5 with a node the run reached)

Superclasses moved after Leiden: AbstractSpecification, DomainEntity, DomainEvent, ValueObject, Specification.

| | Members |
|---|---|
| 0 | `ANY /admin/list`, `ANY /admin/show`, `GET /api/track/{trackingId}`, `POST /admin/changeDestination`, `POST /admin/register`, Cargo, CargoFactory, CargoRepository, Delivery, HandlingActivity, Itinerary, Leg, RouteSpecification, RoutingStatus, TrackingId, TransportStatus, HandlingEvent, HandlingEvent$Type, HandlingEventRepository, HandlingHistory, Location, LocationRepository, UnLocode, CarrierMovement, Voyage, VoyageNumber, AbstractSpecification*, DomainEntity*, DomainEvent*, Specification*, ValueObject*, CargoRepositoryJPA, HandlingEventRepositoryJPA, LocationRepositoryJPA, BookingServiceFacade, BookingServiceFacadeImpl, RegistrationCommand, CargoTrackingDTO, CargoTrackingDTOConverter, CargoTrackingDTOConverter$1, HandlingEventDTO |
| 1 | `ANY /admin/selectItinerary`, `POST /admin/assignItinerary`, `GET /paths`, GraphTraversalService, TransitEdge, TransitPath, GraphDAO, GraphDAOStub, GraphTraversalServiceImpl, BookingService, BookingServiceImpl, RoutingService, ExternalRoutingService, PathfinderClient, PathfinderClient$1, CargoRoutingDTO, LegDTO, RouteCandidateDTO, CargoRoutingDTOAssembler, ItineraryCandidateDTOAssembler, RouteAssignmentCommand, RouteAssignmentCommand$LegCommand |
| 2 | `POST /handlingReport`, ApplicationEvents, CargoInspectionService, HandlingEventService, CargoInspectionServiceImpl, HandlingEventServiceImpl, Delivery$1, CannotCreateHandlingEventException, HandlingEventFactory, UnknownCargoException, UnknownLocationException, UnknownVoyageException, VoyageRepository, CargoHandledConsumer, HandlingEventRegistrationAttemptConsumer, JmsApplicationEventsImpl, SimpleLoggingConsumer, VoyageRepositoryJPA, HandlingEventRegistrationAttempt, HandlingReportParser, HandlingReport |
| 3 | `GET /track`, `POST /track`, CargoTrackingViewAdapter, CargoTrackingViewAdapter$HandlingEventViewAdapter, TrackCommand, TrackCommandValidator |
| 4 | `ANY /admin/pickNewDestination`, `ANY /admin/registration`, LocationDTO, LocationDTOAssembler |
| 5–17 | one class each, none reached by the run: DateUtils*, Schedule*, Voyage$Builder*, AndSpecification*, NotSpecification*, OrSpecification*, SampleDataGenerator*, SampleDataGenerator$1*, SampleLocations*, SampleVoyages*, UploadDirectoryScanner*, HandlingReportService*, CargoTrackingViewAdapter$1* |

### 1.4 Seed check (DECISIONS 55)

| | Same services as seed 42 | Jaccard with seed 42: mean | lowest |
|---|---|---|---|
| C1 | 1 of 10 other seeds | 0.782 | 0.481 |
| C2 | 2 of 10 other seeds | 0.660 | 0.517 |

Compared over the 89 nodes the run reached, as the scores are (DECISIONS 56, 60). In the pilot, both were the same under 10 of 10. On Cargo Tracking the classes with few or no edges (the marker interfaces, service interfaces, the Specification classes) move between seeds, but the lowest values show that some seeds also redraw larger boundaries. The results below are for seed 42, fixed in advance; how far they hold under other seeds is not measured beyond this table.

## 2. How different are C1 and C2? (RQ1; report §15.3)

Over the 89 nodes the run reached (3,916 possible pairs), C1 places 620 pairs together and C2 places 1,092 together. 253 pairs are together in both, out of 1,459 together in either, so **J(C1, C2) = 253 / 1,459 = 0.173**: well below the 0.35 cut-off. On Cargo Tracking, code and traffic produce different boundaries, which the pilot (0.367) did not show.

The result holds across granularities except the coarsest: J is 0.270 at 0.75, 0.263 at 1.5 and 0.327 at 2.0, all below the cut-off, and 0.440 at 0.5, where C1 has 4 services and C2 only 2 with traffic (section 5).

## 3. Structural metrics (report §15.4)

Over the 89 nodes the run reached (DECISIONS 56).

| Metric | C0 (starting system) | C1 (Leiden from code) | C2 (Leiden from traffic) |
|---|---|---|---|
| SM, measured against code | 0.039 | **0.069** | 0.037 |
| SM, measured against traffic | 0.196 | 0.142 | **0.235** |
| Cohesion, measured against code | 0.041 | **0.078** | 0.045 |
| Cohesion, measured against traffic | **0.266** | 0.245 | 0.256 |
| Coupling, measured against code | **0.002** | 0.009 | 0.008 |
| Coupling, measured against traffic | 0.070 | 0.103 | **0.020** |
| ICP, measured against code | **0.014** | 0.410 | 0.443 |
| ICP, measured against traffic | **0.101** | 0.729 | 0.318 |
| Services with a node the run reached | 2 | 8 | 5 |
| Controllers split | none | none | CargoAdminController |

- **Each split scores best on the signal it was built from.** C1 has the highest SM and cohesion against the code; C2 has the highest SM and the lowest coupling against the traffic, and its ICP against the traffic is less than half of C1's. Against the other signal, each does worse: C1 cuts 73% of the traffic's weight, C2 44% of the code's.
- **C0 is not best on everything, unlike the pilot.** It has the lowest ICP against both graphs (it has only two services and one link between them), but C1 beats it on SM against the code and C2 beats it on SM against the traffic. As in the pilot, comparing two services with five or eight is not like-for-like.
- SM and ICP depend on a graph's size and density, so these values are compared within Cargo Tracking, not with the pilot's.

## 4. Runtime estimate (step 1d; report §15.5)

As for the pilot: for each endpoint, the calls a request can make that would cross a service boundary, weighted by each endpoint's share of the traffic. Calls to data objects (DECISIONS 45, 52), to classes compiled into both services (DECISIONS 53) and to stateless classes (DECISIONS 60), and constructor calls, are not counted, nor are messages sent through a queue (DECISIONS 49), and a call through an interface counts once, at its implementation (DECISIONS 58). Calls behind a queue run after the response, so they are counted apart from the request (DECISIONS 59).

| Decomposition | Remote calls per request | Endpoints with remote calls | Estimated p95, traffic-weighted average (ms) | Largest contributors (remote calls; contribution to the per-request total) |
|---|---|---|---|---|
| C0 | 0.11 | 1 of 12 | 10.2 | `ANY /admin/selectItinerary` (1; 0.11) |
| C1 | 1.27 | 8 of 12 | 10.8 | `ANY /admin/selectItinerary` (6; 0.64), `POST /admin/assignItinerary` (3; 0.17), `POST /admin/register` (2; 0.14) |
| C2 | 1.86 | 7 of 12 | 11.1 | `ANY /admin/selectItinerary` (7; 0.74), `POST /admin/assignItinerary` (7; 0.39), `POST /track` (2; 0.30) |

- **The estimate matches the measurement where it can be checked.** C0 has one real remote call, cargo's call to pathfinder. The estimate counts it for select itinerary only (0.11 remote calls per request); the run measured 322 calls in 3,042 requests (0.106), one for each select-itinerary request (`endpoint_call`, DECISIONS 54).
- **Splitting Cargo Tracking further is costly in calls.** C1 and C2 make about 12 to 17 times C0's remote calls. DDDSample's layers (facade, assembler, application service, repository) call each other several times per request, and both splits cut between them. C2 makes more than C1 although it cuts fewer of the traffic's links: it puts the routing pages and the booking service with pathfinder, apart from the facade, the repositories and the domain model.
- **The handling report's queued work is counted apart.** `POST /handlingReport` only queues a message; the handling service, the inspection service and the repositories run after the response. Their remote calls, 0.78 per request in C1 and 0.93 in C2 (none in C0), are background load, not latency (DECISIONS 59). During the request, the handling report makes no remote call in either.
- One remote call costs 0.473 ms on this machine (as for the pilot), so C2's 1.86 calls, 1.75 more than C0's, add only about 0.8 ms to C0's measured traffic-weighted p95 of 10.2 ms. C0's own call to pathfinder is already in that measurement, so only the calls beyond C0's are added (DECISIONS 61).

Per endpoint (run `2026-11-16-cargo-run1`):

| Endpoint | Requests | p50 ms | p95 ms | Remote calls C0 | C1 | C2 |
|---|---|---|---|---|---|---|
| `ANY /admin/list` | 249 | 9.5 | 15.8 | 0 | 1 | 0 |
| `ANY /admin/pickNewDestination` | 85 | 2.9 | 8.7 | 0 | 2 | 2 |
| `ANY /admin/registration` | 102 | 2.3 | 6.5 | 0 | 1 | 1 |
| `ANY /admin/selectItinerary` | 322 | 8.0 | 23.5 | 1 | 6 | 7 |
| `ANY /admin/show` | 297 | 2.1 | 6.7 | 0 | 1 | 0 |
| `GET /api/track/{trackingId}` | 410 | 1.7 | 7.0 | 0 | 0 | 0 |
| `GET /track` | 165 | 1.0 | 3.8 | 0 | 0 | 0 |
| `POST /admin/assignItinerary` | 171 | 3.4 | 11.3 | 0 | 3 | 7 |
| `POST /admin/changeDestination` | 96 | 2.4 | 8.6 | 0 | 2 | 4 |
| `POST /admin/register` | 210 | 2.9 | 8.4 | 0 | 2 | 3 |
| `POST /handlingReport` | 474 | 3.4 | 10.1 | 0 | 0 | 0 |
| `POST /track` | 461 | 1.8 | 7.5 | 0 | 0 | 2 |

## 5. Resolution sweep (report §15.3 and Figure A2)

Leiden at each resolution on both graphs, scored the same way (`python -m scratch.resolution_sweep <resolution> data/cargo.db 2026-11-16-cargo-run1`). 1.0 is the reported setting. Values are C1 / C2; services are those with a node the run reached, with all services in brackets.

| Resolution | Services | SM vs code | SM vs traffic | ICP vs code | ICP vs traffic | Remote calls per request | J(C1, C2) |
|---|---|---|---|---|---|---|---|
| 0.5 | 4 (6) / 2 (15) | 0.043 / 0.016 | 0.138 / 0.122 | 0.250 / 0.209 | 0.498 / 0.147 | 1.32 / 1.25 | 0.440 |
| 0.75 | 5 (7) / 4 (17) | 0.048 / 0.032 | 0.180 / 0.222 | 0.323 / 0.346 | 0.623 / 0.302 | 1.17 / 1.56 | 0.270 |
| **1.0** | 8 (10) / 5 (18) | 0.069 / 0.037 | 0.142 / 0.235 | 0.410 / 0.443 | 0.729 / 0.318 | 1.27 / 1.86 | **0.173** |
| 1.5 | 9 (11) / 7 (20) | 0.072 / 0.027 | 0.143 / 0.198 | 0.507 / 0.576 | 0.737 / 0.459 | 1.56 / 2.14 | 0.263 |
| 2.0 | 11 (13) / 11 (24) | 0.081 / 0.030 | 0.129 / 0.165 | 0.553 / 0.688 | 0.759 / 0.570 | 1.67 / 2.63 | 0.327 |

C0 for comparison: SM 0.039 and ICP 0.014 against code; SM 0.196 and ICP 0.101 against traffic; 0.11 remote calls per request.

At every resolution, C1 has the higher SM against the code, and C2 the lower ICP against the traffic; from 0.75 up, C2 also has the higher SM against the traffic. C2 always has fewer services with traffic than C1 (it puts the domain model with the busiest pages in one service), until 2.0, where both have 11. C1 keeps every controller whole up to 1.5. Remote calls broadly grow with the number of services, from about 1.2–1.3 at 0.5 to 1.7–2.6 at 2.0.

## 6. C3: the expert's reconciliation (report §16)

Built 2026-11-22 by the author in the app (17 minutes), from `moves/cargo_c3.csv`; the expert's notes are `moves/cargo_c3_notes.md`, the build specification `docs/build_spec_cargo_C3.md`.

- **Goals** (as in the pilot): containing failures and fast responses. **Rules set before looking at the suggestions:** apply the suggestions that help a goal; then any that improve at least one metric and worsen none; move every node of a flagged service to the largest service.
- **Starting parent:** C2, the rule's pick (average SM: C1 0.106, C2 0.136).
- **Suggestions:** C1 and C2 place 76 nodes differently; C2 already follows the guidance for 68, so the tool suggested 8. Two applied: `VoyageRepositoryJPA` → service 1 (helps both goals: remote calls −0.16 per request) and `CargoRoutingDTOAssembler` → service 0 (no downside). The other six hurt the goals or worsen SM and ICP.
- **Flags:** 13 own moves, all classes no request reached, to service 0 by the rule; `UploadDirectoryScanner` revised to service 2, with its code neighbours, after the build specification showed its call into service 2 (DECISIONS 64). None changes a metric.

| Metric | C0 | C1 | C2 | C3 |
|---|---|---|---|---|
| Services (with a reached node) | 2 | 8 | 5 | 5 |
| Controllers split | 0 | 0 | 1 | 1 |
| Services spanning more than 1 team | 0 | 1 | 1 | 1 |
| SM, against code | 0.039 | **0.069** | 0.037 | 0.039 |
| SM, against traffic | 0.196 | 0.142 | 0.235 | **0.238** |
| ICP, against code | 0.014 | 0.410 | 0.443 | **0.396** |
| ICP, against traffic | 0.101 | 0.729 | **0.318** | 0.322 |
| Remote calls per request | 0.11 | **1.27** | 1.86 | 1.70 |
| Behind a queue, per request (not in the estimate) | 0.00 | 0.78 | 0.93 | 1.09 |
| Estimated p95, traffic-weighted average (ms) | 10.2 | **10.8** | 11.1 | 11.0 |
| Jaccard with C1 / C2 | | — / 0.173 | 0.173 / — | 0.172 / 0.915 |

Best of C1, C2 and C3 in bold; C0 for reference. Over the 89 reached nodes (DECISIONS 56).

- **Against its parent, C2,** C3 is better on both goals (remote calls 1.86 → 1.70, estimated p95 11.1 → 11.0 ms), on SM against traffic and on ICP against code; it has 5 services, as C2 has with traffic, and stays close to it (Jaccard 0.915). Its remote calls fall at select itinerary (7 → 6) and assign itinerary (7 → 6), both from moving `VoyageRepositoryJPA` in with the routing service.
- **Against C1,** C3 does not win on the goals: C1 still makes fewer remote calls (1.27) and has the lower estimated p95 (10.8 ms). Unlike the pilot, where C3 beat both parents, the expert's C3 here improves its parent but not the other one. The guidance only suggests moves for nodes C1 and C2 disagree on, toward C2's or the starting parent's placement, so a C3 from C2 cannot become C1.
- **Remote calls behind the queue rose,** 0.93 → 1.09 per request: the handling report's queued work crosses one more boundary. These add load, not latency, and the app does not show them, so the expert did not see this while building C3.
- **Teams:** service 1 holds pathfinder with cargo-core's routing pages and routing code (as in C2), so it spans both starting services.
- **The build specification** (5 services, 15 classes in the shared library): the startup code that fills the database (`SampleDataGenerator`, in service 0) calls services 1 and 2, so C3's services depend on each other at startup; the `Voyage` and `CarrierMovement` tables are mapped in service 0 and written by service 1. Both are for the deployment (Nov 28).

## 7. Summary

On Cargo Tracking, decompositions built from the code (C1) and from the traffic (C2) differ clearly: J(C1, C2) = 0.173 at the resolution fixed in advance, and below the 0.35 cut-off at every resolution but the coarsest. This is the yes for RQ1 that the pilot could not give. Each decomposition scores best on its own signal: C1 groups the code's layers and aggregates, C2 groups what requests use together, cutting the admin controller three ways. The comparison is over the 89 of 107 nodes the run reached; the 18 others (startup and scheduled code, unused classes and interfaces) are outside what the traffic can judge and are left to C3.

One result needs care: Leiden depends more on the seed than in the pilot (Jaccard with seed 42 as low as 0.48 for C1), so the exact boundaries are less certain than the overall difference. The remote calls behind the handling-report queue are counted apart from the request (DECISIONS 59). The runtime estimate itself is confirmed where a real remote call exists: C0's estimated 0.11 remote calls per request matches the 0.106 measured.

## Changes

- 2026-11-16: first results, after DECISIONS 52–57.
- 2026-11-21: remote calls and estimated p95 re-run after DECISIONS 58 (a call through an interface counts once): C1 4.34 → 2.71, C2 5.73 → 3.17. Nothing else changed.
- 2026-11-21: remote calls behind a queue counted apart (DECISIONS 59): C1 2.71 → 1.93, C2 3.17 → 2.24 during the request, with 0.78 and 0.93 behind the queue; estimated p95 11.2 and 11.3 ms. Nothing else changed.
- 2026-11-21: calls to stateless classes stay local (DECISIONS 60): C1 1.93 → 1.27, C2 2.24 → 1.86; estimated p95 10.8 and 11.1 ms. Seed check over the nodes the run reached: C1 mean 0.782, lowest 0.481; C2 0.660, 0.517. Nothing else changed.
- 2026-11-21: the estimated p95 adds only the remote calls beyond C0's, which the measured p95 already includes (DECISIONS 61): C0 10.29 → 10.24 ms, C1 10.84 → 10.79, C2 11.12 → 11.07. The service view lists a call through an interface once (DECISIONS 62): crossing calls C1 47 → 26, C2 80 → 45. Remote calls per request unchanged.
- 2026-11-22: C3 built (section 6), and revised the same day: `UploadDirectoryScanner` placed with its code neighbours (DECISIONS 64). Sweep paragraph: a garbled range corrected.
- 2026-11-22: C3 deployed and measured; results in `CARGO_DEPLOYMENT_2026-11-22.md`. Nothing here changed.
