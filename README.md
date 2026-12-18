# CS 8674 Master's Project

Derives microservice boundaries from one class graph twice, once weighted by static code structure and once by runtime traffic, then measures whether an expert reconciliation of the two improves on either.

**Status:** complete. Both systems are decomposed and scored, both expert reconciliations (C3) are built, and Cargo Tracking's C3 is deployed and measured against its estimate. Final report submitted December 18, 2026: [*Static and Dynamic Decompositions of Existing Systems: Reconciled by an Expert and Tested by Deployment*](paper/CS8674_final-report_katie-davenport_2026-12-18.pdf) (PDF).

## Background

Katie Davenport · Khoury College, Northeastern University · advisor: Prof. Yvonne Coady.
The literature review and design proposal define the approach, the three research questions, and the evaluation plan.

Two subject systems, each a monolith split into two services as its starting system:

- **Spring PetClinic (pilot):** `clinic-core` and `vets`, over one shared schema. Two modifications add realistic coupling (freeze memo §4).
- **Cargo Tracking (main study):** DDDSample split into `cargo-core` and `pathfinder`, called over HTTP, with five JMS queues inside `cargo-core` (DECISIONS 24, 47). Fork: [kdavenpo/dddsample-core](https://github.com/kdavenpo/dddsample-core/tree/subject-system), branch `subject-system` at `4c65403`.

For each, Leiden runs on a static graph (C1) and a dynamic graph (C2) over the same nodes, and an expert reconciles the two in the app (C3). Every rule added along the way, with its reason and effect, is in `docs/DECISIONS.md`.

## Frozen state (Oct 18, 2026)

- `docs/FREEZE_MEMO_2026-10-18_katie-davenport.md`: the rules, weight preset, C3 algorithm and starting-system construction, fixed before any data-collection run.
- `data/bytecode/2026-11-07/`: `javap -v -p` output of the frozen starting system, with README; `data/static/2026-11-07/facts.json` is the extractor's output from it.
- `data/static/2026-10-18/` and `data/bytecode/2026-10-25/`: the analyzer's output and the earlier bytecode capture the pilot was first loaded from (kept for the record; DECISIONS 38).
- Subject-system code, tag `freeze-2026-10-18` in both forks:
 - [spring-petclinic](https://github.com/kdavenpo/spring-petclinic/tree/freeze-2026-10-18) (`clinic-core`)
 - [spring-petclinic-microservices](https://github.com/kdavenpo/spring-petclinic-microservices/tree/freeze-2026-10-18) (`vets`)

## Requirements

| | Version |
|---|---|
| Java | Temurin JDK 17.0.20.1 |
| Maven | 3.10.0 |
| Python | 3.12.10 |
| Docker Compose | v5.5.1 |

Machine, exact versions and repository pins: `docs/ENVIRONMENT.md`.

## Setup

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

The subject systems are built and run from their forks (see `docs/ENVIRONMENT.md` for the commands). The data they produced is committed under `data/`, so the analysis below needs only Python.

## Usage

All commands run from the repository root. Each system has its own database; neither database is committed, since each is rebuilt from the committed data.

**PetClinic (pilot)**

```
python -m loader.extract_bytecode data/bytecode/2026-11-07 data/static/2026-11-07/facts.json
python -m loader.load_static data/static/2026-11-07/facts.json data/project.db
python -m loader.load_dynamic data/dynamic/2026-10-25-run1 data/project.db
python -m analysis.cluster data/project.db 2026-10-25-run1
python -m analysis.metrics data/project.db 2026-10-25-run1
python -m analysis.reconcile data/project.db moves/petclinic_c3.csv
python -m analysis.metrics data/project.db 2026-10-25-run1
python -m analysis.runtime data/project.db 2026-10-25-run1 data/dynamic/2026-11-08-remote-call/summary.json
python -m loader.report data/project.db
```

**Cargo Tracking (main study)**

```
python -m loader.extract_bytecode data/bytecode/2026-11-15 data/static/2026-11-15/facts.json
python -m loader.load_static data/static/2026-11-15/facts.json data/cargo.db data/bytecode/2026-11-15/data-markers.txt
python -m loader.load_dynamic data/dynamic/2026-11-16-cargo-run1 data/cargo.db
python -m analysis.cluster data/cargo.db 2026-11-16-cargo-run1
python -m analysis.metrics data/cargo.db 2026-11-16-cargo-run1
python -m analysis.reconcile data/cargo.db moves/cargo_c3.csv C2
python -m analysis.metrics data/cargo.db 2026-11-16-cargo-run1
python -m analysis.runtime data/cargo.db 2026-11-16-cargo-run1 data/dynamic/2026-11-08-remote-call/summary.json
python -m analysis.service_view data/cargo.db C3 --spec docs/build_spec_cargo_C3.md
```

`analysis.reconcile` rebuilds C3 from the expert's saved moves; `analysis.service_view` writes the build specification a decomposition is deployed from. The runtime step's last argument is the measured cost of one remote call (`load/remote_call_cost.py`).

**The app**

```
streamlit run app/app.py
```

Choose the database in the sidebar. Screen 1 shows C1 and C2 side by side with their metrics; screen 2 builds C3 by moving endpoints and classes, with suggested moves and their effect on every metric; screen 3 is the service view. Saving C3 writes `moves/<system>_c3.csv` and scores C3 in the database.

**Deploying Cargo Tracking's C3** (DECISIONS 65)

The services run from branch `c3-deployment` of the [dddsample-core fork](https://github.com/kdavenpo/dddsample-core/tree/c3-deployment), and the baseline from `c0-deployment`; `deploy/README.md` there explains the setup. With Docker running:

```
python -m deploy.generate data/cargo.db C3 ../third-party/dddsample-core/deploy/c3
cd ../third-party/dddsample-core
.\deploy\build.ps1
.\deploy\run.ps1 -System c0 -N 1        # then c3 1, c0 2, c3 2, c0 3, c3 3
cd ../../cs8674-project
python -m analysis.deployment data/cargo.db C3 data/dynamic/2026-11-08-remote-call/summary.json data/dynamic/2026-11-22-remote-call-docker/summary.json --baseline data/dynamic/2026-11-22-cargo-c0-docker-run1 data/dynamic/2026-11-22-cargo-c0-docker-run2 data/dynamic/2026-11-22-cargo-c0-docker-run3 --deployed data/dynamic/2026-11-22-cargo-c3-docker-run1 data/dynamic/2026-11-22-cargo-c3-docker-run2 data/dynamic/2026-11-22-cargo-c3-docker-run3
```

`deploy/compare_pages.py` checks that a deployed decomposition answers as the starting system does.

**Tests**

```
python -m pytest -q
```

The loader expects a compiled Java Spring Boot system using JPA and Spring Data, with one `javap -v -p` file per service named `<service>.javap-v.txt` (see `data/bytecode/2026-11-07/README.md` for the commands). Messaging (JMS, Kafka, RabbitMQ), HTTP calls between services and request mappings are read from tables of common Spring libraries, so nothing is specific to either subject system. The tests check the counts for both snapshots.

## Results

- `docs/PILOT_RESULTS_2026-11-01.md`: PetClinic.
- `docs/CARGO_RESULTS_2026-11-16.md`: Cargo Tracking, including its C3.
- `docs/CARGO_DEPLOYMENT_2026-11-22.md`: Cargo Tracking's C3 deployed, against its estimate (RQ2).
- `moves/`: each C3's moves and the expert's notes.
- `docs/THREATS.md`: the working list of threats to validity behind the report's Section 19.

## License

- **Code and data:** MIT License (see `LICENSE`).
- **The final report** (`paper/`): © 2026 Katie Davenport, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) (see `paper/LICENSE`). You may share and adapt it with credit.
- **The forks** of the subject systems keep their upstream licenses: MIT for DDDSample and Apache 2.0 for Spring PetClinic. Each fork's `MODIFICATIONS.md` lists the changes.
