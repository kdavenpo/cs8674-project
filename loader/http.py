"""
HTTP calls from one service to another, in any Spring project (DECISIONS 51).

A client call is found from a table of HTTP client libraries: RestTemplate (the URL is the first
argument; the method follows from the method's name, or from an HttpMethod argument), RestClient
and WebClient (get(), post()... then uri("/path") or a URI builder's path("/path"), lambdas
included), and Feign clients (an @FeignClient interface whose methods carry Spring mappings). Its
path (the URL without scheme, host, port or query) is matched to an endpoint's template, of
another service first. Each match is a calls edge from the calling method to the endpoint's
handler, measure "via_http": the request waits for it, so it counts as a remote call when the two
ends are in different services. Calls whose path cannot be read or matched are reported.
"""
import re
from collections import Counter, defaultdict

from loader.mappings import ANY, handlers, join, mapped_paths, simple, template_fits, MAPPING, VERB

REST_TEMPLATE = "org.springframework.web.client.RestTemplate"
TEMPLATE_VERBS = {"getForObject": "GET", "getForEntity": "GET", "postForObject": "POST", "postForEntity": "POST",
                  "postForLocation": "POST", "put": "PUT", "delete": "DELETE", "patchForObject": "PATCH",
                  "exchange": None, "execute": None}          # None: an HttpMethod argument says
FLUENT = ("org.springframework.web.client.RestClient", "org.springframework.web.reactive.function.client.WebClient")
FLUENT_VERBS = {"get": "GET", "post": "POST", "put": "PUT", "delete": "DELETE", "patch": "PATCH", "head": "HEAD"}
FEIGN = "org.springframework.cloud.openfeign.FeignClient"
HTTP_METHOD = "org.springframework.http.HttpMethod"
URL = re.compile(r"^(?:[a-z]+://[^/]*)?([^?#]*)")         # drop scheme and host, query and fragment

EDGE = ("INSERT INTO edge_fact (src_node, dst_node, edge_type, signal, unit_level, measure, value, provenance) "
        "VALUES (?, ?, 'calls', 'static', 'method', 'via_http', ?, ?)")


def args_of(call):
    return call[4] if len(call) > 4 else None


def const(source):
    return source[1] if source and source[0] == "const" else None


def verb_of(source):
    """HttpMethod.GET, as an argument."""
    return source[2] if source and source[0] == "field" and source[1] == HTTP_METHOD else None


def requests(m, feign):
    """The HTTP requests one method makes: [(HTTP method or None, path or None, what)]."""
    found, current = [], None
    for call in m["calls"]:
        owner, name, args = call[0], call[1], args_of(call) or []
        if owner == REST_TEMPLATE and name in TEMPLATE_VERBS:
            verb = TEMPLATE_VERBS[name] or (verb_of(args[1]) if len(args) > 1 else None)
            found.append([verb, const(args[0]) if args else None, f"RestTemplate.{name}"])
        elif owner in FLUENT and name in FLUENT_VERBS:            # restClient.get() starts a request
            current = [FLUENT_VERBS[name], None, f"{owner.rsplit('.', 1)[-1]}.{name}"]
            found.append(current)
        elif owner in FLUENT and name == "method" and args:       # restClient.method(HttpMethod.GET)
            current = [verb_of(args[0]), None, f"{owner.rsplit('.', 1)[-1]}.method"]
            found.append(current)
        elif owner.startswith(FLUENT) and name == "uri" and args and const(args[0]) and current:
            current[1] = const(args[0])
        elif owner.endswith("UriBuilder") and name == "path" and args and const(args[0]) and current:
            current[1] = (current[1] or "") + const(args[0])
        elif (owner, name) in feign:
            found.append([*feign[owner, name], f"Feign {owner.rsplit('.', 1)[-1]}.{name}"])
    return found


def feign_requests(facts):
    """{(Feign interface, method name): (HTTP method or None, path)} from its mappings."""
    found = {}
    for c in facts:
        client = next((a for a in c["annotations"] if a["type"] == FEIGN), None)
        if not client:
            continue
        prefixes = [p for line in client["values"].splitlines() if line.startswith("path=")
                    for p in re.findall(r'"([^"]*)"', line)] or [""]
        prefixes = [join(p, q) for p in prefixes
                    for q in [q for a in c["annotations"] if simple(a) == "RequestMapping" for q in mapped_paths(a)] or [""]]
        for m in c["methods"]:
            for a in m["annotations"]:
                kind = MAPPING.match(simple(a))
                if kind:
                    verb = (VERB.findall(a["values"]) or [None])[0] if kind.group(1) == "Request" else kind.group(1).upper()
                    found[c["name"], m["name"]] = (verb, join(prefixes[0], mapped_paths(a)[0]))
    return found


def load_http(con, facts, classes):
    """Add a via_http calls edge for each client request matched to an endpoint; return the report."""
    nodes = {n for n, in con.execute("SELECT node_id FROM node WHERE node_type = 'method'")}
    service = {c["name"]: c["service"] for c in facts}
    endpoints = handlers(classes)
    feign = feign_requests(facts)
    edges, report, paths_of = Counter(), Counter(), defaultdict(set)
    for c in facts:
        for m in c["methods"]:
            for verb, url, what in requests(m, feign):
                if url is None:
                    report[f"HTTP call with no path read: {c['name'].rsplit('.', 1)[-1]}.{m['name']} ({what})"] += 1
                    continue
                path = URL.match(url).group(1) or "/"
                fits = [(v, p, h) for v, p, h in endpoints
                        if template_fits(p, path) and (verb is None or v in (verb, ANY))]
                elsewhere = [e for e in fits if service[e[2].split("::")[0]] != c["service"]]
                fits = elsewhere or fits
                if not fits or m["id"] not in nodes:
                    report[f"HTTP call not matched to an endpoint: {c['name'].rsplit('.', 1)[-1]}.{m['name']} "
                           f"({verb or '?'} {path})"] += 1
                for v, p, handler in fits:
                    if m["id"] in nodes:
                        edges[m["id"], handler] += 1
                        paths_of[m["id"], handler].add(f"{v} {p}")
                if len({service[h.split('::')[0]] for _, _, h in fits}) > 1:
                    report[f"HTTP call matches endpoints in several services: {path}"] += 1
    con.executemany(EDGE, [(src, dst, n, "HTTP " + ", ".join(sorted(paths_of[src, dst])))
                           for (src, dst), n in sorted(edges.items())])
    return report
