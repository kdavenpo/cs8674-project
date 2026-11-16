# Bytecode: Cargo Tracking starting system, captured 2026-11-15

`javap -v -p` output for the compiled classes of Cargo Tracking's starting system: `cargo-core` (DDDSample without pathfinder) and `pathfinder` (split into its own app, DECISIONS 24 and 47). The bytecode extractor (`loader/extract_bytecode.py`) reads it. Do not regenerate it into this folder; a new capture goes in a new dated folder.

## Source code

| Service | Repository | Branch | Commit | Classes from |
|---|---|---|---|---|
| `cargo-core` | `kdavenpo/dddsample-core` | `subject-system` | `257299b` | `target\classes` |
| `pathfinder` | `kdavenpo/dddsample-core` | `subject-system` | `257299b` | `pathfinder\target\classes` |

The run's code (`4c65403`, DECISIONS 54) adds only configuration classes and a `subject` profile, which the extractor leaves out, so this capture holds for it. The classes were rebuilt by Maven (`mvnw -q clean compile`) just before the capture, for the reason given in `../2026-11-07/README.md`.

## Files

| File | Classes |
|---|---|
| `cargo-core.javap-v.txt` | 98 class files |
| `pathfinder.javap-v.txt` | 8 class files |

`data-markers.txt` is not captured: it names DDDSample's own data-object markers (`ValueObject`, `DomainEntity`, `DomainEvent`), which the loader takes as its third argument (DECISIONS 52).

The file name before `.javap-v.txt` is the service name the extractor gives each class. Output is UTF-8 with a byte-order mark and Windows line endings (PowerShell `Out-File -Encoding utf8`). All compiled classes are included; the loader decides which are nodes.

## How it was produced (Windows, PowerShell)

```
$out = "C:\Users\katie\Projects\cs8674-project\data\bytecode\2026-11-15"
New-Item -ItemType Directory -Force $out
cd C:\Users\katie\Projects\third-party\dddsample-core
.\mvnw.cmd -q clean compile
$files = (Get-ChildItem target\classes -Recurse -Filter *.class).FullName
javap -v -p $files | Out-File -Encoding utf8 "$out\cargo-core.javap-v.txt"
.\mvnw.cmd -q -f pathfinder\pom.xml clean compile
$files = (Get-ChildItem pathfinder\target\classes -Recurse -Filter *.class).FullName
javap -v -p $files | Out-File -Encoding utf8 "$out\pathfinder.javap-v.txt"
```
