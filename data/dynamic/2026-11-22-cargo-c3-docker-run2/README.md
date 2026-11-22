# 2026-11-22-cargo-c3-docker-run2

One measured run of Cargo Tracking's C3 (`moves/cargo_c3.csv`), branch `c3-deployment` of `kdavenpo/dddsample-core`: service-0 to service-4, in the deployment setup of DECISIONS 65: HSQLDB server, ActiveMQ and an nginx router in containers, 1 CPU and 768 MB each.

Made by `deploy/run.ps1 -System c3 -N 2` (in `dddsample-core`): a fresh start, every service started, a 1-minute warm-up not kept, then `load/locustfile_cargo.py` with 10 users for 10 minutes. Runs alternated C0 and C3, three each. Only the measured window (`locust_stats_history.csv`) is analyzed; the access logs also hold the warm-up.

Access logs as in the run of 2026-11-16 (`tmpl=`, `rid=`, `in=`), times in UTC. Compared in `docs/CARGO_DEPLOYMENT_2026-11-22.md` (`python -m analysis.deployment`).
