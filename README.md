# CS 8674 Master's Project

Derives microservice boundaries from one class graph twice, once weighted by static code structure and once by runtime traffic, then measures whether an expert reconciliation of the two improves on either.

**Status:** in development. Build Oct–Nov 2026, experiments Nov 2026, final paper Dec 2026.

## Background

Katie Davenport · Khoury College, Northeastern University · advisor: Prof. Yvonne Coady.
The literature review and design proposal define the approach, the three research questions, and the evaluation plan.

Subject system: Spring PetClinic, split into two services over one shared schema.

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
| Java (default) | Temurin JDK 17.0.20.1 |
| Java (parser) | Temurin JDK 11.0.32.1 |
| Maven | 3.10.0 |
| Python | 3.12.10 |
| Docker Compose | v5.5.1 |

Maven reads `JAVA_HOME`. Set it to the JDK 11 path in the shell where you build the static analysis service; everything else uses 17.

## Setup

TODO

## Usage

Build the database from the static snapshot, from the repository root:

```
python -m loader.extract_bytecode data/bytecode/2026-11-07 data/static/2026-11-07/facts.json
python -m loader.load_static data/static/2026-11-07/facts.json data/project.db
python -m loader.load_dynamic data/dynamic/2026-10-25-run1 data/project.db
python -m analysis.cluster data/project.db 2026-10-25-run1
python -m analysis.metrics data/project.db 2026-10-25-run1
python -m analysis.runtime data/project.db 2026-10-25-run1
python -m pytest tests
python -m loader.report data/project.db
```

The loader expects a Java Spring Boot system using JPA and Spring Data, compiled, with one `javap -v -p` file per service named `<service>.javap-v.txt` (see `data/bytecode/2026-11-07/README.md` for the commands). The tests check the counts for the PetClinic snapshot.

## Results

TODO
