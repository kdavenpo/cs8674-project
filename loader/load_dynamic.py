"""Load one data-collection run (the services' access logs) into the project database.

A request from outside counts for its endpoint's load. When the logs record request IDs (DECISIONS 37),
a request that arrived with an ID came from another service: it is not load from outside, but a
call made while serving the request with that ID, counted in endpoint_call.

Run after load_static, which builds the database and its endpoint nodes. Loading a run again
replaces that run's rows.

Usage, from the repository root:
    python -m loader.load_dynamic data/dynamic/2026-10-25-run1 data/project.db
"""
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from loader.db import connect

# Tomcat access log line: [time] "METHOD target HTTP/x" status microseconds tmpl=template, then
# optionally rid=<the request's ID> in=<the ID it arrived with, or - from outside> (DECISIONS 37)
ACCESS = re.compile(r'^\[([^\]]+)\] "(\S+) (\S+) [^"]*" (\d{3}) (\d+) tmpl=(\S*)(?: rid=(\S+) in=(\S+))?')
# access-<service>.<date>.log, as set by server.tomcat.accesslog.prefix
LOG_NAME = re.compile(r"^access-(.+?)\.\d{4}-\d{2}-\d{2}\.log$")


def run_window(run):
    """First and last second (epoch) of the Locust run, from its one-second history."""
    with open(Path(run) / "locust_stats_history.csv", newline="", encoding="utf-8") as f:
        seconds = [int(row["Timestamp"]) for row in csv.DictReader(f)]
    return min(seconds), max(seconds)


def path_matcher(templates):
    """A function from a request path to the endpoint template it fits, or None. A path the
    templates do not fit is tried again without its first part, the service's context path
    (/dddsample/admin/list fits /admin/list)."""
    patterns = [(t, re.compile("^" + "/".join("[^/]+" if part.startswith("{") else re.escape(part)
                                              for part in t.split("/")) + "$"))
                for t in templates]

    def match(path):
        for candidate in (path, "/" + path.split("/", 2)[2] if path.count("/") > 1 else None):
            found = [t for t, pattern in patterns if candidate and pattern.match(candidate)]
            if found:
                return found[0] if len(found) == 1 else None
        return None
    return match


def percentile(values, q):
    """Nearest-rank percentile of a list of numbers."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]


def load_run(con, run):
    """Add the run's endpoint_load and endpoint_call rows. Returns the log lines not counted, by reason."""
    run = Path(run)
    start, end = run_window(run)
    endpoints = {}   # (service, HTTP method, template) -> endpoint node
    for endpoint_id, name, service in con.execute(
            "SELECT node_id, name, parent_service FROM node WHERE node_type = 'endpoint'"):
        http_method, template = name.split(" ", 1)
        endpoints[service.removeprefix("service:"), http_method, template] = endpoint_id

    durations = defaultdict(list)   # endpoint -> milliseconds, one per request
    errors = Counter()              # endpoint -> responses with status 400 or above
    entry = {}                      # request ID -> the endpoint of the request from outside
    called = []                     # (request ID, endpoint) for each call from another service
    skipped = Counter()
    for log in sorted(run.glob("access-*.log")):
        service = LOG_NAME.match(log.name).group(1)
        match = path_matcher({t for s, _, t in endpoints if s == service})
        for line in log.read_text(encoding="utf-8").splitlines():
            fields = ACCESS.match(line)
            if not fields:
                skipped["unreadable line"] += 1
                continue
            when, http_method, target, status, micros, template, request_id, came_with = fields.groups()
            if not start <= datetime.strptime(when, "%d/%b/%Y:%H:%M:%S %z").timestamp() <= end:
                skipped["outside the run"] += 1
                continue
            # A @RequestMapping with no method answers every method: its endpoint is "ANY <path>" (DECISIONS 50).
            known = lambda t: endpoints.get((service, http_method, t)) or endpoints.get((service, "ANY", t))
            if not known(template):
                # An error page replaces the template (GET /oups is logged as /error),
                # so fall back to the path in the request line.
                template = match(target.split("?")[0]) or template
            endpoint = known(template)
            if not endpoint:
                skipped[f"not an endpoint: {http_method} {template}"] += 1
                continue
            if came_with not in (None, "-"):   # from another service, while serving request came_with
                called.append((came_with, endpoint))
                continue
            if request_id:
                entry[request_id] = endpoint
            durations[endpoint].append(int(micros) / 1000)
            if int(status) >= 400:
                errors[endpoint] += 1

    calls = Counter()
    for request_id, endpoint in called:
        if request_id in entry:
            calls[entry[request_id], endpoint] += 1
        else:
            skipped["call from another service for a request not in the run"] += 1

    con.execute("DELETE FROM endpoint_load WHERE run_id = ?", (run.name,))
    con.execute("DELETE FROM endpoint_call WHERE run_id = ?", (run.name,))
    for endpoint, ms in sorted(durations.items()):
        con.execute(
            "INSERT INTO endpoint_load (run_id, endpoint, http_method, num_requests, failures, p50_ms, p95_ms, rps) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (run.name, endpoint, endpoint.split(":")[-1].split(" ")[0], len(ms), errors[endpoint],
             percentile(ms, 50), percentile(ms, 95), len(ms) / (end - start)),
        )
    # fanout: the calls per request to the caller, the measured remote calls per request (DECISIONS 37)
    con.executemany(
        "INSERT INTO endpoint_call (run_id, caller_endpoint, callee_endpoint, calls, fanout) VALUES (?, ?, ?, ?, ?)",
        [(run.name, caller, callee, n, n / len(durations[caller])) for (caller, callee), n in sorted(calls.items())])
    return skipped


