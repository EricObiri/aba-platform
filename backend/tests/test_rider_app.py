"""Rider app: phone sign-in, booking, demo auto-dispatch, and NHIS verification."""
from app.models import LocationPoint, LocationSource, Ride, Rider, RiderStatus
from app.services import rides as svc
from app.services.settings import set_setting

from .conftest import accra


def sign_in(client, phone="024 555 0142") -> dict:
    start = client.post("/api/rider/auth/start", json={"phone": phone})
    assert start.status_code == 200, start.text
    code = start.json()["demo_code"]
    out = client.post("/api/rider/auth/verify", json={"phone": phone, "code": code})
    assert out.status_code == 200, out.text
    return {"Authorization": f"Bearer {out.json()['token']}"}


def place(world, db, driver, lat, lng):
    db.add(LocationPoint(source=LocationSource.simulator, vehicle_id=driver.vehicle_id, driver_id=driver.id,
                         recorded_at=svc.utcnow(), lat=lat, lng=lng, speed_kmh=0))
    db.commit()


def test_unknown_number_is_told_to_call(client, world):
    r = client.post("/api/rider/auth/start", json={"phone": "0209999999"})
    assert r.status_code == 404
    assert "Call" in r.json()["detail"]


def test_wrong_code_then_lockout(client, world):
    client.post("/api/rider/auth/start", json={"phone": "0245550142"})
    for _ in range(5):
        assert client.post("/api/rider/auth/verify", json={"phone": "0245550142", "code": "000000"}).status_code in (400,)
    assert client.post("/api/rider/auth/verify", json={"phone": "0245550142", "code": "000000"}).status_code == 429


def test_me_lists_riders_for_phone_in_any_format(client, world):
    h = sign_in(client, "+233 24 555 0142")
    me = client.get("/api/rider/me", headers=h).json()
    assert [r["first_name"] for r in me["riders"]] == ["Ama"]
    assert me["riders"][0]["is_self"] is True
    assert client.get("/api/rider/me").status_code == 401


def test_scheduled_request_waits_for_staff_when_demo_off(client, world):
    h = sign_in(client)
    rider = world["rider"]
    body = {"rider_id": str(rider.id), "pickup": {"address": "Home", "lat": 5.5843, "lng": -0.1937},
            "dropoff": {"address": "Korle Bu", "lat": 5.5363, "lng": -0.2276},
            "when": accra(2, 10).isoformat(), "mobility_options": ["wheelchair"]}
    r = client.post("/api/rider/rides", json=body, headers=h)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["rides"][0]["status"] == "requested" and out["codes"] == {}
    # "Now" isn't allowed outside the demo
    body["when"] = "now"
    assert client.post("/api/rider/rides", json=body, headers=h).status_code == 422


def test_demo_now_ride_goes_to_nearest_capable_driver(client, world, db):
    set_setting(db, "demo_auto_dispatch", True)
    db.commit()
    # The car is closer, but only the van can take a wheelchair.
    place(world, db, world["car_driver"], 5.585, -0.194)
    place(world, db, world["van_driver"], 5.60, -0.21)
    h = sign_in(client)
    body = {"rider_id": str(world["rider"].id), "pickup": {"address": "Home", "lat": 5.5843, "lng": -0.1937},
            "dropoff": {"address": "Korle Bu", "lat": 5.5363, "lng": -0.2276},
            "when": "now", "mobility_options": ["wheelchair"]}
    r = client.post("/api/rider/rides", json=body, headers=h)
    assert r.status_code == 201, r.text
    out = r.json()
    ride = out["rides"][0]
    assert ride["status"] == "en_route"
    assert ride["driver"]["first_name"] == "Kofi"
    assert ride["eta_min"] and ride["vehicle_lat"]
    assert len(out["codes"][ride["ref"]]) == 6
    # The rider can follow it, and the ride is marked as booked in the app
    assert client.get(f"/api/rider/rides/{ride['id']}", headers=h).json()["status"] == "en_route"
    assert db.get(Ride, ride["id"]).booked_via == "rider_app"


def test_other_phones_cannot_see_the_ride(client, world, db):
    h = sign_in(client)
    body = {"rider_id": str(world["rider"].id), "pickup": {"address": "Home", "lat": 5.58, "lng": -0.19},
            "dropoff": {"address": "Ridge", "lat": 5.56, "lng": -0.20}, "when": accra(2, 11).isoformat()}
    ride_id = client.post("/api/rider/rides", json=body, headers=h).json()["rides"][0]["id"]
    other = Rider(region_id=world["region"].id, nhis_number="999", phone="0275550000", first_name="Esi",
                  last_name="Other", home_address="x", home_lat=5.6, home_lng=-0.2)
    db.add(other)
    db.commit()
    h2 = sign_in(client, "0275550000")
    assert client.get(f"/api/rider/rides/{ride_id}", headers=h2).status_code == 404
    assert client.post("/api/rider/rides", json={**body, "rider_id": str(world["rider"].id)}, headers=h2).status_code == 404


def test_rider_can_cancel_free_before_cutoff(client, world):
    h = sign_in(client)
    body = {"rider_id": str(world["rider"].id), "pickup": {"address": "Home", "lat": 5.58, "lng": -0.19},
            "dropoff": {"address": "Ridge", "lat": 5.56, "lng": -0.20}, "when": accra(3, 11).isoformat()}
    ride_id = client.post("/api/rider/rides", json=body, headers=h).json()["rides"][0]["id"]
    r = client.post(f"/api/rider/rides/{ride_id}/cancel", json={}, headers=h)
    assert r.status_code == 200 and r.json()[0]["status"] == "cancelled"


def test_staff_verify_nhis_activates_waiting_rider(client, world, db):
    rider = db.get(Rider, world["rider"].id)
    rider.status = RiderStatus.awaiting_verification
    db.commit()
    r = client.post(f"/api/riders/{rider.id}/verify-nhis", headers={"X-Dev-User": "admin@test"})
    assert r.status_code == 200
    assert r.json()["status"] == "active" and r.json()["nhis_verified_at"]
    r = client.post(f"/api/riders/{rider.id}/verify-nhis?verified=false", headers={"X-Dev-User": "admin@test"})
    assert r.json()["nhis_verified_at"] is None
