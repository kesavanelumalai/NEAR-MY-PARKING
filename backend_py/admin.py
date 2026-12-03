from typing import Optional

from fastapi import APIRouter, Body, Depends
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

import services
from database import get_db
from models import User, Parking, ParkingRequest
from rules import parking_problem
from security import require_roles, current_user

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_roles("ADMIN"))])

ROLES = ("DRIVER", "PROPRIETOR")
ACTIVE = ["PENDING", "ACCEPTED"]


def _err(status, msg):
    return PlainTextResponse(msg, status_code=status)


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    users = db.query(User).all()
    reqs = db.query(ParkingRequest).all()

    def n(*statuses):
        return sum(1 for r in reqs if r.status in statuses)

    return {
        "users": len(users),
        "drivers": sum(1 for u in users if u.role == "DRIVER"),
        "proprietors": sum(1 for u in users if u.role == "PROPRIETOR"),
        "blockedUsers": sum(1 for u in users if u.blocked),
        "parkings": db.query(Parking).count(),
        "requests": len(reqs),
        "pending": n("PENDING"),
        "accepted": n("ACCEPTED"),
        "rejected": n("REJECTED"),
        "expired": n("EXPIRED"),
        "cancelled": n("CANCELLED_BY_DRIVER", "CANCELLED_BY_OWNER"),
    }


# ---------- users ----------

@router.get("/users")
def users(db: Session = Depends(get_db)):
    counts = {}
    for p in db.query(Parking).all():
        counts[p.user_id] = counts.get(p.user_id, 0) + 1
    out = []
    for u in db.query(User).order_by(User.user_id).all():
        d = u.to_admin_dict()
        d["parkings"] = counts.get(u.phone, 0)
        out.append(d)
    return out


@router.post("/users")
def add_user(body: dict = Body(...), db: Session = Depends(get_db)):
    name, email, phone, password, role = (str(body.get(k) or "") for k in
                                          ("name", "email", "phone", "password", "role"))
    name, email, phone = name.strip(), email.strip().lower(), phone.strip()
    if not (name and email and phone and password.strip()):
        return _err(400, "Name, email, mobile and password are required")
    if role not in ROLES:
        return _err(400, "Role must be DRIVER or PROPRIETOR")
    if db.query(User).filter(User.email == email).first():
        return _err(409, "Email already registered")
    if db.query(User).filter(User.phone == phone).first():
        return _err(409, "Mobile number already registered")
    u = User(name=name, email=email, phone=phone, role=role,
             password=services.hash_password(password))
    db.add(u)
    db.commit()
    db.refresh(u)
    return u.to_admin_dict()


