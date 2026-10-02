from datetime import timedelta

import pytest

from app.models import RideStatus
from app.services import rides as svc
from app.services.settings import DEFAULTS

from .conftest import accra

S = RideStatus


def actor(user):
    return svc.Actor("staff", user.id, user.name)


def book(db, world, *, ret=True, options=("wheelchair",), companion=None, pickup=None, now=None):
    rider = world["rider"]
    pickup = pickup or accra(2, 10)
    leg = svc.LegInput(rider.home_address, rider.home_lat, rider.home_lng, "Korle Bu", 5.5363, -0.2276, pickup)
    rides = svc.create_booking(db, actor(world["agent"]), rider, leg,
                               return_pickup_at=pickup + timedelta(hours=3) if ret else None,
                               mobility_options=list(options), companion_name=companion, now=now)
    db.commit()
    return rides


def test_booking_creates_outbound_and_return_legs(db, world):
    out, ret = book(db, world)
    assert out.booking_ref == ret.booking_ref
    assert (out.ref, ret.ref) == (f"{out.booking_ref}-1", f"{out.booking_ref}-2")
    assert ret.pickup_address == out.dropoff_address and ret.dropoff_address == out.pickup_address
    assert out.status == ret.status == S.requested
    assert out.fare and out.fare_breakdown["surcharges"] == {"wheelchair": 4000}


def test_booking_rejects_rule_breaks(db, world):
    with pytest.raises(svc.RideError) as e:
        book(db, world, pickup=accra(1, 7))
    assert any("between 09:00 and 23:00" in p for p in e.value.problems)


def test_confirm_posts_both_legs_and_texts_codes(db, world):
    out, ret = book(db, world)
    codes = svc.confirm_booking(db, out, actor(world["admin"]))
    db.commit()
    assert set(codes) == {out.ref, ret.ref}
    assert out.status == ret.status == S.confirmed
    assert out.pickup_code_hash and codes[out.ref] not in out.pickup_code_hash
    sms = [m for m in out.messages if m.channel.value == "sms"]
    assert sms and codes[out.ref] in sms[-1].body and codes[ret.ref] in sms[-1].body


def test_needs_info_round_trip(db, world):
    out, ret = book(db, world)
    svc.request_info(db, out, actor(world["agent"]), "How much does Ama weigh?")
    assert out.status == ret.status == S.needs_info
    svc.mark_info_received(db, out, actor(world["agent"]))
    assert out.status == ret.status == S.requested


def test_first_claim_wins_and_capability_is_checked(db, world):
    (out,) = book(db, world, ret=False)
    svc.confirm_booking(db, out, actor(world["admin"]))
    db.commit()
    with pytest.raises(svc.RideError) as e:
        svc.claim(db, out, world["car_driver"], svc.Actor("driver", world["car_driver"].id, "Yaw"))
    assert any("can't carry" in p for p in e.value.problems)
    svc.claim(db, out, world["van_driver"], svc.Actor("driver", world["van_driver"].id, "Kofi"))
    db.commit()
    assert out.status == S.claimed and out.driver_id == world["van_driver"].id
    with pytest.raises(svc.RideError, match="claimed this ride first"):
        svc.claim(db, out, world["van_driver"], svc.Actor("driver", world["van_driver"].id, "Kofi"))


def test_driver_cannot_hold_overlapping_rides(db, world):
    (a,) = book(db, world, ret=False, pickup=accra(2, 10))
    (b,) = book(db, world, ret=False, pickup=accra(2, 10, 20))
    for r in (a, b):
        svc.confirm_booking(db, r, actor(world["admin"]))
    drv = world["van_driver"]
    svc.claim(db, a, drv, svc.Actor("driver", drv.id, "Kofi"))
    with pytest.raises(svc.RideError) as e:
        svc.claim(db, b, drv, svc.Actor("driver", drv.id, "Kofi"))
    assert any("overlapping" in p for p in e.value.problems)


def test_pickup_code_gates_the_trip(db, world):
    (out,) = book(db, world, ret=False)
    codes = svc.confirm_booking(db, out, actor(world["admin"]))
    drv = world["van_driver"]
    as_drv = svc.Actor("driver", drv.id, "Kofi")
    svc.claim(db, out, drv, as_drv)
    with pytest.raises(svc.RideError, match="Mark arrival"):
        svc.verify_pickup_code(db, out, as_drv, codes[out.ref])
    svc.start_trip_to_pickup(out, as_drv)
    svc.mark_arrived(out, as_drv)
    wrong = "000000" if codes[out.ref] != "000000" else "111111"
    assert svc.verify_pickup_code(db, out, as_drv, wrong) is False
    assert out.status == S.arrived and out.pickup_code_attempts == 1
    assert svc.verify_pickup_code(db, out, as_drv, codes[out.ref]) is True
    assert out.status == S.onboard
    svc.complete(out, as_drv)
    assert out.status == S.completed and out.billable
    kinds = [(e.kind, e.to_status) for e in out.events]
    assert ("code_failed", None) in kinds and ("status", "completed") in kinds


def test_late_cancellation_is_billable(db, world):
    pickup = accra(1, 12)
    (out,) = book(db, world, ret=False, pickup=pickup, now=pickup - timedelta(days=2))
    svc.confirm_booking(db, out, actor(world["admin"]), now=pickup - timedelta(days=1))
    (changed,) = svc.cancel(db, out, actor(world["agent"]), "Rider unwell", now=pickup - timedelta(hours=2))
    assert changed.status == S.late_cancel and changed.billable


def test_early_cancellation_is_free_and_covers_both_legs(db, world):
    out, ret = book(db, world)
    svc.confirm_booking(db, out, actor(world["admin"]))
    changed = svc.cancel(db, out, actor(world["agent"]), "Appointment moved")
    assert {r.status for r in changed} == {S.cancelled} and len(changed) == 2
    assert not any(r.billable for r in changed)


def test_unclaimed_alert_24h_before_or_soon_after_short_notice_confirmation(db, world):
    cfg = dict(DEFAULTS)
    pickup = accra(3, 10)
    (r,) = book(db, world, ret=False, pickup=pickup, now=pickup - timedelta(days=3))
    svc.confirm_booking(db, r, actor(world["admin"]), now=pickup - timedelta(days=2))
    assert svc.unclaimed_alert_at(r, cfg) == pickup - timedelta(hours=24)
    assert not svc.is_unclaimed_alert(r, cfg, pickup - timedelta(hours=25))
    assert svc.is_unclaimed_alert(r, cfg, pickup - timedelta(hours=24))
    # Confirmed only 10 hours ahead: alert 30 minutes after confirmation
    r.confirmed_at = pickup - timedelta(hours=10)
    assert svc.unclaimed_alert_at(r, cfg) == r.confirmed_at + timedelta(minutes=30)
