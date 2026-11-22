# Environment and reproduction record

Katie Davenport. Replaces §9 of `SETUP_dev-environment-checklist.md` (2026-10-11 to 2026-10-18), which the freeze memo (§8) cites; the checklist's install steps are no longer needed. This file records the machine, the exact versions and pins, the fixes this machine needed, and how the frozen static data in `data/static/2026-10-18` was produced.

## Machine and tools (verified 2026-10-11)

| | Version |
|---|---|
| Machine | Lenovo 21HGS1JC00; 13th Gen Intel Core i7-1370P, 14 cores / 20 threads; 32,425 MB RAM |
| OS | Windows 11 Pro, 10.0.26200 build 26200 |
| Git | 2.55.0.windows.5 |
| VS Code | 1.141.0 x64 |
| Temurin JDK | 17.0.20.1 (`jdk-17.0.20.101-hotspot`, the default `JAVA_HOME`) and 11.0.32.1 (`jdk-11.0.32.101-hotspot`, for the analyzer only) |
| Maven | 3.10.0 |
| Docker Compose | v5.5.1 |
| Python | 3.12.10 |
| SQLite | 3.49.1, through Python's `sqlite3` (the pipeline writes through this one) |

Python packages are pinned in `requirements.txt`; the ones the pipeline uses are `python-igraph` 1.0.0, `scikit-learn` 1.9.1, `numpy` 2.5.4, `scipy` 1.18.1, `pandas` 3.0.6, `pyarrow` 26.0.0, `locust` 2.46.7, `matplotlib` 3.11.2 and `pytest` 9.1.1.

The i7-1370P is a hybrid CPU (6 performance and 8 efficiency cores). Neither Docker nor WSL2 can pin a container to one core type, so latency can vary between runs for reasons unrelated to the decomposition. Report p95 with its spread across repetitions.

## Pinned repositories

