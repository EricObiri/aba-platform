"""Load SAMPLE data for Greater Accra: staff, facilities, options, a sample rate card, fleet, riders, rides.

    python -m app.seed            # adds sample data to an empty database
    python -m app.seed --reset    # wipes rides/riders/fleet first (never in production)

Every person, phone number and NHIS number here is invented. Rates are placeholders for Aba to replace.
"""
import random
import sys
from datetime import datetime, time, timedelta

from sqlalchemy import delete, select, text

from .config import get_settings
from .db import SessionLocal
from .models import (
    Caregiver, ContractType, Driver, DriverStatus, Facility, LocationPoint, LocationSource, Message,
    MobilityOption, RateCard, RefCounter, Region, Ride, RideEvent, Rider, RiderLoginCode, Shift, StaffRole, StaffUser, Vehicle,
)
from .services import rides as svc
from .services.booking_rules import ACCRA

random.seed(7)

FACILITIES = [
    ("Korle Bu Teaching Hospital", "Guggisberg Ave, Korle Bu", "GA-221-5214", 5.5363, -0.2276),
    ("37 Military Hospital", "Liberation Rd, Airport Residential", "GA-047-6612", 5.5877, -0.1842),
    ("Greater Accra Regional Hospital (Ridge)", "Castle Rd, Ridge", "GA-029-1745", 5.5651, -0.1987),
    ("La General Hospital", "La Rd, La", "GL-012-3301", 5.5590, -0.1597),
    ("Lekma Hospital", "Teshie-Nungua", "GK-104-8820", 5.5916, -0.1077),
    ("Achimota Hospital", "Achimota", "GA-417-2290", 5.6181, -0.2280),
    ("University of Ghana Hospital", "Legon", "GA-336-1180", 5.6524, -0.1876),
    ("Mamprobi Polyclinic", "Mamprobi", "GA-511-4402", 5.5409, -0.2420),
]

OPTIONS = [
    ("wheelchair", "Wheelchair", "wheelchair"),
    ("stretcher", "Stretcher", "stretcher"),
    ("oxygen", "Oxygen", "oxygen"),
    ("walker", "Walker", None),
    ("cane", "Cane", None),
    ("neck_brace", "Neck brace", None),
    ("visual_impairment", "Visually impaired, needs guiding", None),
]

STAFF = [
    ("Abena Owusu", "abena.owusu@abatransport.app", StaffRole.super_admin, False),
    ("Kwesi Mensah", "kwesi.mensah@abatransport.app", StaffRole.regional_admin, True),
    ("Efua Asante", "efua.asante@abatransport.app", StaffRole.dispatcher, True),
    ("Yaw Boateng", "yaw.boateng@abatransport.app", StaffRole.booking_agent, True),
    ("Akosua Darko", "akosua.darko@abatransport.app", StaffRole.billing_officer, True),
    ("Nana Ampofo", "nana.ampofo@abatransport.app", StaffRole.principal, False),
]

VEHICLES = [
    ("GT 4471-22", "Toyota HiAce wheelchair van", "government", ["wheelchair"], 4),
    ("GT 5128-23", "Toyota HiAce wheelchair van", "government", ["wheelchair"], 4),
    ("GR 2290-23", "Ford Transit wheelchair van", "government", ["wheelchair", "oxygen"], 4),
    ("GT 7710-24", "Mercedes Sprinter stretcher van", "government", ["stretcher", "oxygen", "wheelchair"], 2),
    ("GE 1184-22", "Toyota HiAce passenger van", "government", [], 10),
    ("GN 6633-23", "Toyota HiAce passenger van", "government", [], 10),
    ("GW 3002-21", "Ford Transit passenger van", "contractor", [], 12),
    ("GS 9051-24", "Kia Carnival", "contractor", ["wheelchair"], 5),
]

