"""Report what the project database holds: row counts per table and endpoint coverage.

Usage, from the repository root, after both loaders:
    python -m loader.report data/project.db
"""
import sys

from loader.db import connect

TABLES = ("node", "edge_fact", "endpoint_reach", "endpoint_load", "endpoint_call",
          "decomposition", "decomp_parent", "cluster", "assignment", "metric_result", "annotation")


def main(db_path):
    con = connect(db_path)

    print("Rows per table")
    for table in TABLES:
        print(f"    {table:15} {con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]:6}")

    print("\nNodes by type")
    for node_type, n in con.execute("SELECT node_type, COUNT(*) FROM node GROUP BY node_type ORDER BY node_type"):
        print(f"    {node_type:15} {n:6}")

    print("\nEdge facts by signal and type")
    for signal, edge_type, n in con.execute(
            "SELECT signal, edge_type, COUNT(*) FROM edge_fact GROUP BY signal, edge_type ORDER BY signal, edge_type"):
        print(f"    {signal:8} {edge_type:12} {n:6}")

    for run_id, total in con.execute(
            "SELECT run_id, SUM(num_requests) FROM endpoint_load GROUP BY run_id ORDER BY run_id").fetchall():
        print(f"\nEndpoint coverage, run {run_id}: {total} requests")
        print(f"    {'endpoint':52} {'requests':>8} {'share':>6} {'errors':>6} {'p95 ms':>7} {'classes':>7}")
        for name, n, failures, p95, classes in con.execute(
                "SELECT e.name, COALESCE(l.num_requests, 0), COALESCE(l.failures, 0), l.p95_ms, "
                "(SELECT COUNT(*) FROM endpoint_reach r WHERE r.endpoint = e.node_id AND r.unit_level = 'class') "
                "FROM node e LEFT JOIN endpoint_load l ON l.endpoint = e.node_id AND l.run_id = ? "
                "WHERE e.node_type = 'endpoint' ORDER BY e.parent_service, e.name", (run_id,)):
            p95_text = f"{p95:7.1f}" if p95 is not None else "      -"
            print(f"    {name:52} {n:8} {100 * n / total:5.1f}% {failures:6} {p95_text} {classes:7}")
        exercised = con.execute(
            "SELECT COUNT(*) FROM endpoint_load WHERE run_id = ? AND num_requests > 0", (run_id,)).fetchone()[0]
        endpoints = con.execute("SELECT COUNT(*) FROM node WHERE node_type = 'endpoint'").fetchone()[0]
        covered, classes = con.execute(
            "SELECT (SELECT COUNT(DISTINCT r.node_id) FROM endpoint_reach r JOIN endpoint_load l "
            "ON l.endpoint = r.endpoint AND l.run_id = ? WHERE r.unit_level = 'class'), "
            "(SELECT COUNT(*) FROM node WHERE node_type IN ('class', 'entity'))", (run_id,)).fetchone()
        print(f"    endpoints exercised: {exercised} of {endpoints}; classes covered (COV): {covered} of {classes}")
    con.close()


if __name__ == "__main__":
    main(sys.argv[1])