Clones live in `C:\Users\katie\Projects\third-party\`, outside this repo.

| Repo | Pin |
|---|---|
| `kdavenpo/spring-petclinic` (fork) | branch `subject-system`, Spring Boot 3.4.2, based on `4a021e4ccf7a48c8d1b5a68485418a49e1fed606`; modifications A and B committed here; frozen at tag `freeze-2026-10-18` (`6291cdc`) |
| `kdavenpo/spring-petclinic-microservices` (fork) | based on `v3.4.1` = `f9fd559361f11b79e622ee0c0c660f42980a36ac`; source of the `vets` service only; frozen at tag `freeze-2026-10-18` (`eef2dd4`) |
| `kdavenpo/dddsample-core` (fork) | branch `subject-system` at `4c654037bc7159fa40456afb660d14a0e8b1e51c`: pathfinder split into its own app (`257299b`, DECISIONS 24, 47), then request IDs and a `subject` profile for the data-collection run (`4c65403`, DECISIONS 54), on upstream `master` at `d8b896254ed4e18ba8117dcd5bf9a54708bdeaaf`, Spring Boot 3.3.10, Java 17. Run pathfinder first (`.\mvnw -f pathfinder\pom.xml spring-boot:run`, port 8081), then cargo (`.\mvnw spring-boot:run`, port 8080, `/dddsample`). For a data-collection run, build the jars and start each with `--spring.profiles.active=subject` from the repository root, where the access logs go (`logs\`) |
| `khaledsellami/decomp-java-analysis-service` | `main` at `8a433f13e509fb9fdd52f30d5ec459b34c414979` (2025-05-20), unmodified; first pilot run only, replaced 2026-11-07 (local clone removed) |
| `kdavenpo/decomp-parsing-service` (fork) | branch `fix-output-path` at `559570f9cee662264bab51470e49a54a1a7f8ae4`: one-line fix on upstream `main` at `84318d712dcafa96fe40cc29bb025441fc5da2d5` (see below); first pilot run only, replaced 2026-11-07 (local clone removed; the fork stays on GitHub as the cited source) |

**Why the monolith is pinned to Boot 3.4.2, not HEAD.** Monolith HEAD is on Spring Boot 4.1.0, while the microservices repo's latest release is 3.4.1. Different Boot majors bring different Hibernate majors, and two services on two Hibernate generations writing one shared schema can disagree about naming and type mapping, which is exactly where modification A (`Visit → Vet`) would surface. 3.4.2 is the closest the monolith offers. `vets` is not upgraded, because the published microservices split is the reference.

GitHub forks do not carry tags: `git remote add upstream <url>` then `git fetch upstream --tags`.

**Deploying Cargo Tracking's C3** (DECISIONS 65). Two more branches of `kdavenpo/dddsample-core`: `c3-deployment` at `1d67474d` (the split layer, `deploy/`, and pathfinder's `internal` package compiled in), from which every C3 service runs; and `c0-deployment` at `8f430b18` (`subject-system` plus one line trusting `java.time` in queue messages), the baseline, built in a worktree at `third-party\dddsample-c0`. `deploy\build.ps1` builds the jars and images; `deploy\run.ps1 -System c0|c3 -N <n>` makes one measured run. Images: `eclipse-temurin:17.0.13_11-jdk` and `-jre` (the application and the HSQLDB server, which uses the application's own HSQLDB jar), `apache/activemq-classic:6.1.2`, `nginx:1.27.3-alpine`, and `python:3.12.8-slim` for measuring the cost of a call between containers. Every container 1 CPU and 768 MB; Docker Compose v5.5.1.

**Shared database.** `mysql:9.3` pinned by digest `sha256:b9d8b7ec6e6aced08b1cfe50776f8e323c0a625adf4e10e69f90fc686ea10807` (server 9.3.0), started from `subject-system-compose.yml` at the root of the `spring-petclinic` fork. It runs the monolith's `db/mysql/schema.sql` then `data.sql` on first start (mounted as `01-schema.sql`, `02-data.sql`, since MySQL runs init scripts in name order); neither service creates tables. `down` deletes the data; each `up` rebuilds it (7 tables, 6 vets, 10 owners).

## Fixes this machine needed

- **Windows Smart App Control must be Off.** A new Windows 11 install can switch it on by itself; it then blocks unsigned compiled Python modules (`DLL load failed ... Application Control policy`). Windows Security → App & browser control → Smart App Control → Off; Defender stays on.
- **`DOCKER_API_VERSION=1.44`** as a user environment variable: Testcontainers (in Boot 3.4.2) otherwise announces API 1.32, which current Docker Engine rejects. `[Environment]::SetEnvironmentVariable('DOCKER_API_VERSION', '1.44', 'User')`, then a new terminal.
- **UTF-8 everywhere.** Without it, Java and Python use the Windows code page (Cp1252) and the analyzer's JSON comes out invalid: run the analyzer with `"-Dfile.encoding=UTF-8"` (quoted, or PowerShell splits it), the parsing service with `python -X utf8`, and open JSON files with `encoding="utf-8"` (the loader does).
- **Line endings.** `.gitattributes` (`* text=auto`) stores text files with LF whatever the editor saves.

## How the frozen static data was produced (2026-10-18)

*Superseded 2026-11-07:* the bytecode extractor (`loader/extract_bytecode.py`) replaced the analyzer and the parsing service for both systems (DECISIONS 25, 38); it reproduced this data exactly before constructor calls were counted. The steps below are kept as the record of the first pilot run; the output stays in `data/static/2026-10-18`, and the two local clones and their output folders (`analysis-out`, `parsing-out`) were removed on 2026-11-15.

`data/static/2026-10-18` is the analyzer's output on the frozen code. To reproduce it:

1. **One source folder, two junctions** (no admin rights needed): `third-party\subject-src\clinic-core` → `spring-petclinic`, `third-party\subject-src\vets` → `spring-petclinic-microservices\spring-petclinic-vets-service` (`New-Item -ItemType Junction …`).
2. **Build the analyzer with JDK 11**, not 17: set `$env:JAVA_HOME` to the JDK 11 folder, then `mvn clean compile assembly:single` (about a minute). Ignore its Dockerfile, whose base images are retired; the `maven-default-http-blocker` warning is harmless.
3. **Run it in normal mode**, not `-d` (on Windows paths `-d` names every service `NO_NAME_FOUND_n`), without `-t` (production classes only), after deleting any old output (it skips work if output exists):
   `java "-Dfile.encoding=UTF-8" -jar target\DecompAnalysis.jar analyze subject -p …\subject-src -o …\analysis-out`
   Result: 26 classes, 413 methods (135 local), 188 resolved and 21 failed invocations. Of the 21, 15 are framework calls and 6 are inherited Spring Data calls (`owners.save(…)` ×5, `vetRepository.findAll()` ×1), which the loader credits to the repository (DECISIONS 8). `vets.system.VetsProperties` is a Java record, which the analyzer skips.
4. **Parsing service** (its own venv, `third-party\.venv-parsing`, because its requirements cap scikit-learn below 1.4), from inside its folder:
   `python -X utf8 main.py parse subject -p ..\analysis-out\subject -o ..\parsing-out`
   `-p` is the analysis output folder. It carries one upstream fix: `DataHandler.load_all` tested `if not self.output_path and not os.path.exists(...)`, so with an output path it skipped every file; changed `and` to `or` (`decparsing/dataHandler.py` line 49, upstream commit `94a7b9f`).

Things to know about the analyzer's output, all handled by the loader:
- The output is JSON (`typeData.json`, `methodData.json`, `invocationData.json`). The resolved calls are inside `methodData.json`; `invocationData.json` holds only the unresolved ones, with `invokedObject` written as `"\nUNKNOWN\n"`.
- `methodData.json` also lists inherited `java.lang.Object` methods; keep `isLocal == True`.
- `referencedTypes` includes JDK and framework types, and names the analyzer invents for annotations it cannot resolve; keep only types that are analyzed classes in `typeData.json`.

The bytecode in `data/bytecode/2026-10-25` (receivers for DECISIONS 3) is `javap -c -p` and `jdeps -verbose:class` output of the frozen classes, recompiled from the `freeze-2026-10-18` tags; see that folder's README.
