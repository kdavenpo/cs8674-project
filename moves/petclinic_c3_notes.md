# PetClinic C3: the expert's notes (pilot)

Started: ____  Finished: ____  (time spent is worth reporting)

## Goal

Which goal(s) from "Which metrics fit your goal" guide this C3, and why:

- Containing failures
- Fast responses

## Starting parent

C1 (the rule's pick) / C2. If C2, why:

## Suggestions

The app saves applied moves only, so a declined suggestion and its reason go here.

| # | Move | Applied? | Reason |
|---|---|---|---|
| 1 | GET /owners → a new service | No | Hurts goals |
| 2 | POST …/visits/new → service 0 | Yes | Helps goals |
| 3 | Owner → service 1 | No | No impact |
| 4 | OwnerRepository → service 1 | No | Hurts goals |
| 5 | PetType → service 0 | No | No impact |
| 6 | PetTypeFormatter → service 0 | No | No impact |
| 7 | Vet (clinic-core) → service 0 | No | No impact |
| 8 | Visit → service 1 | No | No impact |

## Own moves

Anything beyond the suggestions; the reason also goes in the app's Reason box.

- `GET /` → service 0. Why: a single endpoint shouldn't be alone.
- `GET /oups` → service 0. Why: a single endpoint shouldn't be alone.

## What the final C3 looks like

Change from start (from the app's metrics table), merged or flagged services, anything surprising:

-
