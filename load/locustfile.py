"""Load scenario for the starting system: one data-collection run (step 4).

All 16 endpoints, weighted about 70 % reads and 30 % writes (design: owner search, owner
detail and the vet list carry the reads; new owners and new visits the writes). The load
profile shapes C2, so it is fixed before the run (DECISIONS 12).

Run from the repository root, with both services and the database up:
    locust -f load/locustfile.py --headless -u 10 -r 2 -t 10m --host http://localhost:8080 --csv <run folder>/locust
"""
import random
import uuid

from locust import HttpUser, between, task

VETS_URL = "http://localhost:8083"   # the vets service; clinic-core is the --host

# Sample data loaded by the database container (db/mysql/data.sql).
OWNERS = {   # id -> (firstName, lastName, address, city, telephone)
    1: ("George", "Franklin", "110 W. Liberty St.", "Madison", "6085551023"),
    2: ("Betty", "Davis", "638 Cardinal Ave.", "Sun Prairie", "6085551749"),
    3: ("Eduardo", "Rodriquez", "2693 Commerce St.", "McFarland", "6085558763"),
    4: ("Harold", "Davis", "563 Friendly St.", "Windsor", "6085553198"),
    5: ("Peter", "McTavish", "2387 S. Fair Way", "Madison", "6085552765"),
    6: ("Jean", "Coleman", "105 N. Lake St.", "Monona", "6085552654"),
    7: ("Jeff", "Black", "1450 Oak Blvd.", "Monona", "6085555387"),
    8: ("Maria", "Escobito", "345 Maple St.", "Madison", "6085557683"),
    9: ("David", "Schroeder", "2749 Blackhawk Trail", "Madison", "6085559435"),
    10: ("Carlos", "Estaban", "2335 Independence La.", "Waunakee", "6085555487"),
}
PETS = {   # id -> (owner id, name, birthDate, type)
    1: (1, "Leo", "2000-09-07", "cat"),         2: (2, "Basil", "2002-08-06", "hamster"),
    3: (3, "Rosy", "2001-04-17", "dog"),        4: (3, "Jewel", "2000-03-07", "dog"),
    5: (4, "Iggy", "2000-11-30", "lizard"),     6: (5, "George", "2000-01-20", "snake"),
    7: (6, "Samantha", "1995-09-04", "cat"),    8: (6, "Max", "1995-09-04", "cat"),
    9: (7, "Lucky", "1999-08-06", "bird"),      10: (8, "Mulligan", "1997-02-24", "dog"),
    11: (9, "Freddy", "2000-03-09", "bird"),    12: (10, "Lucky", "2000-06-24", "dog"),
    13: (10, "Sly", "2002-06-08", "cat"),
}
VET_IDS = range(1, 7)
TYPES = ("cat", "dog", "lizard", "snake", "bird", "hamster")

random.seed(42)


def owner_form(owner_id):
    first, last, address, city, telephone = OWNERS[owner_id]
    return {"firstName": first, "lastName": last, "address": address, "city": city, "telephone": telephone}


class ClinicUser(HttpUser):
    wait_time = between(1, 3)

    def expect(self, method, path, name, status, **kwargs):
        """Send one request without following redirects; a success is the expected status."""
        with self.client.request(method, path, name=name, allow_redirects=False,
                                 catch_response=True, **kwargs) as response:
            if response.status_code != status:
                response.failure(f"expected {status}, got {response.status_code}")
            else:
                response.success()

    # ---------------------------------------------------------------- reads (70)

    @task(5)
    def welcome(self):
        self.expect("GET", "/", "GET /", 200)

    @task(4)
    def find_form(self):
        self.expect("GET", "/owners/find", "GET /owners/find", 200)

    @task(20)
    def owner_list(self):   # modification B: one visits query per listed owner
        self.expect("GET", f"/owners?lastName=&page={random.randint(1, 2)}", "GET /owners", 200)

    @task(20)
    def owner_detail(self):
        self.expect("GET", f"/owners/{random.choice(list(OWNERS))}", "GET /owners/{ownerId}", 200)

    @task(10)
    def vet_list(self):
        self.expect("GET", f"{VETS_URL}/vets", "GET /vets", 200)

    @task(2)
    def new_owner_form(self):
        self.expect("GET", "/owners/new", "GET /owners/new", 200)

    @task(2)
    def edit_owner_form(self):
        self.expect("GET", f"/owners/{random.choice(list(OWNERS))}/edit", "GET /owners/{ownerId}/edit", 200)

    @task(2)
    def new_pet_form(self):
        self.expect("GET", f"/owners/{random.choice(list(OWNERS))}/pets/new",
                    "GET /owners/{ownerId}/pets/new", 200)

    @task(2)
    def edit_pet_form(self):
        pet_id = random.choice(list(PETS))
        self.expect("GET", f"/owners/{PETS[pet_id][0]}/pets/{pet_id}/edit",
                    "GET /owners/{ownerId}/pets/{petId}/edit", 200)

    @task(2)
    def new_visit_form(self):
        pet_id = random.choice(list(PETS))
        self.expect("GET", f"/owners/{PETS[pet_id][0]}/pets/{pet_id}/visits/new",
                    "GET /owners/{ownerId}/pets/{petId}/visits/new", 200)

    @task(1)
    def crash(self):   # the error-page demo: a 500 is the expected answer
        self.expect("GET", "/oups", "GET /oups", 500)

    # ---------------------------------------------------------------- writes (30)

    @task(6)
    def new_owner(self):
        form = owner_form(random.choice(list(OWNERS)))
        form["lastName"] = "Load" + uuid.uuid4().hex[:8]
        self.expect("POST", "/owners/new", "POST /owners/new", 302, data=form)

    @task(4)
    def edit_owner(self):   # resubmits the owner's own details, so the sample data stays as it is
        owner_id = random.choice(list(OWNERS))
        self.expect("POST", f"/owners/{owner_id}/edit", "POST /owners/{ownerId}/edit", 302,
                    data=owner_form(owner_id))

    @task(6)
    def new_pet(self):
        owner_id = random.choice(list(OWNERS))
        form = {"name": "Pet" + uuid.uuid4().hex[:8], "birthDate": "2020-01-01", "type": random.choice(TYPES)}
        self.expect("POST", f"/owners/{owner_id}/pets/new", "POST /owners/{ownerId}/pets/new", 302, data=form)

    @task(4)
    def edit_pet(self):   # resubmits the pet's own details
        pet_id = random.choice(list(PETS))
        owner_id, name, birth_date, pet_type = PETS[pet_id]
        form = {"id": pet_id, "name": name, "birthDate": birth_date, "type": pet_type}
        self.expect("POST", f"/owners/{owner_id}/pets/{pet_id}/edit",
                    "POST /owners/{ownerId}/pets/{petId}/edit", 302, data=form)

    @task(10)
    def new_visit(self):   # modification A: every visit names its vet
        pet_id = random.choice(list(PETS))
        form = {"date": "2026-10-01", "description": "load test", "vet.id": random.choice(VET_IDS)}
        self.expect("POST", f"/owners/{PETS[pet_id][0]}/pets/{pet_id}/visits/new",
                    "POST /owners/{ownerId}/pets/{petId}/visits/new", 302, data=form)
        