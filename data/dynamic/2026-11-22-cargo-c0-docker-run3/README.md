# 2026-11-22-cargo-c0-docker-run3

One measured run of the starting system (C0), branch `c0-deployment` of `kdavenpo/dddsample-core` (`subject-system` plus the `java.time` line): cargo-core and pathfinder, in the deployment setup of DECISIONS 65: HSQLDB server, ActiveMQ and an nginx router in containers, 1 CPU and 768 MB each.

Made by `deploy/run.ps1 -System c0 -N 3` (in `dddsample-core`): a fresh start, every service started, a 1-minute warm-up not kept, then `load/locustfile_cargo.py` with 10 users for 10 minutes. Runs alternated C0 and C3, three each. Only the measured window (`locust_stats_history.csv`) is analyzed; the access logs also hold the warm-up.

Access logs as in the run of 2026-11-16 (`tmpl=`, `rid=`, `in=`), times in UTC. Compared in `docs/CARGO_DEPLOYMENT_2026-11-22.md` (`python -m analysis.deployment`).