def check_mappings(con, run):
    """Compare Actuator's endpoints for the analyzed controllers with the endpoint nodes.

    Returns (in Actuator only, in the database only), each a set of (service, endpoint, controller).
    """
    classes = {n for n, in con.execute("SELECT node_id FROM node WHERE node_type IN ('class', 'entity')")}
    actuator = set()
    for path in Path(run).glob("*.mappings.json"):
        service = path.name.split(".")[0]
        for context in json.loads(path.read_text(encoding="utf-8-sig"))["contexts"].values():
            for mapping in context["mappings"]["dispatcherServlets"]["dispatcherServlet"]:
                details = mapping.get("details") or {}
                handler = details.get("handlerMethod") or {}
                if handler.get("className") in classes:
                    conditions = details["requestMappingConditions"]
                    for http_method in conditions["methods"]:
                        for pattern in conditions["patterns"]:
                            actuator.add((service, f"{http_method} {pattern}", handler["className"]))
    database = {(service.removeprefix("service:"), name, controller) for name, service, controller in con.execute(
        "SELECT name, parent_service, parent_class FROM node WHERE node_type = 'endpoint'")}
    return actuator - database, database - actuator


def main(run, db_path):
    if not Path(db_path).exists():
        sys.exit(f"{db_path} does not exist: build it with loader.load_static first")
    con = connect(db_path)
    with con:
        skipped = load_run(con, run)
    run_id = Path(run).name

    print(f"Loaded {run} into {db_path}")
    rows, requests = con.execute(
        "SELECT COUNT(*), SUM(num_requests) FROM endpoint_load WHERE run_id = ?", (run_id,)).fetchone()
    print(f"    endpoint_load: {rows} rows, {requests} requests")
    for caller, callee, n, fanout in con.execute(
            "SELECT caller_endpoint, callee_endpoint, calls, fanout FROM endpoint_call WHERE run_id = ? "
            "ORDER BY 1, 2", (run_id,)):
        print(f"    endpoint_call: {caller} -> {callee}: {n} calls, {fanout:.2f} per request")
    for reason, n in sorted(skipped.items()):
        print(f"    not counted, {reason}: {n}")
    unexercised = [name for name, in con.execute(
        "SELECT name FROM node WHERE node_type = 'endpoint' AND node_id NOT IN "
        "(SELECT endpoint FROM endpoint_load WHERE run_id = ?) AND node_id NOT IN "
        "(SELECT callee_endpoint FROM endpoint_call WHERE run_id = ?)", (run_id, run_id))]
    print(f"    endpoints with no requests and no calls: {len(unexercised)} {unexercised if unexercised else ''}")
    covered, classes = con.execute(
        "SELECT (SELECT COUNT(DISTINCT r.node_id) FROM endpoint_reach r JOIN endpoint_load l "
        "ON l.endpoint = r.endpoint AND l.run_id = ? WHERE r.unit_level = 'class'), "
        "(SELECT COUNT(*) FROM node WHERE node_type IN ('class', 'entity'))", (run_id,)).fetchone()
    print(f"    classes reached by exercised endpoints (COV): {covered} of {classes}")
    if not list(Path(run).glob("*.mappings.json")):
        print("    Actuator cross-check: no mappings captured for this run")
    else:
        actuator_only, database_only = check_mappings(con, run)
        print(f"    Actuator cross-check: {len(actuator_only)} only in Actuator, {len(database_only)} only in the database")
        for item in sorted(actuator_only | database_only):
            print(f"        {item}")
    con.close()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])