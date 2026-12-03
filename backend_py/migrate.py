"""Runs at every start. Safe to run many times."""
from sqlalchemy import inspect, text

from database import engine, SessionLocal
from models import User, Parking


def run():
    cols = [c["name"] for c in inspect(engine).get_columns("users")]
    if "blocked" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN blocked INTEGER DEFAULT 0"))
        print("Migration: added column users.blocked")

    if engine.dialect.name == "mysql":
        link = [c for c in inspect(engine).get_columns("parking") if c["name"] == "map_link"]
        if link and getattr(link[0]["type"], "length", None):
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE parking MODIFY map_link TEXT"))
            print("Migration: parking.map_link can now hold long links")

    db = SessionLocal()
    try:
        owners = {p.user_id for p in db.query(Parking).all() if p.user_id}
        for u in db.query(User).all():
            if not u.role:
                u.role = "DRIVER"
            # old data: everybody was DRIVER. Anyone who already posted a parking becomes PROPRIETOR.
            if u.role == "DRIVER" and u.phone in owners:
                u.role = "PROPRIETOR"
                print("Migration: " + str(u.name) + " is now PROPRIETOR (already owns parkings)")
        db.commit()
    finally:
        db.close()
