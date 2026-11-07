# Bytecode: starting system, captured 2026-11-07

`javap -v -p` output for the compiled classes of the starting system (`clinic-core` + `vets`) at tag `freeze-2026-10-18`. The bytecode extractor (`loader/extract_bytecode.py`, DECISIONS 19 and 25) reads it in place of Sellami's analyzer. Verbose mode adds what `javap -c -p` (the 2026-10-25 capture) leaves out: annotations with their values, generic signatures, and local-variable tables. Do not regenerate it into this folder; a new capture goes in a new dated folder.

## Source code

| Service | Repository | Tag | Commit | Classes from |
|---|---|---|---|---|
| `clinic-core` | `kdavenpo/spring-petclinic` | `freeze-2026-10-18` | `6291cdc` | `target\classes` |
| `vets` | `kdavenpo/spring-petclinic-microservices` | `freeze-2026-10-18` | `eef2dd4` | `spring-petclinic-vets-service\target\classes` |

The classes were rebuilt by Maven from the tag (`mvnw -q clean compile`) just before the capture. `clean` matters: without it, `target\classes` held classes compiled by the VS Code Java extension (the Eclipse compiler), which names lambdas `lambda$0` rather than javac's `lambda$findOwner$0`. The 2026-10-25 capture has the Eclipse compiler's classes; its calls and receivers are the same.

## Files

| File | Produced by |
|---|---|
| `clinic-core.javap-v.txt`, `vets.javap-v.txt` | `javap -v -p`: every class's constant pool, fields, methods, bytecode and attributes |

The file name before `.javap-v.txt` is the service name the extractor gives each class. Tools: `javap` 17.0.20.1 (Temurin JDK 17). Output is UTF-8 with a byte-order mark and Windows line endings (PowerShell `Out-File -Encoding utf8`). All compiled classes are included, also those that are not nodes; the loader decides which are.

## How it was produced (Windows, PowerShell)

```
$out = "C:\Users\katie\Projects\cs8674-project\data\bytecode\2026-11-07"
New-Item -ItemType Directory -Force $out

cd C:\Users\katie\Projects\third-party\spring-petclinic
.\mvnw.cmd -q clean compile
$files = (Get-ChildItem target\classes -Recurse -Filter *.class).FullName
javap -v -p $files | Out-File -Encoding utf8 "$out\clinic-core.javap-v.txt"

cd C:\Users\katie\Projects\third-party\spring-petclinic-microservices
.\mvnw.cmd -q -pl spring-petclinic-vets-service -am clean compile
cd spring-petclinic-vets-service
$files = (Get-ChildItem target\classes -Recurse -Filter *.class).FullName
javap -v -p $files | Out-File -Encoding utf8 "$out\vets.javap-v.txt"
```

Run javap straight after each compile, before the IDE rebuilds the classes.

## License note

These files are disassembled from Spring PetClinic (Apache License 2.0, © the original authors). Keep this note if this repository is ever made public.
