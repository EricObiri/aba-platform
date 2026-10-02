"""Small admin commands for setting up a real (non-sample) environment.

    python -m app.cli add-region GA "Greater Accra"
    python -m app.cli add-staff abena@abatransport.app "Abena Owusu" super_admin
    python -m app.cli add-staff kwesi@abatransport.app "Kwesi Mensah" regional_admin --region GA

Create the same email in the Cognito user pool (Amplify console → Authentication → Users → Create user);
the first sign-in links the two.
"""
import argparse

from sqlalchemy import select

from .db import SessionLocal
from .models import Region, StaffRole, StaffUser


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("add-region")
    r.add_argument("code")
    r.add_argument("name")
    s = sub.add_parser("add-staff")
    s.add_argument("email")
    s.add_argument("name")
    s.add_argument("role", choices=[x.value for x in StaffRole])
    s.add_argument("--region", help="Region code; omit for HQ roles that see every region")
    a = p.parse_args()

    with SessionLocal() as db:
        if a.cmd == "add-region":
            db.add(Region(code=a.code.upper(), name=a.name))
            db.commit()
            print(f"Added region {a.code.upper()} {a.name}")
        else:
            region_id = None
            if a.region:
                region = db.scalars(select(Region).where(Region.code == a.region.upper())).first()
                if region is None:
                    raise SystemExit(f"No region with code {a.region}")
                region_id = region.id
            email = a.email.strip().lower()
            if db.scalars(select(StaffUser).where(StaffUser.email == email)).first():
                raise SystemExit(f"{email} already exists")
            db.add(StaffUser(email=email, name=a.name, role=StaffRole(a.role), region_id=region_id))
            db.commit()
            print(f"Added {a.role} {email}")


if __name__ == "__main__":
    main()
