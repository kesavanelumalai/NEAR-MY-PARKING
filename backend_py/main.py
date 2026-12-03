import os
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, Depends, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

import account
import owner
import admin
import migrate
import security
import services
from database import Base, engine, get_db, SessionLocal
from models import User, Parking, ParkingRequest
from security import require_roles
from rules import parking_problem
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)          # creates missing tables only
    migrate.run()                             # adds new columns / fixes old roles
    services.start_expiry_worker(SessionLocal)
    yield


app = FastAPI(title="NearMyPark API", lifespan=lifespan)
app.include_router(admin.router)
app.include_router(owner.router)
app.include_router(account.router)


@app.exception_handler(StarletteHTTPException)
async def plain_errors(request, exc):
    # send errors as plain text so the website can show them directly
    return PlainTextResponse(str(exc.detail), status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    fields = ", ".join(str(e["loc"][-1]) for e in exc.errors())
    return PlainTextResponse("Please check these fields: " + fields, status_code=422)


@app.exception_handler(SQLAlchemyError)
async def database_error(request, exc):
    reason = str(getattr(exc, "orig", exc))
    print("Database error:", reason)
    return PlainTextResponse("Database error: " + reason[:300], status_code=500)


# Any localhost / 127.0.0.1 port is allowed. For a real domain later, set CORS_ORIGINS=https://yoursite.com
_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
)


def err(status: int, msg: str):
    return PlainTextResponse(msg, status_code=status)


def blank(s) -> bool:
    return s is None or str(s).strip() == ""


DRIVER = require_roles("DRIVER")
OWNER = require_roles("PROPRIETOR")


# =====================================================================
# AUTH   /api/auth
# =====================================================================

