import os

os.environ.setdefault("ABA_DATABASE_URL", "postgresql+psycopg://aba:aba@localhost:5432/aba_test")
os.environ.setdefault("ABA_AUTH_MODE", "dev")

from datetime import datetime, timedelta  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    ContractType, Driver, DriverStatus, MobilityOption, RateCard, Region, Rider, StaffRole, StaffUser, Vehicle,
)
from app.services.booking_rules import ACCRA  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def schema():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture(autouse=True)
def clean():
    yield
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s


@pytest.fixture
def world(db):
    """A region with options, a rate card, staff, two drivers (one wheelchair van) and a rider."""
    region = Region(code="GA", name="Greater Accra")
    db.add(region)
    db.flush()
    for i, (code, cap) in enumerate([("wheelchair", "wheelchair"), ("walker", None), ("stretcher", "stretcher")]):
        db.add(MobilityOption(code=code, name=code.title(), requires_capability=cap, sort_order=i))
    db.add(RateCard(region_id=region.id, name="Test", effective_from=datetime(2020, 1, 1, tzinfo=ACCRA),
                    base_fare=2500, per_km=450, per_minute=60, minimum_fare=5000,
                    surcharges={"wheelchair": 4000}))
    admin = StaffUser(name="Admin", email="admin@test", role=StaffRole.super_admin)
    agent = StaffUser(name="Agent", email="agent@test", role=StaffRole.booking_agent, region_id=region.id)
    van = Vehicle(region_id=region.id, plate="GT 1", make_model="Van", owner_type="government",
                  capabilities=["wheelchair"], seats=4)
    car = Vehicle(region_id=region.id, plate="GT 2", make_model="Car", owner_type="government",
                  capabilities=[], seats=3)
    db.add_all([admin, agent, van, car])
    db.flush()
    van_driver = Driver(region_id=region.id, first_name="Kofi", last_name="Van", phone="0240000001",
                        contract_type=ContractType.employee, status=DriverStatus.approved, vehicle_id=van.id,
                        on_shift=True)
    car_driver = Driver(region_id=region.id, first_name="Yaw", last_name="Car", phone="0240000002",
                        contract_type=ContractType.employee, status=DriverStatus.approved, vehicle_id=car.id,
                        on_shift=True)
    rider = Rider(region_id=region.id, nhis_number="0123456789", phone="0245550142", first_name="Ama",
                  last_name="Mensah", home_address="Kanda", home_lat=5.5843, home_lng=-0.1937,
                  standing_options=["wheelchair"])
    db.add_all([van_driver, car_driver, rider])
    db.commit()
    return dict(region=region, admin=admin, agent=agent, van_driver=van_driver, car_driver=car_driver,
                rider=rider)


@pytest.fixture
def client():
    return TestClient(app)


def accra(days: int, hh: int, mm: int = 0) -> datetime:
    base = datetime.now(ACCRA).replace(hour=hh, minute=mm, second=0, microsecond=0)
    return base + timedelta(days=days)
