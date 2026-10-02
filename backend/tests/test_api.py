from datetime import timedelta

from .conftest import accra


def test_lookup_by_phone_or_caregiver_or_nhis(client, world):
    for q in ("0245550142", "+233245550142", "0123456789", "Mensah"):
        res = client.get("/api/riders/lookup", params={"q": q})
        assert res.status_code == 200 and res.json()[0]["nhis_number"] == "0123456789", q


def test_book_confirm_and_queue_views(client, world):
    rider = world["rider"]
    pickup = accra(2, 10)
    body = {
        "rider_id": str(rider.id),
        "pickup": {"address": "Kanda", "lat": rider.home_lat, "lng": rider.home_lng},
        "dropoff": {"address": "Korle Bu", "lat": 5.5363, "lng": -0.2276},
        "pickup_at": pickup.isoformat(),
        "return_pickup_at": (pickup + timedelta(hours=3)).isoformat(),
        "mobility_options": ["wheelchair"],
        "companion_name": "Kofi Mensah",
    }
    agent = {"X-Dev-User": "agent@test"}
    res = client.post("/api/rides", json=body, headers=agent)
    assert res.status_code == 201, res.text
    rides = res.json()["rides"]
    assert len(rides) == 2
    assert {r["id"] for r in client.get("/api/rides", params={"view": "pending"}).json()} == {r["id"] for r in rides}

    # Booking agents can't confirm; dispatch-capable roles can.
    assert client.post(f"/api/rides/{rides[0]['id']}/confirm", headers=agent).status_code == 403
    res = client.post(f"/api/rides/{rides[0]['id']}/confirm")
    assert res.status_code == 200 and len(res.json()["codes"]) == 2
    assert len(client.get("/api/rides", params={"view": "confirmed"}).json()) == 2

    detail = client.get(f"/api/rides/{rides[0]['id']}").json()
    assert detail["other_legs"][0]["ref"].endswith("-2")
    assert [e["to_status"] for e in detail["events"] if e["kind"] == "status"] == ["requested", "confirmed"]

    eligible = client.get(f"/api/rides/{rides[0]['id']}/eligible-drivers").json()
    assert eligible[0]["problems"] == [] and eligible[0]["driver"]["first_name"] == "Kofi"
    res = client.post(f"/api/rides/{rides[0]['id']}/assign", json={"driver_id": eligible[0]["driver"]["id"]})
    assert res.status_code == 200 and res.json()["status"] == "claimed"


def test_booking_rule_errors_are_readable(client, world):
    rider = world["rider"]
    body = {
        "rider_id": str(rider.id),
        "pickup": {"address": "Kanda", "lat": rider.home_lat, "lng": rider.home_lng},
        "dropoff": {"address": "Korle Bu", "lat": 5.5363, "lng": -0.2276},
        "pickup_at": accra(0, 0).isoformat(),
    }
    res = client.post("/api/rides", json=body)
    assert res.status_code == 422
    assert res.json()["detail"]["problems"]


def test_summary(client, world):
    res = client.get("/api/dashboard/summary")
    assert res.status_code == 200 and res.json()["drivers_on_shift"] == 2
