from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from database import get_db
from models import User, Parking, ParkingRequest
from security import require_roles, current_user

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_roles("ADMIN"))])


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


def _set_blocked(uid, value, db, admin):
    u = db.get(User, uid)
    if not u:
        return _err(404, "User not found")
    if u.role == "ADMIN":
        return _err(400, "An admin account cannot be blocked")
    u.blocked = value
    db.commit()
    return u.to_admin_dict()


@router.put("/users/{uid}/block")
def block(uid: int, db: Session = Depends(get_db), admin: User = Depends(current_user)):
    return _set_blocked(uid, True, db, admin)


@router.put("/users/{uid}/unblock")
def unblock(uid: int, db: Session = Depends(get_db), admin: User = Depends(current_user)):
    return _set_blocked(uid, False, db, admin)


@router.get("/parkings")
def parkings(db: Session = Depends(get_db)):
    names = {u.phone: u.name for u in db.query(User).all()}
    out = []
    for p in db.query(Parking).order_by(Parking.id).all():
        d = p.to_dict()
        d["ownerName"] = names.get(p.user_id, "-")
        out.append(d)
    return out


@router.delete("/parkings/{pid}")
def delete_parking(pid: int, db: Session = Depends(get_db)):
    p = db.get(Parking, pid)
    if not p:
        return _err(404, "Parking not found")
    for r in db.query(ParkingRequest).filter(ParkingRequest.parking_id == pid,
                                             ParkingRequest.status.in_(["PENDING", "ACCEPTED"])).all():
        r.status = "CANCELLED_BY_OWNER"
        r.cancellation_reason = "Listing removed by admin"
    db.delete(p)
    db.commit()
    return {"deleted": pid}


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