@app.post("/api/auth/register")
def register(body: dict = Body(...), db: Session = Depends(get_db)):
    name, email, phone, password = (body.get(k) for k in ("name", "email", "phone", "password"))
    if any(blank(v) for v in (name, email, phone, password)):
        return err(400, "All fields are required")

    email, phone, name = email.strip().lower(), phone.strip(), name.strip()
    if not (len(phone) == 10 and phone.isdigit()):
        return err(400, "Enter a 10-digit mobile number")

    if db.query(User).filter(User.email == email).first():
        return err(409, "Email already registered")
    if db.query(User).filter(User.phone == phone).first():
        return err(409, "Mobile number already registered")

    role = str(body.get("role") or "DRIVER").strip().upper()
    if role not in ("DRIVER", "PROPRIETOR"):      # ADMIN can never be chosen here
        return err(400, "Invalid role")

    user = User(name=name, email=email, phone=phone,
                password=services.hash_password(password), role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user.to_dict()


@app.post("/api/auth/login")
def login(body: dict = Body(...), db: Session = Depends(get_db)):
    email, phone, password = body.get("email"), body.get("phone"), body.get("password")
    bad = err(401, "Invalid email/mobile or password")

    if not blank(email):
        user = db.query(User).filter(User.email == email.strip().lower()).first()
    elif not blank(phone):
        user = db.query(User).filter(User.phone == phone.strip()).first()
    else:
        return bad

    if not user or not user.password or password is None:
        return bad

    if services.is_hashed(user.password):
        ok = services.check_hash(password, user.password)
    else:
        # old plain-text account: accept once, then upgrade to a hash
        ok = user.password == password
        if ok:
            user.password = services.hash_password(password)
            db.commit()

    if not ok:
        return bad
    if user.blocked:
        return err(403, "Your account is blocked. Please contact the admin")
    return dict(user.to_dict(), token=security.make_token(user))


@app.post("/api/auth/send-otp")
def send_otp(body: dict = Body(...), db: Session = Depends(get_db)):
    email = body.get("email")
    if blank(email):
        return err(400, "Email is required")
    email = email.strip().lower()
    if not db.query(User).filter(User.email == email).first():
        return err(404, "No account found with this email")

    otp = services.generate_otp(email)
    try:
        services.send_otp_email(email, otp)
    except Exception as e:
        print("Mail error:", e)
        services.clear_otp(email)
        return err(500, "Could not send email. Check mail settings.")
    return PlainTextResponse("OTP sent")


@app.post("/api/auth/verify-otp")
def verify_otp(body: dict = Body(...)):
    email = body.get("email")
    if blank(email) or not services.verify_otp(email.strip(), body.get("otp")):
        return err(400, "Invalid or expired OTP")
    return PlainTextResponse("Verified")


@app.post("/api/auth/reset-password")
def reset_password(body: dict = Body(...), db: Session = Depends(get_db)):
    email, password = body.get("email"), body.get("password")
    if blank(email) or blank(password):
        return err(400, "Email and new password are required")
    email = email.strip().lower()
    if not services.is_otp_verified(email):
        return err(403, "OTP not verified or expired")
    user = db.query(User).filter(User.email == email).first()
    if not user:
        return err(404, "User not found")
    user.password = services.hash_password(password)
    db.commit()
    services.clear_otp(email)
    return PlainTextResponse("Password reset successful")


# =====================================================================
# PARKING   /api/parking
# =====================================================================

class ParkingIn(BaseModel):
    location: Optional[str] = None
    address: Optional[str] = None
    vehicleType: Optional[str] = None
    mobile: Optional[str] = None
    alternateMobile: Optional[str] = None
    price: Optional[float] = 0
    userId: Optional[str] = None
    mapLink: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


@app.post("/api/parking/add")
def add_parking(p: ParkingIn, db: Session = Depends(get_db), me: User = Depends(OWNER)):
    problem = parking_problem(p.location, p.address, p.vehicleType, p.mobile,
                              p.alternateMobile, p.price, p.mapLink)
    if problem:
        return err(400, problem)
    row = Parking(location=p.location, address=p.address, vehicle_type=p.vehicleType,
                  mobile=p.mobile, alternate_mobile=p.alternateMobile, price=p.price or 0,
                  user_id=me.phone, map_link=p.mapLink,
                  latitude=p.latitude, longitude=p.longitude, booked=False)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row.to_dict()


@app.get("/api/parking/my/{user_id}")
def my_parkings(user_id: str, db: Session = Depends(get_db), me: User = Depends(OWNER)):
    if user_id != me.phone:
        return err(403, "You can only see your own parkings")
    return [p.to_dict() for p in db.query(Parking).filter(Parking.user_id == user_id).all()]


@app.put("/api/parking/status/{pid}")
def parking_status(pid: int, body: dict = Body(...), db: Session = Depends(get_db),
                   me: User = Depends(OWNER)):
    p = db.get(Parking, pid)
    if not p:
        return err(404, "Parking not found")
    if p.user_id != me.phone:
        return err(403, "This parking is not yours")
    p.booked = bool(body.get("booked"))
    db.commit()
    return p.to_dict()


# =====================================================================
# REQUESTS   /api/request
# =====================================================================

def request_dto(r: ParkingRequest, p: Optional[Parking]) -> dict:
    d = {
        "id": r.id, "parkingId": r.parking_id, "requesterId": r.requester_id,
        "status": r.status,
        "bookingDate": r.created_at.isoformat() if r.created_at else "-",
        "cancellationReason": r.cancellation_reason,
        "fromDate": r.from_date, "fromTime": r.from_time,
        "toDate": r.to_date, "toTime": r.to_time,
        "location": None, "address": None, "vehicleType": None, "mapLink": None,
        "mobile": None, "price": None, "latitude": None, "longitude": None,
        "parking": None, "distance": None, "slotAvailable": False,
    }
    if p:
        d.update(location=p.location, address=p.address, vehicleType=p.vehicle_type,
                 mapLink=p.map_link, mobile=p.mobile, price=p.price,
                 latitude=p.latitude, longitude=p.longitude)
    return d


@app.post("/api/request/create")
def create_request(body: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(DRIVER)):
    try:
        parking_id = int(body.get("parkingId"))
    except (TypeError, ValueError):
        return err(400, "parkingId is required")
    p = db.get(Parking, parking_id)
    if not p:
        return err(404, "Parking not found")

    r = ParkingRequest(parking_id=parking_id, owner_id=p.user_id,
                       requester_id=me.phone, status="PENDING",
                       created_at=datetime.now(),
                       from_date=body.get("fromDate"), from_time=body.get("fromTime"),
                       to_date=body.get("toDate"), to_time=body.get("toTime"))
    db.add(r)
    db.commit()
    db.refresh(r)
    return r.to_dict()


@app.get("/api/request/owner/{owner_id}")
def owner_requests(owner_id: str, db: Session = Depends(get_db), me: User = Depends(OWNER)):
    if owner_id != me.phone:
        return err(403, "You can only see your own requests")
    rows = db.query(ParkingRequest).filter(ParkingRequest.owner_id == owner_id).all()
    return [request_dto(r, db.get(Parking, r.parking_id)) for r in rows]


@app.get("/api/request/user/{user_id}")
def user_requests(user_id: str, db: Session = Depends(get_db), me: User = Depends(DRIVER)):
    if user_id != me.phone:
        return err(403, "You can only see your own requests")
    rows = db.query(ParkingRequest).filter(ParkingRequest.requester_id == user_id).all()
    return [request_dto(r, db.get(Parking, r.parking_id)) for r in rows]


@app.put("/api/request/accept/{rid}")
def accept(rid: int, db: Session = Depends(get_db), me: User = Depends(OWNER)):
    r = db.get(ParkingRequest, rid)
    if not r:
        return err(404, "Request not found")
    if r.owner_id != me.phone:
        return err(403, "This request is not for your parking")
    if r.status != "PENDING":
        return err(409, f"This request is no longer pending ({r.status})")

    try:
        new_from = services.parse_dt(r.from_date, r.from_time)
        new_to = services.parse_dt(r.to_date, r.to_time)
        accepted = db.query(ParkingRequest).filter(
            ParkingRequest.parking_id == r.parking_id,
            ParkingRequest.status == "ACCEPTED").all()
        for b in accepted:
            if None in (b.from_date, b.from_time, b.to_date, b.to_time):
                continue
            b_from = services.parse_dt(b.from_date, b.from_time)
            b_to = services.parse_dt(b.to_date, b.to_time)
            if new_from < b_to and new_to > b_from:
                return err(409, "Slot already booked for this time by another accepted request")
    except Exception:
        return err(400, "Request has invalid date/time")

    r.status = "ACCEPTED"
    db.commit()
    return r.to_dict()


def _set_status(db, rid, status, me, as_owner, reason=None):
    r = db.get(ParkingRequest, rid)
    if not r:
        return err(404, "Request not found")
    if (r.owner_id if as_owner else r.requester_id) != me.phone:
        return err(403, "This request does not belong to you")
    r.status = status
    if reason is not None:
        r.cancellation_reason = reason
    db.commit()
    return r.to_dict()


@app.put("/api/request/reject/{rid}")
def reject(rid: int, db: Session = Depends(get_db), me: User = Depends(OWNER)):
    return _set_status(db, rid, "REJECTED", me, True)


@app.put("/api/request/cancel/{rid}")
def cancel(rid: int, body: dict = Body(default={}), db: Session = Depends(get_db),
           me: User = Depends(DRIVER)):
    return _set_status(db, rid, "CANCELLED_BY_DRIVER", me, False, body.get("reason"))


@app.put("/api/request/owner-cancel/{rid}")
def owner_cancel(rid: int, db: Session = Depends(get_db), me: User = Depends(OWNER)):
    return _set_status(db, rid, "CANCELLED_BY_OWNER", me, True)


@app.get("/api/request/pending-count/{owner_id}")
def pending_count(owner_id: str, db: Session = Depends(get_db), me: User = Depends(OWNER)):
    if owner_id != me.phone:
        return err(403, "Not allowed")
    return db.query(ParkingRequest).filter(
        ParkingRequest.owner_id == owner_id, ParkingRequest.status == "PENDING").count()


# =====================================================================
# SEARCH   /api/search
# =====================================================================

class SearchIn(BaseModel):
    location: Optional[str] = None
    address: Optional[str] = None
    vehicleType: Optional[str] = None
    fromDate: Optional[str] = None
    fromTime: Optional[str] = None
    toDate: Optional[str] = None
    toTime: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


@app.post("/api/search")
def search(req: SearchIn, db: Session = Depends(get_db), me: User = Depends(DRIVER)):
    try:
        s_from = services.parse_dt(req.fromDate, req.fromTime)
        s_to = services.parse_dt(req.toDate, req.toTime)
    except Exception:
        return []

    result = []
    now = datetime.now()

    for p in db.query(Parking).all():
        if not p.vehicle_type or not req.vehicleType:
            continue
        if p.vehicle_type.lower() != req.vehicleType.lower():
            continue

        match = False
        if not blank(req.location) and p.location and req.location.lower() in p.location.lower():
            match = True
        if not blank(req.address) and p.address and req.address.lower() in p.address.lower():
            match = True
        if not match:
            continue

        slot_available = True
        accepted = db.query(ParkingRequest).filter(
            ParkingRequest.parking_id == p.id, ParkingRequest.status == "ACCEPTED").all()
        for b in accepted:
            if None in (b.from_date, b.from_time, b.to_date, b.to_time):
                continue
            try:
                b_from = services.parse_dt(b.from_date, b.from_time)
                b_to = services.parse_dt(b.to_date, b.to_time)
            except Exception:
                continue
            if now > b_to:
                continue
            if s_from < b_to and s_to > b_from:
                slot_available = False
                break

        distance = 0
        if None not in (req.latitude, req.longitude, p.latitude, p.longitude):
            distance = services.haversine(req.latitude, req.longitude, p.latitude, p.longitude)

        result.append({"parking": p.to_dict(), "distance": distance, "slotAvailable": slot_available})

    return result


@app.get("/")
def home():
    return {"app": "NearMyPark API", "status": "running", "docs": "/docs"}