DRIVERS = [
    ("Kofi", "Agyeman", "0244 101 201", ContractType.employee, DriverStatus.approved, 0, True),
    ("Yaw", "Kyei", "0244 101 202", ContractType.employee, DriverStatus.approved, 1, True),
    ("Kwame", "Ofori", "0244 101 203", ContractType.employee, DriverStatus.approved, 2, True),
    ("Ebo", "Quansah", "0244 101 204", ContractType.employee, DriverStatus.approved, 3, True),
    ("Fiifi", "Annan", "0244 101 205", ContractType.employee, DriverStatus.approved, 4, True),
    ("Kojo", "Badu", "0244 101 206", ContractType.employee, DriverStatus.approved, 5, False),
    ("Selorm", "Agbeko", "0244 101 207", ContractType.contractor, DriverStatus.approved, 6, True),
    ("Elikem", "Dzokoto", "0244 101 208", ContractType.contractor, DriverStatus.pending, 7, False),
]

RIDERS = [
    # first, last, phone, nhis, dob, address, digital, lat, lng, options, caregiver(name, phone, rel, books)
    ("Ama", "Mensah", "024 555 0142", "0123456789", "1952-03-12", "14 Kanda Close, Kanda", "GA-183-8164",
     5.5843, -0.1937, ["wheelchair", "walker"], ("Kofi Mensah", "020 555 0199", "Son", True)),
    ("Kwame", "Asante", "024 555 0177", "0234567891", "1948-07-02", "House 9, Dansoman Estates", "GA-543-1022",
     5.5468, -0.2652, ["stretcher", "oxygen"], ("Adwoa Asante", "026 555 0145", "Daughter", True)),
    ("Efua", "Boateng", "027 555 0110", "0345678912", "1960-11-21", "22 Labone Crescent, Labone", "GA-090-7731",
     5.5649, -0.1729, ["walker"], None),
    ("Yaa", "Owusu", "024 555 0188", "0456789123", "1945-01-30", "Plot 3, Adenta Housing Down", "GD-019-4471",
     5.7058, -0.1665, ["wheelchair"], ("Esi Owusu", "055 555 0123", "Niece", True)),
    ("Kojo", "Antwi", "050 555 0134", "0567891234", "1971-05-09", "Block C, Kotobabi Flats", "GA-283-0904",
     5.5925, -0.2186, ["cane"], None),
    ("Akua", "Frimpong", "024 555 0156", "0678912345", "1939-09-14", "7 Mamprobi Main St", "GA-512-3360",
     5.5398, -0.2397, ["wheelchair", "oxygen"], ("Joseph Frimpong", "020 555 0166", "Grandson", True)),
    ("Nii", "Lartey", "026 555 0171", "0789123456", "1958-02-25", "Teshie Nungua Estates, Block 4", "GK-117-2280",
     5.5961, -0.1035, ["neck_brace"], None),
    ("Adjoa", "Badu", "024 555 0192", "0891234567", "1950-12-04", "18 Achimota Forest Rd", "GA-418-7766",
     5.6232, -0.2302, ["walker", "cane"], ("Kwabena Badu", "027 555 0102", "Husband", False)),
    ("Kweku", "Ansah", "055 555 0117", "0912345678", "1966-08-17", "Madina Zongo Junction", "GM-003-5519",
     5.6703, -0.1655, ["wheelchair"], None),
    ("Abena", "Sarpong", "024 555 0129", "1023456789", "1955-04-08", "East Legon, Lagos Ave", "GA-372-9910",
     5.6362, -0.1615, [], None),
]


def at(day_offset: int, hh: int, mm: int = 0) -> datetime:
    d = datetime.now(ACCRA).date() + timedelta(days=day_offset)
    return datetime.combine(d, time(hh, mm), ACCRA)


def reset(db) -> None:
    if get_settings().env == "production":
        raise SystemExit("Refusing to reset a production database")
    # The fleet simulator may be writing location points while we wipe. Lock that table first so a
    # point can't be inserted for a vehicle we're about to delete (foreign key error mid-reset).
    db.execute(text("LOCK TABLE location_points IN EXCLUSIVE MODE"))
    for model in (RiderLoginCode, LocationPoint, Shift, Message, RideEvent, Ride, Caregiver, Rider, Driver, Vehicle, RateCard,
                  Facility, MobilityOption, StaffUser, RefCounter, Region):
        db.execute(delete(model))
    db.commit()


