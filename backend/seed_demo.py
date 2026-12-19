"""Creates demo accounts so every role can be tried immediately.

Usage (from the backend folder):  python seed_demo.py
Safe to run repeatedly — existing accounts are left untouched.
"""

from app.auth import hash_password
from app.database import Base, SessionLocal, engine, ensure_columns
from app.models import User, DoctorProfile, RoleEnum, DoctorStatusEnum

DEMO_PASSWORD = "medlucid123"
ACCOUNTS = [
    ("admin@medlucid.example.com", "MedLucid Admin", RoleEnum.admin, None, None),
    ("anjali@medlucid.example.com", "Dr. Anjali Mehta", RoleEnum.doctor, "NMC-1001-04-L", DoctorStatusEnum.verified),
    ("rohan@medlucid.example.com", "Dr. Rohan Kulkarni", RoleEnum.doctor, "NMC-2044-MH", DoctorStatusEnum.verified),
    ("sneha@medlucid.example.com", "Dr. Sneha Rao", RoleEnum.doctor, "NMC-4471-KA", DoctorStatusEnum.verified),
    ("ravi@medlucid.example.com", "Ravi Kumar", RoleEnum.patient, None, None),
    ("meena@medlucid.example.com", "Meena Devi", RoleEnum.patient, None, None),
]

# Sample practice locations for the demo doctors (NOT real clinics) so "nearby doctors" has something to show.
DEMO_LOCATIONS = {
    "anjali@medlucid.example.com": ("Demo Clinic - Raj Nagar (sample location)", "Raj Nagar, Ghaziabad", "Ghaziabad", 28.6692, 77.4538),
    "rohan@medlucid.example.com": ("Demo Clinic - Sector 18 (sample location)", "Sector 18, Noida", "Noida", 28.5700, 77.3219),
    "sneha@medlucid.example.com": ("Demo Clinic - Connaught Place (sample location)", "Connaught Place, New Delhi", "New Delhi", 28.6315, 77.2167),
}


def main():
    Base.metadata.create_all(bind=engine)
    ensure_columns()
    db = SessionLocal()
    try:
        for email, name, role, nmc, doctor_status in ACCOUNTS:
            if db.query(User).filter(User.email == email).first():
                print(f"exists   {role.value:8} {email}")
                continue
            user = User(email=email, full_name="" if role == RoleEnum.doctor else name, role=role, hashed_password=hash_password(DEMO_PASSWORD))
            db.add(user)
            db.flush()
            if role == RoleEnum.doctor:
                db.add(DoctorProfile(user_id=user.id, nmc_registration_number=nmc, status=doctor_status))
            print(f"created  {role.value:8} {email}")
        db.commit()
        for email, (clinic, address, city, lat, lon) in DEMO_LOCATIONS.items():
            user = db.query(User).filter(User.email == email).first()
            profile = user and db.query(DoctorProfile).filter(DoctorProfile.user_id == user.id).first()
            if profile and profile.latitude is None:
                profile.clinic_name, profile.clinic_address, profile.city, profile.latitude, profile.longitude = clinic, address, city, lat, lon
                print(f"location {email} -> {city}")
        db.commit()
    finally:
        db.close()
    print(f"\nDemo password for all accounts: {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()

