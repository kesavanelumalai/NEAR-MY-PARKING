import os
import math
import secrets
import smtplib
import threading
import time
from datetime import datetime, timedelta
from email.message import EmailMessage

import bcrypt
from typing import Dict

# ---------- passwords ----------

def hash_password(raw: str) -> str:
    return bcrypt.hashpw(raw.encode(), bcrypt.gensalt()).decode()


def is_hashed(stored: str) -> bool:
    return bool(stored) and stored.startswith("$2")


def check_hash(raw: str, stored: str) -> bool:
    try:
        return bcrypt.checkpw(raw.encode(), stored.encode())
    except ValueError:
        return False

# ---------- OTP (kept in memory, 5 min, 5 tries) ----------

_otps: Dict[str, dict] = {}
_lock = threading.Lock()


def generate_otp(email: str) -> str:
    otp = str(100000 + secrets.randbelow(900000))
    with _lock:
        _otps[email.lower()] = {"otp": otp, "exp": time.time() + 300, "tries": 0, "ok": False}
    return otp


def verify_otp(email: str, otp: str) -> bool:
    key = email.lower()
    with _lock:
        e = _otps.get(key)
        if not e or not otp:
            return False
        if time.time() > e["exp"] or e["tries"] >= 5:
            _otps.pop(key, None)
            return False
        e["tries"] += 1
        if e["otp"] == str(otp).strip():
            e["ok"] = True
            return True
        return False


def is_otp_verified(email: str) -> bool:
    e = _otps.get(email.lower())
    return bool(e and e["ok"] and time.time() < e["exp"])


def clear_otp(email: str):
    with _lock:
        _otps.pop(email.lower(), None)

# ---------- email ----------

def send_otp_email(to: str, otp: str):
    user = os.getenv("MAIL_USERNAME", "")
    pwd = os.getenv("MAIL_PASSWORD", "")
    if not user:
        print(f"=== MAIL NOT CONFIGURED. OTP for {to} is: {otp} ===")
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = user, to, "NearMyPark Password Reset OTP"
    msg.set_content(f"Your OTP is: {otp}\n\nIt is valid for 5 minutes. If you didn't request this, ignore this email.")
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as s:
        s.starttls()
        s.login(user, pwd)
        s.send_message(msg)

# ---------- distance / time ----------

def haversine(lat1, lon1, lat2, lon2) -> float:
    R = 6371
    d_lat, d_lon = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = (math.sin(d_lat / 2) ** 2
         + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lon / 2) ** 2)
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def parse_dt(date: str, time_: str) -> datetime:
    return datetime.fromisoformat(f"{date}T{time_}")

# ---------- auto-expire pending requests ----------

def start_expiry_worker(session_factory):
    from models import ParkingRequest
    hours = float(os.getenv("REQUEST_EXPIRY_HOURS", "24"))

    def loop():
        while True:
            try:
                db = session_factory()
                try:
                    limit = datetime.now() - timedelta(hours=hours)
                    for r in db.query(ParkingRequest).filter(ParkingRequest.status == "PENDING").all():
                        if r.created_at and r.created_at < limit:
                            r.status = "EXPIRED"
                    db.commit()
                finally:
                    db.close()
            except Exception as e:
                print("Expiry worker error:", e)
            time.sleep(60)

    threading.Thread(target=loop, daemon=True).start()