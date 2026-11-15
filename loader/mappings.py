"""
Spring MVC request mappings: the HTTP method and path each handler method answers (DECISIONS 50).

A handler's path is its class's @RequestMapping path (if any) followed by its own; each annotation
may list several paths (value or path) and, for @RequestMapping, several methods. A
@RequestMapping with no method answers every HTTP method; its endpoint is named "ANY <path>",
and the dynamic loader counts requests of any method to it.
"""
import re

MAPPING = re.compile(r"^(Get|Post|Put|Delete|Patch|Request)Mapping$")
VERB = re.compile(r"RequestMethod;\.(\w+)")
QUOTED = re.compile(r'"([^"]*)"')
ANY = "ANY"


def simple(annotation):
    return annotation["type"].rsplit(".", 1)[-1]


def mapped_paths(annotation):
    """The paths a mapping annotation names (value or path); none means the empty path."""
    found = [p for line in annotation["values"].splitlines()
             if line.startswith(("value=", "path=")) for p in QUOTED.findall(line)]
    return found or [""]


def join(*parts):
    """One path from a class prefix and a method path: /admin + list -> /admin/list."""
    return "/" + "/".join(s for p in parts for s in p.split("/") if s)


def handlers(classes):
    """[(HTTP method or ANY, path, handler method id)] for every mapped method of these classes."""
    found = []
    for c in classes.values():
        prefixes = [p for a in c["annotations"] if simple(a) == "RequestMapping" for p in mapped_paths(a)] or [""]
        for m in c["methods"]:
            for a in m["annotations"]:
                kind = MAPPING.match(simple(a))
                if not kind:
                    continue
                verbs = VERB.findall(a["values"]) or [ANY] if kind.group(1) == "Request" else [kind.group(1).upper()]
                found += [(v, join(prefix, path), m["id"]) for v in verbs for prefix in prefixes for path in mapped_paths(a)]
    return sorted(set(found))


def template_fits(template, path):
    """True if a request path, or a client's path template, fits an endpoint template:
    /fee/{id} fits /fee/42 and /fee/{feeId}."""
    t, p = template.strip("/").split("/"), path.strip("/").split("/")
    return len(t) == len(p) and all(a.startswith("{") or a == b for a, b in zip(t, p))
