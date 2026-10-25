# Dynamic data: run 1, 2026-10-25

One data-collection run of the starting system (`clinic-core` + `vets`) under the load profile in `docs/DECISIONS.md` entry 12. The access logs are the input to the dynamic loader (step 5). Do not add later runs to this folder; each run gets its own.

## The run

| | |
|---|---|
| Window | 2026-10-25 14:04:15 to 14:14:14 EDT (epoch 1792951455 to 1792952054, from `locust_stats_history.csv`) |
| Code | both forks at tag `freeze-2026-10-18` (`6291cdc`, `eef2dd4`); jars rebuilt from the tag (`mvnw -q package -DskipTests`) just before the run |
| Database | fresh: `docker compose -f subject-system-compose.yml down`, then `up -d` (MySQL 9.3.0, digest in the compose file) |
| Services | run on Windows with `java -jar`: `clinic-core` on 8080 (`--spring.profiles.active=subject`), `vets` on 8083 (`--spring.profiles.active=production,subject`) |
| Load | Locust 2.46.7, `load/locustfile.py` at commit `0aad9c6` (step 4a) |

```
locust -f load/locustfile.py --headless -u 10 -r 2 -t 10m --host http://localhost:8080 --csv data\dynamic\2026-10-25-run1\locust
```

Result: 2,936 requests, 0 failures; all 16 endpoints exercised (fewest: `GET /oups` 36, `GET /owners/{ownerId}/pets/new` 49). Reads 68.5 %, writes 31.5 %.

## Files

| File | What |
|---|---|
| `access-clinic-core.2026-10-25.log`, `access-vets.2026-10-25.log` | Tomcat access logs, one line per request: time, request line, status, duration in **microseconds** (`%D`), and `tmpl=` the endpoint template Spring matched |
| `locust_stats.csv`, `locust_stats_history.csv`, `locust_failures.csv`, `locust_exceptions.csv` | Locust's per-endpoint statistics, its 1-second history, and the (empty) failure and exception lists |
| `clinic-core.mappings.json`, `vets.mappings.json` | `GET /actuator/mappings` from each service, captured just before the run, for the cross-check of the 16 endpoints |

## Notes for the loader

- **Count only lines inside the window.** The logs also hold a few requests from before the run: browser checks (`/`, `/vets`, static files under `/**` and `/webjars/**`, a `/favicon.ico` 404 on vets, logged as `/error`) and the two `/actuator/mappings` captures. Inside the window, the counts match Locust's exactly (clinic-core 2,638, vets 298).
- **`GET /oups` is logged as `tmpl=/error`.** The endpoint throws on purpose; Spring then forwards to its error page, which replaces the matched template. The request line still says `GET /oups`, so the loader takes the endpoint from the request line when the template is `/error`.
