# Cargo Tracking C3: the expert's notes (main study)

Started: 2026-11-22  Finished: 2026-11-22  (17 minutes, then one revision after the build specification)

## Goal

Written before looking at the suggestions. Which goal(s) from "Which metrics fit your goal" guide this C3, and why:

- Containing failures
- Fast responses

The same goals as the pilot, so the two C3s can be compared. Rules set before looking at the suggestions:

1. Apply the suggestions that help containing failures or fast responses.
2. Then apply any other suggestion that improves at least one metric and worsens none.
3. Move every node in a flagged service (one class, or no endpoint) to the largest service, service 0.

## Starting parent

C2, the rule's pick (average SM: C1 0.106, C2 0.136).

## Suggestions

The app saves applied moves only, so a declined suggestion and its reason go here. C1 and C2 place 76 nodes differently; for 68 of them C2 already follows the guidance, so the tool suggested 8 moves.

| # | Move | Applied? | Reason |
|---|---|---|---|
| 1 | CargoRoutingDTO → service 0 | No | No effect on the goals |
| 2 | CargoRoutingDTOAssembler → service 0 | Yes | Rule 2: no downside |
| 3 | HandlingEvent → service 2 | No | No effect on the goals |
| 4 | HandlingEventRepositoryJPA → service 2 | No | Hurts the goals |
| 5 | LegDTO → service 0 | No | Mixed: no effect on the goals |
| 6 | Location → service 4 | No | No effect on the goals |
| 7 | LocationRepositoryJPA → service 4 | No | Hurts the goals |
| 8 | VoyageRepositoryJPA → service 1 | Yes | Rule 1: helps both goals |

Reasons written up after the session from each suggestion's column in the app's impact table (each one's change on its own, from C2 plus the own moves), applying the rules above; confirmed by the expert.

## Flags

The clean-up's warnings and flags (one-class services, services with no endpoint), and what you did about each:

- Every node in a flagged service moved to service 0 under rule 3: 13 moves, all classes no request reached, so no metric changes. Their placement decides only where their code goes in the build.
- `UploadDirectoryScanner` was first put in service 2 by mistake, then corrected to service 0 in the moves file.
- Revision after the build specification: `UploadDirectoryScanner` moved from 0 back to 2, with its code neighbours (all its links are to service 2). The other 17 unreached classes are already with their neighbours in service 0, or have no code links (the marker interfaces `DomainEntity`, `DomainEvent`, `ValueObject`, and `HandlingReportService`). No metric changes (the class has no traffic). The first version of C3 is commit `e67ebd6`.

## Own moves

Anything beyond the suggestions; the reason also goes in the app's Reason box.

The 13 flag moves (rule 3, revised for `UploadDirectoryScanner`), as recorded in `moves/cargo_c3.csv`. All are classes no request reached. No other own moves.

| # | Node | → service | Reason |
|---|---|---|---|
| 1 | `DateUtils` | 0 | Flag: move to largest service |
| 2 | `Schedule` | 0 | Flag: move to largest service |
| 3 | `Voyage$Builder` | 0 | Flag: move to largest service |
| 4 | `AndSpecification` | 0 | Flag: move to largest service |
| 5 | `NotSpecification` | 0 | Flag: move to largest service |
| 6 | `OrSpecification` | 0 | Flag: move to largest service |
| 7 | `SampleDataGenerator` | 0 | Flag: move to largest service |
| 8 | `SampleDataGenerator$1` | 0 | Flag: move to largest service |
| 9 | `SampleLocations` | 0 | Flag: move to largest service |
| 10 | `SampleVoyages` | 0 | Flag: move to largest service |
| 11 | `UploadDirectoryScanner` | 2 | Flag: move to service it is connected to. |
| 12 | `HandlingReportService` | 0 | Flag: move to largest service |
| 13 | `CargoTrackingViewAdapter$1` | 0 | Flag: move to largest service |

## What the final C3 looks like

Change from start (from the app's metrics table), services that cut across teams, merged or flagged services, anything surprising:

- 5 services (from C2's 18); no service merged or flagged at the end.
- Against C2 (the start): remote calls per request 1.86 → 1.70, estimated p95 11.1 → 11.0 ms, SM against traffic 0.235 → 0.238, ICP against code 0.443 → 0.396. C1 still has fewer remote calls (1.27) and a lower estimated p95 (10.8 ms).
- Jaccard with C2 0.915, with C1 0.172.
- Service 1 cuts across teams: it holds pathfinder with cargo-core's routing pages and routing code, as in C2.
- Remote calls behind the handling-report queue rose from 0.93 to 1.09 per request. The app does not show these.
- The build specification shows startup code (`SampleDataGenerator`) calling services 1 and 2: a deployment issue for Nov 28.
