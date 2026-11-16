# Dynamic data: Cargo Tracking run 1, 2026-11-16

One data-collection run of Cargo Tracking's starting system (`cargo-core` + `pathfinder`) under the load profile in `docs/DECISIONS.md` entry 54. The access logs are the input to the dynamic loader. Do not add later runs to this folder; each run gets its own.

## The run

| | |
|---|---|
| Window | 2026-11-16 18:16:10 to 18:26:10 EST (epoch 1794870970 to 1794871570, from `locust_stats_history.csv`) |
| Code | `kdavenpo/dddsample-core`, branch `subject-system` at `4c65403` (request IDs and the `subject` profile, DECISIONS 54); jars built from it (`mvnw clean package`, tests passing) just before the run |
| Database | cargo-core's in-memory HSQLDB, fresh: both apps were restarted just before the run |
| Services | run on Windows with `java -jar ... --spring.profiles.active=subject` from the fork's root: `pathfinder` on 8081 first, then `cargo-core` on 8080 (context path `/dddsample`) |
| Load | Locust 2.46.7, `load/locustfile_cargo.py` (DECISIONS 54) |

```
locust -f load/locustfile_cargo.py --headless -u 10 -r 2 -t 10m --host http://localhost:8080 --csv data\dynamic\2026-11-16-cargo-run1\locust
```

Result: 3,040 requests, 0 failures; all 12 of cargo-core's endpoints exercised (fewest: `GET /admin/pickNewDestination` 85, `POST /admin/changeDestination` 96). Reads 68.7 %, writes 31.3 %. Cargo called pathfinder's `GET /paths` 322 times, once for each select-itinerary request.

Select itinerary ran more often than its weight of 8 (321 requests, 10.6 %) and assigning a route less often than its 6 (171, 5.6 %): when the route task finds no route to post, it views routes instead. The likely cause is a user with no cargo waiting for a route (bookings and destination changes did not always keep one waiting); pathfinder offering no route that fits the cargo's deadline is possible too, but the logs cannot show which. The counts used are the measured ones, so this changes the mix, not the measurement. Select itinerary is the only request that calls pathfinder, so C0's remote calls (322 in 3,040 requests) belong to this mix.

## Files

| File | What |
|---|---|
| `access-cargo-core.2026-11-16.log`, `access-pathfinder.2026-11-16.log` | Tomcat access logs, one line per request: time, request line, status, duration in **microseconds** (`%D`), `tmpl=` the endpoint template Spring matched, `rid=` the request's ID and `in=` the ID it arrived with (`-` for a request from outside) |
| `locust_stats.csv`, `locust_stats_history.csv`, `locust_failures.csv`, `locust_exceptions.csv` | Locust's per-endpoint statistics, its 1-second history, and the (empty) failure and exception lists |

DDDSample has no Actuator, so there are no `*.mappings.json` files; the 13 endpoints were checked against the source (DECISIONS 50).

## Notes for the loader

- **Every line in the logs is inside the window**: both apps were started just before the run, and nothing else called them.
- **The logs hold 3,042 requests from outside, Locust 3,040.** Two requests (`GET /admin/list`, `GET /admin/selectItinerary`) were still in flight when Locust stopped: the services logged them, Locust did not record them.
- **Pathfinder's 322 lines all arrived with a request ID** (`in=` not `-`): each is cargo's call while serving a select-itinerary request, so the loader counts them in `endpoint_call` (fanout 1.00), not as load.
