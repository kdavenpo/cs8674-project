# Bytecode: starting system, captured 2026-10-25

`javap` and `jdeps` output for the compiled classes of the starting system (`clinic-core` + `vets`) at tag `freeze-2026-10-18`. The loader reads the `javap` output to find the receiver class of each inherited call (freeze memo §9, `docs/DECISIONS.md` entry 3). The `jdeps` output is for the jdeps cross-check (memo §5.5). Do not regenerate it into this folder; a new capture goes in a new dated folder.

## Source code

| Service | Repository | Tag | Commit | Classes from |
|---|---|---|---|---|
| `clinic-core` | `kdavenpo/spring-petclinic` | `freeze-2026-10-18` | `6291cdc` | `target\classes` |
| `vets` | `kdavenpo/spring-petclinic-microservices` | `freeze-2026-10-18` | `eef2dd4` | `spring-petclinic-vets-service\target\classes` |

The classes were recompiled from the tag (`mvnw -q compile`) just before the capture.

## Files

| File | Produced by |
|---|---|
| `clinic-core.javap.txt`, `vets.javap.txt` | `javap -c -p`: every class's methods and bytecode, with each call's receiver class |
| `clinic-core.jdeps.txt`, `vets.jdeps.txt` | `jdeps -verbose:class`: every class each class depends on |

Tools: `javap` and `jdeps` 17.0.20.1 (Temurin JDK 17). Output is UTF-8 with a byte-order mark and Windows line endings (PowerShell `Out-File -Encoding utf8`). All compiled classes are included, also those that are not nodes; the loader uses only the analyzed classes.

## How it was produced (Windows, PowerShell)

```
$out = "C:\Users\katie\Projects\cs8674-project\data\bytecode\2026-10-25"
cd C:\Users\katie\Projects\third-party\spring-petclinic
.\mvnw.cmd -q compile
$files = (Get-ChildItem target\classes -Recurse -Filter *.class).FullName
javap -c -p $files | Out-File -Encoding utf8 "$out\clinic-core.javap.txt"
jdeps -verbose:class target\classes | Out-File -Encoding utf8 "$out\clinic-core.jdeps.txt"

cd C:\Users\katie\Projects\third-party\spring-petclinic-microservices
.\mvnw.cmd -q -pl spring-petclinic-vets-service -am compile
cd spring-petclinic-vets-service
$files = (Get-ChildItem target\classes -Recurse -Filter *.class).FullName
javap -c -p $files | Out-File -Encoding utf8 "$out\vets.javap.txt"
jdeps -verbose:class target\classes | Out-File -Encoding utf8 "$out\vets.jdeps.txt"
```

## License note

These files are disassembled from Spring PetClinic (Apache License 2.0, © the original authors). Keep this note if this repository is ever made public.
