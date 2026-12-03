"""
Tables match the ones the Java app created (users, parking, parking_request),
so your existing MySQL data keeps working.
JSON keys are camelCase because the frontend expects them.
"""
from typing import Optional
from datetime import datetime
from sqlalchemy import BigInteger, Integer, String, DateTime, Double, TypeDecorator
from sqlalchemy.orm import Mapped, mapped_column
from database import Base

BigId = BigInteger().with_variant(Integer, "sqlite")


class BitBool(TypeDecorator):
    """MySQL BIT(1)/TINYINT booleans (as made by Java) come back as bytes from PyMySQL."""
    impl = Integer
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else int(bool(value))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, (bytes, bytearray)):
            return int.from_bytes(value, "big") != 0
        return bool(value)


class User(Base):
    __tablename__ = "users"
    user_id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    name: Mapped[Optional[str]] = mapped_column(String(255))
    email: Mapped[Optional[str]] = mapped_column(String(255))
    phone: Mapped[Optional[str]] = mapped_column(String(255))
    password: Mapped[Optional[str]] = mapped_column(String(255))
    role: Mapped[Optional[str]] = mapped_column(String(255))
    blocked: Mapped[Optional[bool]] = mapped_column(BitBool, default=False)

    def to_dict(self):  # password is never sent to the browser
        return {"userId": self.user_id, "name": self.name, "email": self.email,
                "phone": self.phone, "role": self.role}

    def to_admin_dict(self):
        d = self.to_dict()
        d["blocked"] = bool(self.blocked)
        return d


class Parking(Base):
    __tablename__ = "parking"
    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    location: Mapped[Optional[str]] = mapped_column(String(255))
    address: Mapped[Optional[str]] = mapped_column(String(255))
    vehicle_type: Mapped[Optional[str]] = mapped_column(String(255))
    mobile: Mapped[Optional[str]] = mapped_column(String(255))
    alternate_mobile: Mapped[Optional[str]] = mapped_column(String(255))
    price: Mapped[float] = mapped_column(Double, default=0)
    user_id: Mapped[Optional[str]] = mapped_column(String(255))
    map_link: Mapped[Optional[str]] = mapped_column(String(255))
    latitude: Mapped[Optional[float]] = mapped_column(Double)
    longitude: Mapped[Optional[float]] = mapped_column(Double)
    booked: Mapped[bool] = mapped_column(BitBool, default=False)

    def to_dict(self):
        return {"id": self.id, "location": self.location, "address": self.address,
                "vehicleType": self.vehicle_type, "mobile": self.mobile,
                "alternateMobile": self.alternate_mobile, "price": self.price,
                "userId": self.user_id, "mapLink": self.map_link,
                "latitude": self.latitude, "longitude": self.longitude,
                "booked": bool(self.booked)}


class ParkingRequest(Base):
    __tablename__ = "parking_request"
    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    parking_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    owner_id: Mapped[Optional[str]] = mapped_column(String(255))
    requester_id: Mapped[Optional[str]] = mapped_column(String(255))
    status: Mapped[Optional[str]] = mapped_column(String(255))
    from_date: Mapped[Optional[str]] = mapped_column(String(255))
    from_time: Mapped[Optional[str]] = mapped_column(String(255))
    to_date: Mapped[Optional[str]] = mapped_column(String(255))
    to_time: Mapped[Optional[str]] = mapped_column(String(255))
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    cancellation_reason: Mapped[Optional[str]] = mapped_column(String(255))

    def to_dict(self):
        return {"id": self.id, "parkingId": self.parking_id, "ownerId": self.owner_id,
                "requesterId": self.requester_id, "status": self.status,
                "fromDate": self.from_date, "fromTime": self.from_time,
                "toDate": self.to_date, "toTime": self.to_time,
                "createdAt": self.created_at.isoformat() if self.created_at else None,
                "cancellationReason": self.cancellation_reason}