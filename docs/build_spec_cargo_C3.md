# Build spec: C3

Generated 2026-11-22 from the project database. 5 services; 15 classes in the shared library.

## Conventions (fixed; DECISIONS 46)

Follow these exactly, so the split is the same whoever makes it and the measured latency reflects
the boundaries, not how each call happened to be written.

1. **One Spring Boot application per service** below, each in its own module, copied from the
   starting code with package names unchanged. Copy only what the service lists.
2. **Controllers.** A controller is copied into every service that holds one of its endpoints,
   keeping only the methods listed for that service (handlers, hooks and helpers they reach).
3. **Shared library.** The classes under "Shared library" go into one module, `shared`, that every
   service depends on; they are not copied into a service. Entity scanning includes its packages.
4. **Calls between services become HTTP calls.** The called service exposes each method under
   "Called by other services" as `POST /internal/<Class>/<method>` taking its arguments as a JSON
   array and returning the result as JSON. The calling service gets one client class per service it
   calls (Spring `RestClient`) with the same method signatures, so the calling code is unchanged
   except for which bean it injects.
5. **Data.** All services use the one external database, as now, and its schema is created once,
   outside the services. A service uses only the repositories it lists; another service's tables
   are reached through that service's API, even though the database is shared. Queues go to one
   ActiveMQ container that every service uses.
6. **Data objects stay local.** Entities and their superclasses are in the shared library, so a
   call to one of their methods is an ordinary call, never an HTTP call (DECISIONS 45). A method
   exposed under `/internal` returns its result fully loaded (no lazy collections) and runs in its
   own transaction; a write that was one transaction and now spans services is recorded under
   Deviations.
7. **Resources.** Each service gets the templates, static files and messages its controllers use,
   and its own `application.properties`.
8. **Request ID** (DECISIONS 37). A servlet filter in every service gives each external request an
   `X-Request-ID` (or keeps the one it receives); the clients pass it on, and each access-log
   pattern records it.
9. **Deployment.** Docker Compose, one container per service, with the resource limits of the
   starting system; any other classes (configuration, the application class) go into every service
   that needs them.
