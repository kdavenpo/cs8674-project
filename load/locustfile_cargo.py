"""Load scenario for Cargo Tracking's starting system (cargo-core + pathfinder): one data-collection run.

All 12 of cargo-core's endpoints, weighted 70 reads to 30 writes as in the pilot (DECISIONS 12 and 54).
Each user books its own cargos, routes them with a candidate pathfinder offers on the select-itinerary
page (the only request that calls pathfinder), and reports handling events along the route; reads
also use the sample cargos. Pathfinder's GET /paths is never called from here: cargo calls it, and
the access logs tell those calls apart by their request ID (DECISIONS 37).

Run from the repository root, with both services up (profile `subject`):
    locust -f load/locustfile_cargo.py --headless -u 10 -r 2 -t 10m --host http://localhost:8080 --csv <run folder>/locust
"""
import random
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlparse

from locust import HttpUser, between, task

BASE = "/dddsample"   # cargo-core's context path

# Sample data (SampleDataGenerator, SampleLocations): two cargos with handling history, 13 locations.
SAMPLE_CARGOS = ("ABC123", "JKL567")
LOCATIONS = ("CNHKG", "AUMEL", "SESTO", "FIHEL", "USCHI", "JNTKO", "DEHAM",
             "CNSHA", "NLRTM", "SEGOT", "CNHGH", "USNYC", "USDAL")
# Events the sample cargo ABC123 could see again, for a handling report when a user has no routed cargo.
SAMPLE_EVENTS = (("CUSTOMS", "USNYC", None), ("UNLOAD", "USNYC", "V100"), ("LOAD", "CNHKG", "V100"))

random.seed(42)


class Forms(HTMLParser):
    """The hidden fields of each <form> on a page: [[(name, value), ...], ...]."""
    def __init__(self):
        super().__init__()
        self.forms = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.forms.append([])
        elif tag == "input" and attrs.get("type") == "hidden" and self.forms:
            self.forms[-1].append((attrs.get("name"), attrs.get("value") or ""))


def route_candidates(html):
    """Each route candidate's form fields: the trackingId and legs[i].voyageNumber, fromUnLocode, ..."""
    parser = Forms()
    parser.feed(html)
    return [form for form in parser.forms if any(name.startswith("legs[") for name, _ in form)]


def handling_events(form):
    """The events a routed cargo sees along its route: received at the origin, loaded and unloaded
    on each leg's voyage, claimed at the destination."""
    fields = dict(form)
    legs = sorted({int(name[5:name.index("]")]) for name, _ in form if name.startswith("legs[")})
    events = [("RECEIVE", fields["legs[0].fromUnLocode"], None)]
    for i in legs:
        voyage = fields[f"legs[{i}].voyageNumber"]
        events += [("LOAD", fields[f"legs[{i}].fromUnLocode"], voyage),
                   ("UNLOAD", fields[f"legs[{i}].toUnLocode"], voyage)]
    return events + [("CLAIM", fields[f"legs[{legs[-1]}].toUnLocode"], None)]


class CargoUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        self.unrouted = []     # cargos booked (or sent to a new destination) and not yet routed
        self.candidates = {}   # tracking ID -> route candidates from its select-itinerary page
        self.events = {}       # tracking ID -> handling events still to report along its route
        self.origins = {}      # every cargo this user booked -> its origin
        self.book()

    def expect(self, method, path, name, status, **kwargs):
        """Send one request without following redirects; a success is the expected status."""
        with self.client.request(method, BASE + path, name=name, allow_redirects=False,
                                 catch_response=True, **kwargs) as response:
            if response.status_code != status:
                response.failure(f"expected {status}, got {response.status_code}")
            else:
                response.success()
            return response

    def any_cargo(self):
        return random.choice(SAMPLE_CARGOS + tuple(self.origins))

    def own_cargo(self):
        """One of this user's cargos, unrouted if it has one (a sample cargo only if its booking failed)."""
        return random.choice(self.unrouted or list(self.origins) or [SAMPLE_CARGOS[0]])

    # ---------------------------------------------------------------- reads (70)

    @task(15)
    def track(self):
        self.expect("POST", "/track", "POST /track", 200, data={"trackingId": self.any_cargo()})

    @task(15)
    def track_api(self):
        self.expect("GET", f"/api/track/{self.any_cargo()}", "GET /api/track/{trackingId}", 200)

    @task(10)
    def show(self):
        self.expect("GET", f"/admin/show?trackingId={self.any_cargo()}", "GET /admin/show", 200)

    @task(8)
    def cargo_list(self):
        self.expect("GET", "/admin/list", "GET /admin/list", 200)

    @task(8)
    def select_itinerary(self):   # cargo asks pathfinder for routes (GET /paths)
        tracking_id = self.own_cargo()
        response = self.expect("GET", f"/admin/selectItinerary?trackingId={tracking_id}",
                               "GET /admin/selectItinerary", 200)
        if response.status_code == 200 and tracking_id in self.unrouted:
            self.candidates[tracking_id] = route_candidates(response.text)

    @task(5)
    def track_form(self):
        self.expect("GET", "/track", "GET /track", 200)

    @task(3)
    def registration_form(self):
        self.expect("GET", "/admin/registration", "GET /admin/registration", 200)

    @task(3)
    def pick_new_destination_form(self):
        self.expect("GET", f"/admin/pickNewDestination?trackingId={self.own_cargo()}",
                    "GET /admin/pickNewDestination", 200)

    # ---------------------------------------------------------------- writes (30)

    @task(15)
    def handling_report(self):
        routed = [t for t, events in self.events.items() if events]
        if routed:
            tracking_id = random.choice(routed)
            event_type, location, voyage = self.events[tracking_id].pop(0)
        else:
            tracking_id = SAMPLE_CARGOS[0]
            event_type, location, voyage = random.choice(SAMPLE_EVENTS)
        report = {"completionTime": datetime.now().replace(microsecond=0).isoformat(),
                  "trackingIds": [tracking_id], "type": event_type, "unLocode": location,
                  "voyageNumber": voyage}
        self.expect("POST", "/handlingReport", "POST /handlingReport", 201, json=report)

    @task(6)
    def book(self):
        origin, destination = random.sample(LOCATIONS, 2)
        deadline = (date.today() + timedelta(days=60)).strftime("%d/%m/%Y")   # after any route pathfinder offers
        response = self.expect("POST", "/admin/register", "POST /admin/register", 302,
                               data={"originUnlocode": origin, "destinationUnlocode": destination,
                                     "arrivalDeadline": deadline})
        if response.status_code == 302:   # redirected to show?trackingId=...
            tracking_id = parse_qs(urlparse(response.headers["Location"]).query)["trackingId"][0]
            self.origins[tracking_id] = origin
            self.unrouted.append(tracking_id)

    @task(6)
    def assign_itinerary(self):
        tracking_id = next((t for t in self.unrouted if self.candidates.get(t)), None)
        if tracking_id is None:   # no candidates yet: ask for them first, as a user would
            self.select_itinerary()
            tracking_id = next((t for t in self.unrouted if self.candidates.get(t)), None)
            if tracking_id is None:
                return
        form = random.choice(self.candidates.pop(tracking_id))
        response = self.expect("POST", "/admin/assignItinerary", "POST /admin/assignItinerary", 302, data=form)
        if response.status_code == 302:
            self.unrouted.remove(tracking_id)
            self.events[tracking_id] = handling_events(form)

    @task(3)
    def change_destination(self):   # the route no longer fits: the cargo needs routing again
        if not self.origins:
            return
        tracking_id = random.choice(list(self.origins))
        destination = random.choice([l for l in LOCATIONS if l != self.origins[tracking_id]])
        response = self.expect("POST", "/admin/changeDestination", "POST /admin/changeDestination", 302,
                               data={"trackingId": tracking_id, "unlocode": destination})
        if response.status_code == 302 and tracking_id not in self.unrouted:
            self.unrouted.append(tracking_id)
            self.events.pop(tracking_id, None)
            self.candidates.pop(tracking_id, None)