def run(do_reset: bool = False) -> None:
    with SessionLocal() as db:
        if do_reset:
            reset(db)
        if db.scalars(select(Region)).first():
            print("Database already has data; use --reset to reload the sample set.")
            return
        region = Region(code="GA", name="Greater Accra")
        db.add(region)
        db.flush()
        staff = {}
        for name, email, role, regional in STAFF:
            u = StaffUser(name=name, email=email, role=role, region_id=region.id if regional else None)
            db.add(u)
            staff[role] = u
        facilities = []
        for name, addr, digital, lat, lng in FACILITIES:
            f = Facility(region_id=region.id, name=name, address=addr, digital_address=digital, lat=lat, lng=lng)
            db.add(f)
            facilities.append(f)
        for i, (code, name, cap) in enumerate(OPTIONS):
            db.add(MobilityOption(code=code, name=name, requires_capability=cap, sort_order=i))
        db.add(RateCard(
            region_id=region.id, name="Sample rates (Aba to set)", effective_from=at(-30, 0),
            base_fare=2500, per_km=450, per_minute=60, minimum_fare=5000, waiting_per_minute=50,
            waiting_grace_minutes=10, surcharges={"wheelchair": 4000, "stretcher": 12000, "oxygen": 6000},
        ))
        vehicles = []
        for plate, model, owner, caps, seats in VEHICLES:
            v = Vehicle(region_id=region.id, plate=plate, make_model=model, owner_type=owner, capabilities=caps,
                        seats=seats, tracker_device_id=None)
            db.add(v)
            vehicles.append(v)
        db.flush()
        drivers = []
        for first, last, phone, contract, status, vi, on_shift in DRIVERS:
            d = Driver(region_id=region.id, first_name=first, last_name=last, phone=phone.replace(" ", ""),
                       contract_type=contract, status=status, licence_number=f"GH-DL-{random.randint(100000, 999999)}",
                       licence_expiry=datetime(2028, random.randint(1, 12), 1), vehicle_id=vehicles[vi].id,
                       on_shift=on_shift,
                       documents_checked_at=svc.utcnow() - timedelta(days=20) if status == DriverStatus.approved else None)
            db.add(d)
            drivers.append(d)
        riders = []
        for first, last, phone, nhis, dob, addr, digital, lat, lng, opts, cg in RIDERS:
            r = Rider(region_id=region.id, first_name=first, last_name=last, phone=phone.replace(" ", ""),
                      nhis_number=nhis, date_of_birth=datetime.fromisoformat(dob), home_address=addr,
                      home_digital_address=digital, home_lat=lat, home_lng=lng, standing_options=opts,
                      weight_kg=78 if "stretcher" in opts else None,
                      nhis_verified_at=svc.utcnow() - timedelta(days=30) if len(riders) < 8 else None)
            if cg:
                r.caregivers = [Caregiver(name=cg[0], phone=cg[1].replace(" ", ""), relationship_to_rider=cg[2],
                                          handles_booking=cg[3])]
            db.add(r)
            riders.append(r)
        db.flush()

        # Positions and shifts for the fleet
        now = svc.utcnow()
        for d, v in zip(drivers, vehicles):
            if d.status != DriverStatus.approved:
                continue
            lat, lng = 5.58 + random.uniform(-0.05, 0.05), -0.20 + random.uniform(-0.06, 0.06)
            db.add(LocationPoint(source=LocationSource.simulator, vehicle_id=v.id, driver_id=d.id,
                                 recorded_at=now - timedelta(seconds=30), lat=lat, lng=lng, speed_kmh=0, ignition=True))
            for back in range(1, 8):
                start = at(-back, 8, random.choice([0, 15, 30]))
                db.add(Shift(driver_id=d.id, vehicle_id=v.id, started_at=start,
                             ended_at=start + timedelta(hours=random.choice([8, 9, 10]), minutes=random.choice([0, 20, 45]))))
            if d.on_shift:
                db.add(Shift(driver_id=d.id, vehicle_id=v.id, started_at=at(0, 8)))
        db.commit()

        agent = svc.Actor("staff", staff[StaffRole.booking_agent].id, staff[StaffRole.booking_agent].name)
        disp = svc.Actor("staff", staff[StaffRole.dispatcher].id, staff[StaffRole.dispatcher].name)

        def book(rider: Rider, fac: Facility, pickup: datetime, ret: datetime | None, opts=None, companion=None,
                 booked_days_before: float = 2.0):
            leg = svc.LegInput(rider.home_address, rider.home_lat, rider.home_lng, fac.name, fac.lat, fac.lng, pickup)
            return svc.create_booking(
                db, agent, rider, leg, return_pickup_at=ret, appointment_at=pickup + timedelta(minutes=90),
                facility_id=fac.id, mobility_options=opts if opts is not None else rider.standing_options,
                companion_name=companion, companion_relationship="Caregiver" if companion else None,
                now=pickup - timedelta(days=booked_days_before),
            )

        def drv(i: int) -> Driver:
            return drivers[i]

        def as_driver(d: Driver) -> svc.Actor:
            return svc.Actor("driver", d.id, d.full_name)

        # Pending requests (waiting for staff)
        book(riders[0], facilities[0], at(1, 9), at(1, 12), companion="Kofi Mensah")
        book(riders[1], facilities[1], at(1, 9, 15), at(1, 14))
        book(riders[2], facilities[2], at(2, 10, 30), None)
        # Needs info
        r = book(riders[5], facilities[7], at(2, 9), at(2, 13))
        svc.request_info(db, r[0], agent, "Will Akua need oxygen for the full trip, and how many litres per minute?")
        # Confirmed, unclaimed: one inside 24h (alert), one later
        r = book(riders[3], facilities[6], at(1, 9, 30), None, booked_days_before=0.5)
        svc.confirm_booking(db, r[0], disp, now=svc.utcnow() - timedelta(hours=2))
        r = book(riders[8], facilities[5], at(3, 11), at(3, 15))
        svc.confirm_booking(db, r[0], disp, now=svc.utcnow() - timedelta(hours=1))
        # Claimed for tomorrow
        r = book(riders[6], facilities[4], at(1, 10), at(1, 13, 30))
        svc.confirm_booking(db, r[0], disp, now=svc.utcnow() - timedelta(hours=5))
        svc.claim(db, r[0], drv(4), as_driver(drv(4)))
        # In progress today
        ride_today = []
        for idx, (ri, fi, di, hh) in enumerate([(0, 0, 0, 9), (4, 3, 6, 10), (7, 5, 2, 11)]):
            pickup = at(0, hh)
            created = book(riders[ri], facilities[fi], pickup, None)
            svc.confirm_booking(db, created[0], disp, now=pickup - timedelta(days=1))
            ride = created[0]
            svc.claim(db, ride, drv(di), as_driver(drv(di)), now=pickup - timedelta(hours=20))
            ride_today.append((ride, drv(di)))
        # One en route, one with rider onboard, one completed
        (r1, d1), (r2, d2), (r3, d3) = ride_today
        svc.start_trip_to_pickup(r1, as_driver(d1))
        svc.start_trip_to_pickup(r2, as_driver(d2))
        svc.mark_arrived(r2, as_driver(d2))
        svc._move(r2, svc.S.onboard, as_driver(d2), "Pickup code verified")  # sample: skips the real code check
        r2.code_verified_at = svc.utcnow() - timedelta(minutes=12)
        svc.start_trip_to_pickup(r3, as_driver(d3))
        svc.mark_arrived(r3, as_driver(d3))
        svc._move(r3, svc.S.onboard, as_driver(d3), "Pickup code verified")
        svc.complete(r3, as_driver(d3))
        # A late cancellation earlier this week (billable)
        r = book(riders[9], facilities[2], at(-1, 15), None, booked_days_before=3)
        svc.confirm_booking(db, r[0], disp, now=at(-3, 10))
        svc.cancel(db, r[0], agent, "Rider called 2 hours before pickup; appointment moved", now=at(-1, 13))
        db.commit()
        print(f"Seeded Greater Accra sample data: {len(riders)} riders, {len(drivers)} drivers, "
              f"{db.query(Ride).count()} rides.")


if __name__ == "__main__":
    run(do_reset="--reset" in sys.argv)