@router.put("/users/{uid}")
def edit_user(uid: int, body: dict = Body(...), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u:
        return _err(404, "User not found")
    if u.role == "ADMIN":
        return _err(400, "Change the admin account with create_admin.py")
    name = str(body.get("name") or "").strip()
    role = str(body.get("role") or u.role)
    password = str(body.get("password") or "")
    if not name:
        return _err(400, "Name is required")
    if role not in ROLES:
        return _err(400, "Role must be DRIVER or PROPRIETOR")
    if role != u.role:
        if u.role == "PROPRIETOR" and db.query(Parking).filter(Parking.user_id == u.phone).first():
            return _err(409, "Delete this owner's parkings before changing the role")
        if db.query(ParkingRequest).filter(ParkingRequest.requester_id == u.phone,
                                           ParkingRequest.status.in_(ACTIVE)).first():
            return _err(409, "Cancel this driver's active requests before changing the role")
    u.name, u.role = name, role
    if password.strip():
        u.password = services.hash_password(password)
    db.commit()
    return u.to_admin_dict()


def _set_blocked(uid, value, db):
    u = db.get(User, uid)
    if not u:
        return _err(404, "User not found")
    if u.role == "ADMIN":
        return _err(400, "An admin account cannot be blocked")
    u.blocked = value
    db.commit()
    return u.to_admin_dict()


@router.put("/users/{uid}/block")
def block(uid: int, db: Session = Depends(get_db)):
    return _set_blocked(uid, True, db)


@router.put("/users/{uid}/unblock")
def unblock(uid: int, db: Session = Depends(get_db)):
    return _set_blocked(uid, False, db)


# ---------- parkings ----------

class AdminParkingIn(BaseModel):
    ownerPhone: Optional[str] = None
    location: Optional[str] = None
    address: Optional[str] = None
    vehicleType: Optional[str] = None
    mobile: Optional[str] = None
    alternateMobile: Optional[str] = None
    price: Optional[float] = 0
    mapLink: Optional[str] = None
    booked: Optional[bool] = False


def _check(p: AdminParkingIn):
    return parking_problem(p.location, p.address, p.vehicleType, p.mobile,
                           p.alternateMobile, p.price, p.mapLink)


def _fill(row: Parking, p: AdminParkingIn):
    row.location, row.address, row.vehicle_type = p.location, p.address, p.vehicleType
    row.mobile, row.alternate_mobile = p.mobile, p.alternateMobile
    row.price, row.map_link, row.booked = p.price or 0, p.mapLink, bool(p.booked)


@router.get("/parkings")
def parkings(db: Session = Depends(get_db)):
    names = {u.phone: u.name for u in db.query(User).all()}
    out = []
    for p in db.query(Parking).order_by(Parking.id).all():
        d = p.to_dict()
        d["ownerName"] = names.get(p.user_id, "-")
        out.append(d)
    return out


@router.post("/parkings")
def add_parking(p: AdminParkingIn, db: Session = Depends(get_db)):
    owner = db.query(User).filter(User.phone == p.ownerPhone, User.role == "PROPRIETOR").first()
    if not owner:
        return _err(400, "Choose an owner (a Proprietor account)")
    problem = _check(p)
    if problem:
        return _err(400, problem)
    row = Parking(user_id=owner.phone)
    _fill(row, p)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row.to_dict()


@router.put("/parkings/{pid}")
def edit_parking(pid: int, p: AdminParkingIn, db: Session = Depends(get_db)):
    row = db.get(Parking, pid)
    if not row:
        return _err(404, "Parking not found")
    problem = _check(p)
    if problem:
        return _err(400, problem)
    _fill(row, p)
    db.commit()
    return row.to_dict()


@router.delete("/parkings/{pid}")
def delete_parking(pid: int, db: Session = Depends(get_db)):
    p = db.get(Parking, pid)
    if not p:
        return _err(404, "Parking not found")
    for r in db.query(ParkingRequest).filter(ParkingRequest.parking_id == pid,
                                             ParkingRequest.status.in_(ACTIVE)).all():
        r.status = "CANCELLED_BY_OWNER"
        r.cancellation_reason = "Listing removed by admin"
    db.delete(p)
    db.commit()
    return {"deleted": pid}


# ---------- requests ----------

@router.get("/requests")
def requests(db: Session = Depends(get_db)):
    names = {u.phone: u.name for u in db.query(User).all()}
    locs = {p.id: p.location for p in db.query(Parking).all()}
    out = []
    for r in db.query(ParkingRequest).order_by(ParkingRequest.id.desc()).all():
        d = r.to_dict()
        d["location"] = locs.get(r.parking_id, "(removed)")
        d["driverName"] = names.get(r.requester_id, "-")
        d["ownerName"] = names.get(r.owner_id, "-")
        out.append(d)
    return out


def _overlaps(db, r):
    start = services.parse_dt(r.from_date, r.from_time)
    end = services.parse_dt(r.to_date, r.to_time)
    for b in db.query(ParkingRequest).filter(ParkingRequest.parking_id == r.parking_id,
                                             ParkingRequest.status == "ACCEPTED").all():
        if None in (b.from_date, b.from_time, b.to_date, b.to_time):
            continue
        if start < services.parse_dt(b.to_date, b.to_time) and end > services.parse_dt(b.from_date, b.from_time):
            return True
    return False


@router.put("/requests/{rid}/{action}")
def act_on_request(rid: int, action: str, db: Session = Depends(get_db),
                   me: User = Depends(current_user)):
    r = db.get(ParkingRequest, rid)
    if not r:
        return _err(404, "Request not found")
    if action in ("accept", "reject"):
        if r.status != "PENDING":
            return _err(409, "Only a pending request can be " + action + "ed")
        if action == "accept":
            if not db.get(Parking, r.parking_id):
                return _err(404, "That parking no longer exists")
            try:
                if _overlaps(db, r):
                    return _err(409, "Slot already booked for this time")
            except Exception:
                return _err(400, "Request has invalid date/time")
        r.status = "ACCEPTED" if action == "accept" else "REJECTED"
    elif action == "cancel":
        if r.status not in ACTIVE:
            return _err(409, "This request is already closed")
        r.status = "CANCELLED_BY_OWNER"
        r.cancellation_reason = "Cancelled by admin"
    else:
        return _err(404, "Unknown action")
    db.commit()
    return r.to_dict()
