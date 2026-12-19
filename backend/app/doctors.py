"""Doctor details (name, specialty, council, NMC number) are stored in our database when the account is created,
copied from the NMC registry after it verified them. Access is still re-checked live against the registry on
every request, so a doctor removed or deactivated there loses access."""
import math
import re

from sqlalchemy.orm import Session

from app import nmc
from app.config import settings
from app.models import User, DoctorProfile, DoctorStatusEnum


def manual_mode() -> bool:
    return settings.doctor_verification.strip().lower() == "manual"


def live_profile(profile: DoctorProfile | None):
    """Registry details for this doctor, or None if blocked / not active / registry unreachable."""
    if not profile or profile.status == DoctorStatusEnum.rejected:
        return None
    if manual_mode():  # real mode: the admin's approval (recorded in our database) is the source of truth
        return {"full_name": "", "specialty": profile.specialty or "", "council": profile.council or ""} \
            if profile.status == DoctorStatusEnum.verified else None
    return nmc.profile(profile.nmc_registration_number)


def display_name(user: User) -> str:
    if user.role.value != "doctor":
        return user.full_name
    return user.full_name or "Doctor"


def verified_doctors(db: Session):
    rows = db.query(User, DoctorProfile).join(DoctorProfile, DoctorProfile.user_id == User.id).all()
    out = []
    for user, profile in rows:
        if live_profile(profile):  # only doctors who currently pass the registry check
            out.append({"user_id": user.id, "full_name": user.full_name, "specialty": profile.specialty or "Hematology",
                        "nmc_registration_number": profile.nmc_registration_number})
    return sorted(out, key=lambda d: d["full_name"])


def is_verified_doctor(db: Session, user_id: int) -> bool:
    profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == user_id).first()
    return live_profile(profile) is not None


RELEVANT = re.compile(r"hemat|haemat|thalass", re.I)


def _km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = 0.5 - math.cos((lat2 - lat1) * p) / 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * (1 - math.cos((lon2 - lon1) * p)) / 2
    return 12742 * math.asin(math.sqrt(a))


def nearby_doctors(db: Session, lat: float, lon: float, radius_km: float):
    """Verified hematology / thalassemia doctors who have set a practice location, nearest first."""
    out = []
    for user, profile in db.query(User, DoctorProfile).join(DoctorProfile, DoctorProfile.user_id == User.id).all():
        if profile.latitude is None or profile.longitude is None:
            continue
        if not RELEVANT.search(profile.specialty or "Hematology") or not live_profile(profile):
            continue
        km = _km(lat, lon, profile.latitude, profile.longitude)
        if km <= radius_km:
            out.append({"user_id": user.id, "full_name": user.full_name, "specialty": profile.specialty or "Hematology",
                        "council": profile.council, "clinic_name": profile.clinic_name, "clinic_address": profile.clinic_address,
                        "city": profile.city, "lat": profile.latitude, "lon": profile.longitude, "distance_km": round(km, 1)})
    return sorted(out, key=lambda d: d["distance_km"])
