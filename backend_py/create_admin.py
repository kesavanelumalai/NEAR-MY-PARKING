"""Create (or promote) the admin account.  Run:  python create_admin.py"""
import getpass

import services
from database import Base, engine, SessionLocal
from models import User
import migrate

Base.metadata.create_all(engine)
migrate.run()

name = input("Admin name: ").strip()
email = input("Admin email: ").strip().lower()
phone = input("Admin mobile: ").strip()
password = getpass.getpass("Admin password (typing is hidden): ")

if not (name and email and phone and password):
    raise SystemExit("All fields are required.")

db = SessionLocal()
u = db.query(User).filter(User.email == email).first()
if u:
    u.role = "ADMIN"
    u.password = services.hash_password(password)
    print("Existing user promoted to ADMIN and password updated.")
else:
    if db.query(User).filter(User.phone == phone).first():
        raise SystemExit("That mobile number already belongs to another account.")
    db.add(User(name=name, email=email, phone=phone,
                password=services.hash_password(password), role="ADMIN"))
    print("Admin account created.")
db.commit()
db.close()
print("Done. Login with " + email)
