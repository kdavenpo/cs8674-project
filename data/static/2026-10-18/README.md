# Static data: starting system, frozen 2026-10-18

Static analysis of the CS 8674 starting system (`clinic-core` + `vets`), produced on 2026-10-18 from the code tagged `freeze-2026-10-18`. This is the input to the 10/25 loader. Do not regenerate it into this folder; a new run goes in a new dated folder.

## Source code analyzed

| Service | Repository | Tag | Commit |
|---|---|---|---|
| `clinic-core` | `kdavenpo/spring-petclinic` | `freeze-2026-10-18` | `6291cdc` |
| `vets` | `kdavenpo/spring-petclinic-microservices` (module `spring-petclinic-vets-service`) | `freeze-2026-10-18` | `eef2dd4` |

## Files

| Folder | Files | Produced by |
|---|---|---|
| `analysis/` | `typeData.json`, `methodData.json`, `invocationData.json` | `khaledsellami/decomp-java-analysis-service` @ `8a433f1` |
| `parsing/` | `class_calls`, `class_interactions`, `class_tfidf`, `class_word_count` (`.parquet`) | `kdavenpo/decomp-parsing-service` @ `559570f` (upstream `84318d7` + output-path fix) |

Counts: 26 classes (27 source types; the analyzer skips the record `VetsProperties`), 413 methods (135 local), 188 resolved and 21 unresolved invocations (`invocationData.json`). Parsing matrices are 26 × 26.

## How it was produced (Windows, PowerShell)

`subject-src` holds two directory junctions: `clinic-core` → the `spring-petclinic` checkout, `vets` → `spring-petclinic-microservices\spring-petclinic-vets-service`.

```
java "-Dfile.encoding=UTF-8" -jar target\DecompAnalysis.jar analyze subject -p <third-party>\subject-src -o <third-party>\analysis-out
python -X utf8 main.py parse subject -p ..\analysis-out\subject -o ..\parsing-out
```

Normal mode, not `-d`. Rules the loader applies to this data (node set, inherited Spring Data calls, analyzed-classes-only, shared-table edge) are fixed in the freeze memo of 2026-10-18, §5.

## License note

`methodData.json` and `typeData.json` contain source text of Spring PetClinic (Apache License 2.0, © the original authors). Keep this note, or drop the `content` fields, if this repository is ever made public.