10. **Check.** Before and after the split, every endpoint of the starting system returns the same
   status and body for the same request (the load test's scenario). Record any difference.
11. **Change nothing else.** List every departure from these conventions under "Deviations" at the end.

## service 0 (Cargo)

**Endpoints** (requests in the load test)

- `ANY /admin/list` (249)
- `ANY /admin/show` (297)
- `GET /api/track/{trackingId}` (410)
- `POST /admin/changeDestination` (96)
- `POST /admin/register` (210)

**Controllers** (keep only these methods)

- `se.citerus.dddsample.interfaces.booking.web.CargoAdminController`
  - `CargoAdminController.changeDestination(HttpServletRequest, HttpServletResponse)`
  - `CargoAdminController.initBinder(HttpServletRequest, ServletRequestDataBinder)`
  - `CargoAdminController.list(HttpServletRequest, HttpServletResponse, Map)`
  - `CargoAdminController.register(HttpServletRequest, HttpServletResponse, RegistrationCommand)`
  - `CargoAdminController.show(HttpServletRequest, HttpServletResponse, Map)`
- `se.citerus.dddsample.interfaces.tracking.ws.CargoTrackingRestService`
  - `CargoTrackingRestService.trackCargo(HttpServletRequest, String)`

**Classes**

- `se.citerus.dddsample.application.util.DateUtils`
- `se.citerus.dddsample.domain.model.cargo.CargoFactory`
- `se.citerus.dddsample.domain.model.cargo.CargoRepository`
- `se.citerus.dddsample.domain.model.cargo.Delivery`
- `se.citerus.dddsample.domain.model.cargo.HandlingActivity`
- `se.citerus.dddsample.domain.model.cargo.Itinerary`
- `se.citerus.dddsample.domain.model.cargo.RouteSpecification`
- `se.citerus.dddsample.domain.model.cargo.RoutingStatus`
- `se.citerus.dddsample.domain.model.cargo.TransportStatus`
- `se.citerus.dddsample.domain.model.handling.HandlingEvent$Type`
- `se.citerus.dddsample.domain.model.handling.HandlingEventRepository`
- `se.citerus.dddsample.domain.model.handling.HandlingHistory`
- `se.citerus.dddsample.domain.model.location.LocationRepository`
- `se.citerus.dddsample.domain.model.voyage.Schedule`
- `se.citerus.dddsample.domain.model.voyage.Voyage$Builder`
- `se.citerus.dddsample.domain.shared.AbstractSpecification`
- `se.citerus.dddsample.domain.shared.AndSpecification`
- `se.citerus.dddsample.domain.shared.NotSpecification`
- `se.citerus.dddsample.domain.shared.OrSpecification`
- `se.citerus.dddsample.domain.shared.Specification`
- `se.citerus.dddsample.infrastructure.persistence.jpa.CargoRepositoryJPA`
- `se.citerus.dddsample.infrastructure.persistence.jpa.HandlingEventRepositoryJPA`
- `se.citerus.dddsample.infrastructure.persistence.jpa.LocationRepositoryJPA`
- `se.citerus.dddsample.infrastructure.sampledata.SampleDataGenerator`
- `se.citerus.dddsample.infrastructure.sampledata.SampleDataGenerator$1`
- `se.citerus.dddsample.infrastructure.sampledata.SampleLocations`
- `se.citerus.dddsample.infrastructure.sampledata.SampleVoyages`
- `se.citerus.dddsample.interfaces.booking.facade.BookingServiceFacade`
- `se.citerus.dddsample.interfaces.booking.facade.internal.BookingServiceFacadeImpl`
- `se.citerus.dddsample.interfaces.booking.facade.internal.assembler.CargoRoutingDTOAssembler`
- `se.citerus.dddsample.interfaces.booking.web.RegistrationCommand`
- `se.citerus.dddsample.interfaces.tracking.CargoTrackingViewAdapter$1`
- `se.citerus.dddsample.interfaces.tracking.ws.CargoTrackingDTO`
- `se.citerus.dddsample.interfaces.tracking.ws.CargoTrackingDTOConverter`
- `se.citerus.dddsample.interfaces.tracking.ws.CargoTrackingDTOConverter$1`
- `se.citerus.dddsample.interfaces.tracking.ws.HandlingEventDTO`

**From the shared library**

- `se.citerus.dddsample.domain.model.cargo.Cargo`
- `se.citerus.dddsample.domain.model.cargo.Leg`
- `se.citerus.dddsample.domain.model.cargo.TrackingId`
- `se.citerus.dddsample.domain.model.handling.HandlingEvent`
- `se.citerus.dddsample.domain.model.location.Location`
- `se.citerus.dddsample.domain.model.location.UnLocode`
- `se.citerus.dddsample.domain.model.voyage.CarrierMovement`
- `se.citerus.dddsample.domain.model.voyage.Voyage`
- `se.citerus.dddsample.domain.model.voyage.VoyageNumber`
- `se.citerus.dddsample.domain.model.voyage.VoyageRepository`
- `se.citerus.dddsample.domain.shared.DomainEntity`
- `se.citerus.dddsample.domain.shared.DomainEvent`
- `se.citerus.dddsample.domain.shared.ValueObject`
- `se.citerus.dddsample.interfaces.booking.facade.dto.RouteCandidateDTO`
- `se.citerus.dddsample.interfaces.handling.ws.HandlingReportService`

**Called by other services** (expose under `/internal`)

- `CargoFactory.createCargo(UnLocode, UnLocode, Instant)` from `BookingServiceImpl.bookNewCargo(UnLocode, UnLocode, Instant)` in service 1 (BookingService)
- `CargoRepositoryJPA.find(TrackingId)` from `BookingServiceImpl.assignCargoToRoute(Itinerary, TrackingId)` in service 1 (BookingService)
- `CargoRepositoryJPA.find(TrackingId)` from `BookingServiceImpl.changeDestination(TrackingId, UnLocode)` in service 1 (BookingService)
- `CargoRepositoryJPA.find(TrackingId)` from `BookingServiceImpl.requestPossibleRoutesForCargo(TrackingId)` in service 1 (BookingService)
- `CargoRepositoryJPA.find(TrackingId)` from `CargoInspectionServiceImpl.inspectCargo(TrackingId)` in service 2 (ApplicationEvents)
- `CargoRepositoryJPA.find(TrackingId)` from `HandlingEventFactory.findCargo(TrackingId)` in service 2 (ApplicationEvents)
- `CargoRepositoryJPA.find(TrackingId)` from `CargoTrackingController.onSubmit(HttpServletRequest, TrackCommand, Map, BindingResult)` in service 3 (CargoTrackingViewAdapter)
- `CargoRepositoryJPA.store(Cargo)` from `BookingServiceImpl.assignCargoToRoute(Itinerary, TrackingId)` in service 1 (BookingService)
- `CargoRepositoryJPA.store(Cargo)` from `BookingServiceImpl.bookNewCargo(UnLocode, UnLocode, Instant)` in service 1 (BookingService)
- `CargoRepositoryJPA.store(Cargo)` from `BookingServiceImpl.changeDestination(TrackingId, UnLocode)` in service 1 (BookingService)
- `CargoRepositoryJPA.store(Cargo)` from `CargoInspectionServiceImpl.inspectCargo(TrackingId)` in service 2 (ApplicationEvents)
- `HandlingEventRepositoryJPA.lookupHandlingHistoryOfCargo(TrackingId)` from `CargoInspectionServiceImpl.inspectCargo(TrackingId)` in service 2 (ApplicationEvents)
- `HandlingEventRepositoryJPA.lookupHandlingHistoryOfCargo(TrackingId)` from `CargoTrackingController.onSubmit(HttpServletRequest, TrackCommand, Map, BindingResult)` in service 3 (CargoTrackingViewAdapter)
- `HandlingEventRepositoryJPA.store(HandlingEvent)` from `HandlingEventServiceImpl.registerHandlingEvent(Instant, TrackingId, VoyageNumber, UnLocode, HandlingEvent$Type)` in service 2 (ApplicationEvents)
- `LocationRepositoryJPA.find(UnLocode)` from `BookingServiceImpl.changeDestination(TrackingId, UnLocode)` in service 1 (BookingService)
- `LocationRepositoryJPA.find(UnLocode)` from `HandlingEventFactory.findLocation(UnLocode)` in service 2 (ApplicationEvents)
- `LocationRepositoryJPA.find(UnLocode)` from `ExternalRoutingService.toLeg(TransitEdge)` in service 1 (BookingService)
- `LocationRepositoryJPA.find(UnLocode)` from `ItineraryCandidateDTOAssembler.fromDTO(RouteCandidateDTO, VoyageRepository, LocationRepository)` in service 1 (BookingService)
- `BookingServiceFacadeImpl.assignCargoToRoute(String, RouteCandidateDTO)` from `CargoAdminController.assignItinerary(HttpServletRequest, HttpServletResponse, RouteAssignmentCommand)` in service 1 (BookingService)
- `BookingServiceFacadeImpl.listShippingLocations()` from `CargoAdminController.pickNewDestination(HttpServletRequest, HttpServletResponse, Map)` in service 4 (LocationDTO)
- `BookingServiceFacadeImpl.listShippingLocations()` from `CargoAdminController.registration(HttpServletRequest, HttpServletResponse, Map)` in service 4 (LocationDTO)
- `BookingServiceFacadeImpl.loadCargoForRouting(String)` from `CargoAdminController.pickNewDestination(HttpServletRequest, HttpServletResponse, Map)` in service 4 (LocationDTO)
- `BookingServiceFacadeImpl.loadCargoForRouting(String)` from `CargoAdminController.selectItinerary(HttpServletRequest, HttpServletResponse, Map)` in service 1 (BookingService)
- `BookingServiceFacadeImpl.requestPossibleRoutesForCargo(String)` from `CargoAdminController.selectItinerary(HttpServletRequest, HttpServletResponse, Map)` in service 1 (BookingService)

**Calls to other services** (one client per service)

- `BookingServiceImpl.assignCargoToRoute(Itinerary, TrackingId)` in service 1 (BookingService), from `BookingServiceFacadeImpl.assignCargoToRoute(String, RouteCandidateDTO)`
- `BookingServiceImpl.bookNewCargo(UnLocode, UnLocode, Instant)` in service 1 (BookingService), from `BookingServiceFacadeImpl.bookNewCargo(String, String, Instant)`
- `BookingServiceImpl.changeDestination(TrackingId, UnLocode)` in service 1 (BookingService), from `BookingServiceFacadeImpl.changeDestination(String, String)`
- `BookingServiceImpl.requestPossibleRoutesForCargo(TrackingId)` in service 1 (BookingService), from `BookingServiceFacadeImpl.requestPossibleRoutesForCargo(String)`
- `VoyageRepositoryJPA.store(Voyage)` in service 1 (BookingService), from `SampleDataGenerator$1.doInTransactionWithoutResult(TransactionStatus)`
- `ItineraryCandidateDTOAssembler.fromDTO(RouteCandidateDTO, VoyageRepository, LocationRepository)` in service 1 (BookingService), from `BookingServiceFacadeImpl.assignCargoToRoute(String, RouteCandidateDTO)`
- `ItineraryCandidateDTOAssembler.toDTO(Itinerary)` in service 1 (BookingService), from `BookingServiceFacadeImpl.requestPossibleRoutesForCargo(String)`
- `HandlingEventFactory.createHandlingEvent(Instant, Instant, TrackingId, VoyageNumber, UnLocode, HandlingEvent$Type)` in service 2 (ApplicationEvents), from `SampleDataGenerator$1.doInTransactionWithoutResult(TransactionStatus)`

**Data**

- `Cargo`: mapped, read, written
- `CarrierMovement`: mapped — **shared** with service 1 (BookingService) (written)
- `HandlingEvent`: mapped, read, written
- `Leg`: mapped, written
- `Location`: mapped, read, written
- `Voyage`: mapped — **shared** with service 1 (BookingService) (read, written)

## service 1 (BookingService)

**Endpoints** (requests in the load test)

- `ANY /admin/selectItinerary` (322)
- `POST /admin/assignItinerary` (171)
- `GET /paths` (0)

**Controllers** (keep only these methods)

- `com.pathfinder.web.PathController`
  - `PathController.findShortestPath(String, String, Map)`
- `se.citerus.dddsample.interfaces.booking.web.CargoAdminController`
  - `CargoAdminController.assignItinerary(HttpServletRequest, HttpServletResponse, RouteAssignmentCommand)`
  - `CargoAdminController.initBinder(HttpServletRequest, ServletRequestDataBinder)`
  - `CargoAdminController.selectItinerary(HttpServletRequest, HttpServletResponse, Map)`

**Classes**

- `com.pathfinder.api.GraphTraversalService`
- `com.pathfinder.api.TransitEdge`
- `com.pathfinder.api.TransitPath`
- `com.pathfinder.internal.GraphDAO`
- `com.pathfinder.internal.GraphDAOStub`
- `com.pathfinder.internal.GraphTraversalServiceImpl`
- `se.citerus.dddsample.application.BookingService`
- `se.citerus.dddsample.application.impl.BookingServiceImpl`
- `se.citerus.dddsample.domain.service.RoutingService`
- `se.citerus.dddsample.infrastructure.persistence.jpa.VoyageRepositoryJPA`
- `se.citerus.dddsample.infrastructure.routing.ExternalRoutingService`
- `se.citerus.dddsample.infrastructure.routing.PathfinderClient`
- `se.citerus.dddsample.infrastructure.routing.PathfinderClient$1`
- `se.citerus.dddsample.interfaces.booking.facade.dto.CargoRoutingDTO`
- `se.citerus.dddsample.interfaces.booking.facade.dto.LegDTO`
- `se.citerus.dddsample.interfaces.booking.facade.internal.assembler.ItineraryCandidateDTOAssembler`
- `se.citerus.dddsample.interfaces.booking.web.RouteAssignmentCommand`
- `se.citerus.dddsample.interfaces.booking.web.RouteAssignmentCommand$LegCommand`

**From the shared library**

- `se.citerus.dddsample.domain.model.cargo.Cargo`
- `se.citerus.dddsample.domain.model.cargo.Leg`
- `se.citerus.dddsample.domain.model.cargo.TrackingId`
- `se.citerus.dddsample.domain.model.location.Location`
- `se.citerus.dddsample.domain.model.location.UnLocode`
- `se.citerus.dddsample.domain.model.voyage.CarrierMovement`
- `se.citerus.dddsample.domain.model.voyage.Voyage`
- `se.citerus.dddsample.domain.model.voyage.VoyageRepository`
- `se.citerus.dddsample.domain.shared.DomainEntity`
- `se.citerus.dddsample.domain.shared.ValueObject`
- `se.citerus.dddsample.interfaces.booking.facade.dto.RouteCandidateDTO`

**Called by other services** (expose under `/internal`)

- `BookingServiceImpl.assignCargoToRoute(Itinerary, TrackingId)` from `BookingServiceFacadeImpl.assignCargoToRoute(String, RouteCandidateDTO)` in service 0 (Cargo)
- `BookingServiceImpl.bookNewCargo(UnLocode, UnLocode, Instant)` from `BookingServiceFacadeImpl.bookNewCargo(String, String, Instant)` in service 0 (Cargo)
- `BookingServiceImpl.changeDestination(TrackingId, UnLocode)` from `BookingServiceFacadeImpl.changeDestination(String, String)` in service 0 (Cargo)
- `BookingServiceImpl.requestPossibleRoutesForCargo(TrackingId)` from `BookingServiceFacadeImpl.requestPossibleRoutesForCargo(String)` in service 0 (Cargo)
- `VoyageRepositoryJPA.find(VoyageNumber)` from `HandlingEventFactory.findVoyage(VoyageNumber)` in service 2 (ApplicationEvents)
- `VoyageRepositoryJPA.store(Voyage)` from `SampleDataGenerator$1.doInTransactionWithoutResult(TransactionStatus)` in service 0 (Cargo)
- `ItineraryCandidateDTOAssembler.fromDTO(RouteCandidateDTO, VoyageRepository, LocationRepository)` from `BookingServiceFacadeImpl.assignCargoToRoute(String, RouteCandidateDTO)` in service 0 (Cargo)
- `ItineraryCandidateDTOAssembler.toDTO(Itinerary)` from `BookingServiceFacadeImpl.requestPossibleRoutesForCargo(String)` in service 0 (Cargo)

**Calls to other services** (one client per service)

- `CargoFactory.createCargo(UnLocode, UnLocode, Instant)` in service 0 (Cargo), from `BookingServiceImpl.bookNewCargo(UnLocode, UnLocode, Instant)`
- `CargoRepositoryJPA.find(TrackingId)` in service 0 (Cargo), from `BookingServiceImpl.assignCargoToRoute(Itinerary, TrackingId)`
- `CargoRepositoryJPA.find(TrackingId)` in service 0 (Cargo), from `BookingServiceImpl.changeDestination(TrackingId, UnLocode)`
- `CargoRepositoryJPA.find(TrackingId)` in service 0 (Cargo), from `BookingServiceImpl.requestPossibleRoutesForCargo(TrackingId)`
- `CargoRepositoryJPA.store(Cargo)` in service 0 (Cargo), from `BookingServiceImpl.assignCargoToRoute(Itinerary, TrackingId)`
- `CargoRepositoryJPA.store(Cargo)` in service 0 (Cargo), from `BookingServiceImpl.bookNewCargo(UnLocode, UnLocode, Instant)`
- `CargoRepositoryJPA.store(Cargo)` in service 0 (Cargo), from `BookingServiceImpl.changeDestination(TrackingId, UnLocode)`
- `LocationRepositoryJPA.find(UnLocode)` in service 0 (Cargo), from `BookingServiceImpl.changeDestination(TrackingId, UnLocode)`
- `LocationRepositoryJPA.find(UnLocode)` in service 0 (Cargo), from `ExternalRoutingService.toLeg(TransitEdge)`
- `LocationRepositoryJPA.find(UnLocode)` in service 0 (Cargo), from `ItineraryCandidateDTOAssembler.fromDTO(RouteCandidateDTO, VoyageRepository, LocationRepository)`
- `BookingServiceFacadeImpl.assignCargoToRoute(String, RouteCandidateDTO)` in service 0 (Cargo), from `CargoAdminController.assignItinerary(HttpServletRequest, HttpServletResponse, RouteAssignmentCommand)`
- `BookingServiceFacadeImpl.loadCargoForRouting(String)` in service 0 (Cargo), from `CargoAdminController.selectItinerary(HttpServletRequest, HttpServletResponse, Map)`
- `BookingServiceFacadeImpl.requestPossibleRoutesForCargo(String)` in service 0 (Cargo), from `CargoAdminController.selectItinerary(HttpServletRequest, HttpServletResponse, Map)`

**Data**

- `CarrierMovement`: written — **shared** with service 0 (Cargo) (mapped)
- `Voyage`: read, written — **shared** with service 0 (Cargo) (mapped)

## service 2 (ApplicationEvents)

**Endpoints** (requests in the load test)

- `POST /handlingReport` (474)

**Controllers** (keep only these methods)

- `se.citerus.dddsample.interfaces.handling.ws.HandlingReportServiceImpl`
  - `HandlingReportServiceImpl.submitReport(HandlingReport)`

**Classes**

- `se.citerus.dddsample.application.ApplicationEvents`
- `se.citerus.dddsample.application.CargoInspectionService`
- `se.citerus.dddsample.application.HandlingEventService`
- `se.citerus.dddsample.application.impl.CargoInspectionServiceImpl`
- `se.citerus.dddsample.application.impl.HandlingEventServiceImpl`
- `se.citerus.dddsample.domain.model.cargo.Delivery$1`
- `se.citerus.dddsample.domain.model.handling.CannotCreateHandlingEventException`
- `se.citerus.dddsample.domain.model.handling.HandlingEventFactory`
- `se.citerus.dddsample.domain.model.handling.UnknownCargoException`
- `se.citerus.dddsample.domain.model.handling.UnknownLocationException`
- `se.citerus.dddsample.domain.model.handling.UnknownVoyageException`
- `se.citerus.dddsample.infrastructure.messaging.jms.CargoHandledConsumer`
- `se.citerus.dddsample.infrastructure.messaging.jms.HandlingEventRegistrationAttemptConsumer`
- `se.citerus.dddsample.infrastructure.messaging.jms.JmsApplicationEventsImpl`
- `se.citerus.dddsample.infrastructure.messaging.jms.SimpleLoggingConsumer`
- `se.citerus.dddsample.interfaces.handling.HandlingEventRegistrationAttempt`
- `se.citerus.dddsample.interfaces.handling.HandlingReportParser`
- `se.citerus.dddsample.interfaces.handling.file.UploadDirectoryScanner`
- `se.citerus.dddsample.interfaces.handling.ws.HandlingReport`

**From the shared library**

- `se.citerus.dddsample.domain.model.cargo.Cargo`
- `se.citerus.dddsample.domain.model.cargo.Leg`
- `se.citerus.dddsample.domain.model.cargo.TrackingId`
- `se.citerus.dddsample.domain.model.handling.HandlingEvent`
- `se.citerus.dddsample.domain.model.location.Location`
- `se.citerus.dddsample.domain.model.location.UnLocode`
- `se.citerus.dddsample.domain.model.voyage.CarrierMovement`
- `se.citerus.dddsample.domain.model.voyage.Voyage`
- `se.citerus.dddsample.domain.model.voyage.VoyageNumber`
- `se.citerus.dddsample.domain.model.voyage.VoyageRepository`
- `se.citerus.dddsample.domain.shared.DomainEntity`
- `se.citerus.dddsample.domain.shared.DomainEvent`
- `se.citerus.dddsample.domain.shared.ValueObject`
- `se.citerus.dddsample.interfaces.handling.ws.HandlingReportService`

**Called by other services** (expose under `/internal`)

- `HandlingEventFactory.createHandlingEvent(Instant, Instant, TrackingId, VoyageNumber, UnLocode, HandlingEvent$Type)` from `SampleDataGenerator$1.doInTransactionWithoutResult(TransactionStatus)` in service 0 (Cargo)

**Calls to other services** (one client per service)

- `CargoRepositoryJPA.find(TrackingId)` in service 0 (Cargo), from `CargoInspectionServiceImpl.inspectCargo(TrackingId)`
- `CargoRepositoryJPA.find(TrackingId)` in service 0 (Cargo), from `HandlingEventFactory.findCargo(TrackingId)`
- `CargoRepositoryJPA.store(Cargo)` in service 0 (Cargo), from `CargoInspectionServiceImpl.inspectCargo(TrackingId)`
- `HandlingEventRepositoryJPA.lookupHandlingHistoryOfCargo(TrackingId)` in service 0 (Cargo), from `CargoInspectionServiceImpl.inspectCargo(TrackingId)`
- `HandlingEventRepositoryJPA.store(HandlingEvent)` in service 0 (Cargo), from `HandlingEventServiceImpl.registerHandlingEvent(Instant, TrackingId, VoyageNumber, UnLocode, HandlingEvent$Type)`
- `LocationRepositoryJPA.find(UnLocode)` in service 0 (Cargo), from `HandlingEventFactory.findLocation(UnLocode)`
- `VoyageRepositoryJPA.find(VoyageNumber)` in service 1 (BookingService), from `HandlingEventFactory.findVoyage(VoyageNumber)`

**Data**

- `CargoHandledQueue`: consumed, sent
- `DeliveredCargoQueue`: consumed, sent
- `HandlingEventRegistrationAttemptQueue`: consumed, sent
- `MisdirectedCargoQueue`: consumed, sent
- `RejectedRegistrationAttemptsQueue`: consumed

## service 3 (CargoTrackingViewAdapter)

**Endpoints** (requests in the load test)

- `GET /track` (165)
- `POST /track` (461)

**Controllers** (keep only these methods)

- `se.citerus.dddsample.interfaces.tracking.CargoTrackingController`
  - `CargoTrackingController.index(Map)`
  - `CargoTrackingController.onSubmit(HttpServletRequest, TrackCommand, Map, BindingResult)`

**Classes**

- `se.citerus.dddsample.interfaces.tracking.CargoTrackingViewAdapter`
- `se.citerus.dddsample.interfaces.tracking.CargoTrackingViewAdapter$HandlingEventViewAdapter`
- `se.citerus.dddsample.interfaces.tracking.TrackCommand`
- `se.citerus.dddsample.interfaces.tracking.TrackCommandValidator`

**From the shared library**

- `se.citerus.dddsample.domain.model.cargo.Cargo`
- `se.citerus.dddsample.domain.model.cargo.Leg`
- `se.citerus.dddsample.domain.model.cargo.TrackingId`
- `se.citerus.dddsample.domain.model.handling.HandlingEvent`
- `se.citerus.dddsample.domain.model.location.Location`
- `se.citerus.dddsample.domain.model.voyage.CarrierMovement`
- `se.citerus.dddsample.domain.model.voyage.Voyage`
- `se.citerus.dddsample.domain.shared.DomainEntity`
- `se.citerus.dddsample.domain.shared.DomainEvent`
- `se.citerus.dddsample.domain.shared.ValueObject`

**Called by other services** (expose under `/internal`)

- none

**Calls to other services** (one client per service)

- `CargoRepositoryJPA.find(TrackingId)` in service 0 (Cargo), from `CargoTrackingController.onSubmit(HttpServletRequest, TrackCommand, Map, BindingResult)`
- `HandlingEventRepositoryJPA.lookupHandlingHistoryOfCargo(TrackingId)` in service 0 (Cargo), from `CargoTrackingController.onSubmit(HttpServletRequest, TrackCommand, Map, BindingResult)`

**Data**

- none

## service 4 (LocationDTO)

**Endpoints** (requests in the load test)

- `ANY /admin/pickNewDestination` (85)
- `ANY /admin/registration` (102)

**Controllers** (keep only these methods)

- `se.citerus.dddsample.interfaces.booking.web.CargoAdminController`
  - `CargoAdminController.initBinder(HttpServletRequest, ServletRequestDataBinder)`
  - `CargoAdminController.pickNewDestination(HttpServletRequest, HttpServletResponse, Map)`
  - `CargoAdminController.registration(HttpServletRequest, HttpServletResponse, Map)`

**Classes**

- `se.citerus.dddsample.interfaces.booking.facade.dto.LocationDTO`
- `se.citerus.dddsample.interfaces.booking.facade.internal.assembler.LocationDTOAssembler`

**From the shared library**

- `se.citerus.dddsample.domain.model.location.Location`
- `se.citerus.dddsample.domain.shared.DomainEntity`

**Called by other services** (expose under `/internal`)

- none

**Calls to other services** (one client per service)

- `BookingServiceFacadeImpl.listShippingLocations()` in service 0 (Cargo), from `CargoAdminController.pickNewDestination(HttpServletRequest, HttpServletResponse, Map)`
- `BookingServiceFacadeImpl.listShippingLocations()` in service 0 (Cargo), from `CargoAdminController.registration(HttpServletRequest, HttpServletResponse, Map)`
- `BookingServiceFacadeImpl.loadCargoForRouting(String)` in service 0 (Cargo), from `CargoAdminController.pickNewDestination(HttpServletRequest, HttpServletResponse, Map)`

**Data**

- none

## Shared library

- `se.citerus.dddsample.domain.model.cargo.Cargo` (from service 0 (Cargo); also needed by service 1 (BookingService), service 2 (ApplicationEvents), service 3 (CargoTrackingViewAdapter))
- `se.citerus.dddsample.domain.model.cargo.Leg` (from service 0 (Cargo); also needed by service 1 (BookingService), service 2 (ApplicationEvents), service 3 (CargoTrackingViewAdapter))
- `se.citerus.dddsample.domain.model.cargo.TrackingId` (from service 0 (Cargo); also needed by service 1 (BookingService), service 2 (ApplicationEvents), service 3 (CargoTrackingViewAdapter))
- `se.citerus.dddsample.domain.model.handling.HandlingEvent` (from service 0 (Cargo); also needed by service 2 (ApplicationEvents), service 3 (CargoTrackingViewAdapter))
- `se.citerus.dddsample.domain.model.location.Location` (from service 0 (Cargo); also needed by service 1 (BookingService), service 2 (ApplicationEvents), service 3 (CargoTrackingViewAdapter), service 4 (LocationDTO))
- `se.citerus.dddsample.domain.model.location.UnLocode` (from service 0 (Cargo); also needed by service 1 (BookingService), service 2 (ApplicationEvents))
- `se.citerus.dddsample.domain.model.voyage.CarrierMovement` (from service 0 (Cargo); also needed by service 1 (BookingService), service 2 (ApplicationEvents), service 3 (CargoTrackingViewAdapter))
- `se.citerus.dddsample.domain.model.voyage.Voyage` (from service 0 (Cargo); also needed by service 1 (BookingService), service 2 (ApplicationEvents), service 3 (CargoTrackingViewAdapter))
- `se.citerus.dddsample.domain.model.voyage.VoyageNumber` (from service 0 (Cargo); also needed by service 2 (ApplicationEvents))
- `se.citerus.dddsample.domain.model.voyage.VoyageRepository` (from service 2 (ApplicationEvents); also needed by service 0 (Cargo), service 1 (BookingService))
- `se.citerus.dddsample.domain.shared.DomainEntity` (from service 0 (Cargo); also needed by service 1 (BookingService), service 2 (ApplicationEvents), service 3 (CargoTrackingViewAdapter), service 4 (LocationDTO))
- `se.citerus.dddsample.domain.shared.DomainEvent` (from service 0 (Cargo); also needed by service 2 (ApplicationEvents), service 3 (CargoTrackingViewAdapter))
- `se.citerus.dddsample.domain.shared.ValueObject` (from service 0 (Cargo); also needed by service 1 (BookingService), service 2 (ApplicationEvents), service 3 (CargoTrackingViewAdapter))
- `se.citerus.dddsample.interfaces.booking.facade.dto.RouteCandidateDTO` (from service 1 (BookingService); also needed by service 0 (Cargo))
- `se.citerus.dddsample.interfaces.handling.ws.HandlingReportService` (from service 0 (Cargo); also needed by service 2 (ApplicationEvents))

## Deviations

- none yet
