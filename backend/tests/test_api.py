import os
import tempfile
import unittest

_db_dir = tempfile.mkdtemp()
_registry = os.path.join(_db_dir, "nmc.csv")
with open(_registry, "w") as f:
    f.write("nmc_number,full_name,council,status\nNMC-T1,Doc,T,active\nNMC-T2,Gone Doctor,T,suspended\nNMC-T3,Dup,T,active\nNMC-V1,Vee One,T,active,Hematology\nNMC-V2,Vee Two,T,active\nNMC-T9,Temp Doc,T,active\n")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_db_dir, 'test.db')}"
os.environ["JWT_SECRET_KEY"] = "test-secret"
os.environ["OTP_DEV_MODE"] = "true"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["HEALTHBOT_API_KEY"] = ""
os.environ["HEALTHBOT_PROVIDER"] = "anthropic"
os.environ["NMC_VERIFY_URL"] = ""  # tests use their own registry file
os.environ["DOCTOR_VERIFICATION"] = "registry"  # the manual-mode test switches it on for itself
os.environ["SMTP_HOST"] = ""  # never send real mail from tests, whatever .env says
os.environ["TWILIO_ACCOUNT_SID"] = ""
os.environ["SMS_GATEWAY_URL"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app import nmc  # noqa: E402
from pathlib import Path  # noqa: E402
nmc.REGISTRY_FILE = Path(_registry)
from app import uploads as _uploads  # noqa: E402
_uploads.UPLOAD_DIR = Path(_db_dir) / "smears"  # tests never write into the real uploads folder
nmc.CACHE_SECONDS = 0  # tests edit the registry file while running
from app.main import app  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.auth import hash_password  # noqa: E402
from app.models import User, RoleEnum, DoctorProfile, DoctorStatusEnum  # noqa: E402

TRAIT = {"age": 34, "cbc_hb": 11.2, "cbc_mcv": 66, "cbc_mch": 21, "cbc_hba2": 5.1, "cbc_hbf": 0.8}


def synthetic_smear():
    """Pink discs (some elongated) on a pale background, enough for segmentation to find separate cells."""
    from PIL import Image, ImageDraw
    import io as _io
    im = Image.new("RGB", (400, 300), (225, 230, 235))
    d = ImageDraw.Draw(im)
    for i in range(5):
        for j in range(4):
            x, y = 40 + i * 75, 40 + j * 70
            d.ellipse([x - 22, y - (12 if (i + j) % 3 == 0 else 22), x + 22, y + (12 if (i + j) % 3 == 0 else 22)], fill=(200, 120, 140))
            d.ellipse([x - 7, y - 7, x + 7, y + 7], fill=(215, 160, 175))
    buf = _io.BytesIO(); im.save(buf, "PNG")
    return buf.getvalue()


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        db = SessionLocal()
        db.add(User(email="admin@example.com", full_name="Admin", role=RoleEnum.admin,
                    hashed_password=hash_password("Secret#123")))
        db.commit()
        for n, num in (("vdoc", "NMC-V1"), ("vdoc2", "NMC-V2")):  # doctors present in the registry
            u = User(email=f"{n}@example.com", full_name="", role=RoleEnum.doctor, hashed_password=hash_password("Secret#123"))
            db.add(u); db.commit()
            db.add(DoctorProfile(user_id=u.id, nmc_registration_number=num, status=DoctorStatusEnum.verified))
        db.commit()
        db.close()

    def auth(self, email, password="Secret#123"):
        r = self.client.post("/auth/login", json={"identifier": email, "password": password})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def finish(self, challenge):
        r = self.client.post("/auth/verify-otp", json={"challenge_id": challenge["challenge_id"], "otp": challenge["dev_otp"]})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def register(self, email, role, **extra):
        return self.client.post("/auth/register", json={
            "identifier": email, "password": "Secret#123", "full_name": email.split("@")[0], "role": role, **extra})

    def test_predict_uses_full_model_and_explains(self):
        r = self.client.post("/ml/predict", json=TRAIT, headers=self.auth("vdoc@example.com"))
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["model_variant"], "full")
        self.assertEqual(body["predicted_class"], "Minor")
        self.assertAlmostEqual(sum(body["class_probabilities"].values()), 1.0, places=5)
        self.assertEqual(len(body["top_factors"]), 6)
        self.assertFalse(body["clinical_use_allowed"])

    def test_predict_falls_back_to_cbc_only_and_rejects_implausible(self):
        r = self.client.post("/ml/predict", json={**TRAIT, "cbc_hbf": None}, headers=self.auth("vdoc@example.com"))
        self.assertEqual(r.json()["model_variant"], "cbc_only")
        self.assertEqual(self.client.post("/ml/predict", json={**TRAIT, "cbc_mcv": 488}, headers=self.auth("vdoc@example.com")).status_code, 422)

    def test_admin_cannot_self_register(self):
        self.assertEqual(self.register("evil@example.com", "admin").status_code, 403)

    def test_otp_wrong_expired_and_reuse(self):
        ch = self.register("otp@example.com", "patient").json()
        bad = "000000" if ch["dev_otp"] != "000000" else "111111"
        self.assertEqual(self.client.post("/auth/verify-otp", json={"challenge_id": ch["challenge_id"], "otp": bad}).status_code, 400)
        self.assertEqual(self.client.post("/auth/resend-otp", json={"challenge_id": ch["challenge_id"]}).status_code, 429)
        self.finish(ch)
        r = self.client.post("/auth/verify-otp", json={"challenge_id": ch["challenge_id"], "otp": ch["dev_otp"]})
        self.assertEqual(r.status_code, 400)  # single use
        self.assertEqual(self.client.post("/auth/login", json={"identifier": "otp@example.com", "password": "nope"}).status_code, 401)

    def test_login_needs_only_password_no_otp(self):
        self.register("plain@example.com", "patient")
        r = self.client.post("/auth/login", json={"identifier": "plain@example.com", "password": "Secret#123"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("access_token", r.json()); self.assertNotIn("challenge_id", r.json())

    def test_registration_also_requires_otp(self):
        r = self.register("newbie@example.com", "patient")
        self.assertEqual(r.status_code, 201)
        self.assertNotIn("access_token", r.json())
        self.finish(r.json())

    def test_predict_requires_verified_doctor(self):
        self.assertEqual(self.client.post("/ml/predict", json=TRAIT).status_code, 401)
        self.register("p2@example.com", "patient")
        self.assertEqual(self.client.post("/ml/predict", json=TRAIT, headers=self.auth("p2@example.com")).status_code, 403)

    def test_patient_never_sees_model_output(self):
        self.register("p3@example.com", "patient")
        pat = self.auth("p3@example.com")
        created = self.client.post("/patient/cases", json=TRAIT, headers=pat).json()
        for body in (created, self.client.get("/patient/cases", headers=pat).json()[0],
                     self.client.get(f"/patient/cases/{created['id']}/prediction", headers=pat).json()):
            self.assertNotIn("prediction", body)
            self.assertNotIn("class_probabilities", str(body))
            self.assertNotIn("predicted_class", str(body))
            self.assertIsNone(body.get("final_class"))  # nothing until a doctor confirms
            self.assertEqual(body["screening_result"], "abnormal")  # only the coarse flag is exposed

    def test_only_image_is_required_and_extra_fields_stored(self):
        self.register("p3b@example.com", "patient")
        pat = self.auth("p3b@example.com")
        r = self.client.post("/patient/cases", json={}, headers=pat)  # no values at all is accepted
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["screening_result"], "incomplete")
        full = self.client.post("/patient/cases", json={"age": 30, "cbc_hb": 14, "cbc_mcv": 90, "cbc_mch": 30, "cbc_hba2": 2.7, "cbc_hbf": 0.5,
                                                          "weight_kg": 62, "blood_type": "B+", "bp_systolic": 118, "bp_diastolic": 76}, headers=pat).json()
        self.assertEqual((full["weight_kg"], full["blood_type"], full["bp_systolic"]), (62, "B+", 118))
        self.assertEqual(full["screening_result"], "normal")
        self.assertEqual(self.client.post("/patient/cases", json={"blood_type": "Z+"}, headers=pat).status_code, 422)

    def test_report_values_are_read_locally(self):
        self.register("p3c@example.com", "patient")
        pat = self.auth("p3c@example.com")
        img = (__import__("pathlib").Path(__file__).resolve().parents[2] / "test_images" / "sample_cbc_hplc_trait_report.png").read_bytes()
        r = self.client.post("/patient/report/extract", files={"file": ("r.png", img, "image/png")}, headers=pat)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["values"], {"age": 24.0, "cbc_hb": 11.8, "cbc_mcv": 68.5, "cbc_mch": 21.2, "cbc_rdw": 16.8, "cbc_hba2": 5.8, "cbc_hbf": 1.1})
        self.assertEqual(self.client.post("/patient/report/extract", files={"file": ("r.txt", b"hello", "text/plain")}, headers=pat).status_code, 415)
        self.assertEqual(self.client.post("/patient/report/extract", files={"file": ("r.png", img, "image/png")}).status_code, 401)

    def test_nearby_care_parsing_and_privacy(self):
        from app import nearby
        els = [{"lat": 28.67, "lon": 77.44, "tags": {"amenity": "clinic", "name": "B Thalassemia Clinic", "phone": "123"}},
               {"center": {"lat": 28.668, "lon": 77.4539}, "tags": {"amenity": "hospital", "name": "A Haematology Hospital", "addr:street": "Main Rd"}},
               {"lat": 28.6, "lon": 77.4, "tags": {"amenity": "hospital"}},                       # unnamed -> dropped
               {"lat": 28.67, "lon": 77.45, "tags": {"amenity": "clinic", "name": "City Dental Clinic"}}]  # not thalassemia -> dropped
        out = nearby.parse(els, 28.6692, 77.4538)
        self.assertEqual([p["name"] for p in out], ["A Haematology Hospital", "B Thalassemia Clinic"])                    # nearest first
        self.assertEqual(out[0]["kind"], "Hospital")
        self.register("p3d@example.com", "patient")
        pat = self.auth("p3d@example.com")
        seen = {}
        orig = nearby._get_json
        nearby._get_json = lambda req, timeout=30: (seen.setdefault("body", req.data.decode()), {"elements": els})[1]
        try:
            r = self.client.post("/patient/nearby", json={"lat": 28.66923456, "lon": 77.45381234, "radius_km": 5}, headers=pat)
        finally:
            nearby._get_json = orig
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(r.json()["places"]), 2)
        self.assertIn("28.669", seen["body"]); self.assertNotIn("28.66923456", seen["body"])    # coordinates rounded before leaving
        self.assertEqual(self.client.post("/patient/nearby", json={"lat": 999, "lon": 0}, headers=pat).status_code, 422)
        self.assertEqual(self.client.post("/patient/nearby", json={"lat": 1, "lon": 1}).status_code, 401)

    def test_nearby_doctors_slots_and_consultation_flow(self):
        d1, d2 = self.auth("vdoc@example.com"), self.auth("vdoc2@example.com")
        d1_id = self.client.get("/doctor/me", headers=d1).json()["user_id"]
        self.register("p5@example.com", "patient"); pat = self.auth("p5@example.com")
        self.register("p6@example.com", "patient"); pat2 = self.auth("p6@example.com")
        # doctor sets a practice location; only doctors with one are listed, nearest first, bounded by radius
        self.assertEqual(self.client.get("/patient/doctors/nearby?lat=28.67&lon=77.45", headers=pat).json()["doctors"], [])
        r = self.client.put("/doctor/me/location", json={"clinic_name": "C", "city": "Ghaziabad", "latitude": 28.6692, "longitude": 77.4538}, headers=d1)
        self.assertEqual(r.status_code, 200, r.text)
        near = self.client.get("/patient/doctors/nearby?lat=28.67&lon=77.45&radius_km=5", headers=pat).json()["doctors"]
        self.assertEqual([d["user_id"] for d in near], [d1_id]); self.assertLess(near[0]["distance_km"], 2)
        self.assertEqual(self.client.get("/patient/doctors/nearby?lat=19.07&lon=72.87&radius_km=5", headers=pat).json()["doctors"], [])  # Mumbai: too far
        self.assertEqual(self.client.put("/doctor/me/location", json={"latitude": 99, "longitude": 0}, headers=d1).status_code, 422)
        self.assertEqual(self.client.put("/doctor/me/location", json={"latitude": 1, "longitude": 1}, headers=pat).status_code, 403)
        # slots: future, hourly, never Sunday
        slots = self.client.get(f"/patient/doctors/{d1_id}/slots", headers=pat).json()["slots"]
        self.assertTrue(slots); self.assertTrue(all(10 <= int(x[11:13]) < 17 for x in slots))
        case = self.client.post("/patient/cases", json={}, headers=pat).json()
        case2 = self.client.post("/patient/cases", json={}, headers=pat2).json()
        book = lambda h, c, t, mode="video": self.client.post("/patient/appointments", json={"case_id": c["id"], "doctor_id": d1_id, "scheduled_time": t, "mode": mode}, headers=h)
        self.assertEqual(book(pat, case, "2020-01-01T10:00").status_code, 409)           # not an offered slot
        self.assertEqual(book(pat, case, slots[0], None).status_code, 422)               # mode required
        r = book(pat, case, slots[0]); self.assertEqual(r.status_code, 200, r.text); appt = r.json()["appointment_id"]
        self.assertEqual(book(pat2, case2, slots[0]).status_code, 409)                   # slot already taken
        self.assertEqual(book(pat, case, slots[1]).status_code, 409)                     # one open consultation per case
        self.assertNotIn(slots[0], self.client.get(f"/patient/doctors/{d1_id}/slots", headers=pat).json()["slots"])
        mine = self.client.get("/patient/appointments", headers=pat).json()
        self.assertEqual((mine[0]["status"], mine[0]["join_url"]), ("requested", None))  # no video link until confirmed
        self.assertEqual(self.client.get("/patient/appointments", headers=pat2).json(), [])
        # only the booked doctor can answer; another doctor and the patient cannot
        self.assertEqual(self.client.post(f"/doctor/appointments/{appt}/respond", json={"action": "confirm"}, headers=d2).status_code, 404)
        self.assertEqual(self.client.post(f"/doctor/appointments/{appt}/respond", json={"action": "confirm"}, headers=pat).status_code, 403)
        r = self.client.post(f"/doctor/appointments/{appt}/respond", json={"action": "confirm"}, headers=d1).json()
        self.assertEqual(r["status"], "confirmed"); self.assertTrue(r["join_url"].startswith("https://meet.jit.si/MedLucid-"))
        self.assertEqual(self.client.get("/patient/appointments", headers=pat).json()[0]["join_url"], r["join_url"])
        self.assertEqual(self.client.get("/patient/appointments", headers=pat2).json(), [])  # link not visible to others
        # reschedule moves it and frees the old slot
        r = self.client.post(f"/doctor/appointments/{appt}/respond", json={"action": "reschedule", "scheduled_time": slots[3]}, headers=d1).json()
        self.assertTrue(r["scheduled_time"].startswith(slots[3])); self.assertIn(slots[0], self.client.get("/doctor/slots", headers=d1).json()["slots"])
        self.assertEqual(self.client.post(f"/patient/appointments/{appt}/cancel", headers=pat2).status_code, 404)
        self.assertEqual(self.client.post(f"/patient/appointments/{appt}/cancel", headers=pat).status_code, 200)
        self.assertEqual(self.client.post(f"/doctor/appointments/{appt}/respond", json={"action": "confirm"}, headers=d1).status_code, 400)  # already cancelled

    def test_manual_doctor_verification_flow(self):
        import io
        from PIL import Image, ImageDraw, ImageFont
        from app import verification
        from app.config import settings as cfg

        def picture(lines):
            img = Image.new("RGB", (1100, 140 + 70 * len(lines)), "white")
            d = ImageDraw.Draw(img)
            for i, line in enumerate(lines):
                d.text((30, 40 + 70 * i), line, fill="black", font=ImageFont.load_default(size=44))
            buf = io.BytesIO(); img.save(buf, "PNG"); return buf.getvalue()

        old = cfg.doctor_verification
        cfg.doctor_verification = "manual"
        try:
            admin = self.auth("admin@example.com")
            base = {"nmc_registration_number": "DL-7788-2015"}
            self.assertEqual(self.register("noc@example.com", "doctor", **base).status_code, 400)            # council required
            r = self.register("asha@example.com", "doctor", council="Delhi Medical Council", specialty="Hematology", **base)
            self.assertEqual(r.status_code, 201, r.text)                                                        # no registry check in real mode
            token = self.finish(r.json())
            self.assertEqual(self.client.get("/doctor/case-queue", headers=token).status_code, 403)           # pending: no clinical access
            state = self.client.get("/doctor/verification", headers=token).json()
            self.assertEqual((state["status"], state["has_certificate"]), ("pending", False))
            row = next(d for d in self.client.get("/admin/doctors", headers=admin).json() if d["nmc_registration_number"] == "DL-7788-2015")
            pid = row["profile_id"]
            self.assertEqual(self.client.post(f"/admin/doctors/{pid}/approve", json={"checked_register": True}, headers=admin).status_code, 400)  # no certificate yet
            bad = self.client.post("/doctor/verification/documents/certificate", files={"file": ("c.txt", b"hello", "text/plain")}, headers=token)
            self.assertEqual(bad.status_code, 415)
            self.client.post("/doctor/verification/documents/id", files={"file": ("id.png", picture(["Photo ID card"]), "image/png")}, headers=token)
            ok = self.client.post("/doctor/verification/documents/certificate", files={"file": ("c.png", picture(["Delhi Medical Council", "Registration No DL-7788-2015", "Dr Asha Verma"]), "image/png")}, headers=token).json()
            self.assertTrue(ok["has_certificate"] and ok["has_id"])
            self.assertTrue(ok["cert_number_found"], ok); self.assertTrue(ok["cert_name_found"], ok)         # OCR agrees (advisory)
            wrong = self.client.post("/doctor/verification/documents/certificate", files={"file": ("c.png", picture(["Some Other Doctor", "Reg 999"]), "image/png")}, headers=token).json()
            self.assertFalse(wrong["cert_number_found"]); self.assertFalse(wrong["cert_name_found"])          # mismatch is flagged
            self.client.post("/doctor/verification/documents/certificate", files={"file": ("c.png", picture(["Delhi Medical Council", "Registration No DL-7788-2015", "Dr Asha Verma"]), "image/png")}, headers=token)
            # only admins see documents
            self.assertEqual(self.client.get(f"/admin/doctors/{pid}/documents/certificate", headers=token).status_code, 403)
            self.assertEqual(self.client.get(f"/admin/doctors/{pid}/documents/certificate", headers=admin).status_code, 200)
            id_file = next(verification.DOC_DIR.glob("*.png"), None)
            # admin must confirm the register check
            self.assertEqual(self.client.post(f"/admin/doctors/{pid}/approve", json={}, headers=admin).status_code, 400)
            self.assertEqual(self.client.post(f"/admin/doctors/{pid}/approve", json={"checked_register": True, "note": "Found on DMC"}, headers=admin).status_code, 200)
            after = next(d for d in self.client.get("/admin/doctors", headers=admin).json() if d["profile_id"] == pid)
            self.assertEqual((after["status"], after["has_id"], after["has_certificate"]), ("verified", False, True))   # ID photo deleted
            self.assertEqual(self.client.get("/doctor/case-queue", headers=token).status_code, 200)
            self.assertEqual(self.client.post("/doctor/verification/documents/id", files={"file": ("i.png", picture(["x"]), "image/png")}, headers=token).status_code, 400)  # no uploads after approval
        finally:
            cfg.doctor_verification = old

    def test_hbe_alpha_screen_runs_only_with_rdw(self):
        d = self.auth("vdoc@example.com")
        self.assertIsNone(self.client.post("/ml/predict", json=TRAIT, headers=d).json()["screening"])
        normal = {"age": 30, "cbc_hb": 14.7, "cbc_mcv": 88, "cbc_mch": 29.2, "cbc_rdw": 13.1}
        s = self.client.post("/ml/predict", json=normal, headers=d).json()["screening"]
        self.assertEqual(s["predicted_pattern"], "normal")
        self.assertFalse(s["rule_mcv80_or_mch27_positive"])
        s = self.client.post("/ml/predict", json={**TRAIT, "cbc_rdw": 16}, headers=d).json()["screening"]
        self.assertGreater(s["abnormal_probability"], 0.5)
        self.assertAlmostEqual(sum(s["probabilities"].values()), 1.0, places=3)
        self.assertEqual(self.client.post("/ml/predict", json={**normal, "cbc_rdw": 99}, headers=d).status_code, 422)
        info = self.client.get("/ml/model-info").json()
        self.assertEqual(info["screening"]["external_n"], 625)

    def test_smear_model_is_doctor_only_and_detects_cells(self):
        self.assertEqual(self.client.post("/ml/smear", files={"file": ("s.png", synthetic_smear(), "image/png")}).status_code, 401)
        self.register("p9@example.com", "patient")
        self.assertEqual(self.client.post("/ml/smear", files={"file": ("s.png", synthetic_smear(), "image/png")}, headers=self.auth("p9@example.com")).status_code, 403)
        d = self.auth("vdoc@example.com")
        r = self.client.post("/ml/smear", files={"file": ("s.png", synthetic_smear(), "image/png")}, headers=d)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual((body["mode"], body["cells_analysed"]), ("smear", 20))
        self.assertEqual(sum(body["counts"].values()), 20)
        self.assertFalse(body["clinical_use_allowed"])
        self.assertTrue(body["overlay_jpeg"])
        self.assertEqual(self.client.post("/ml/smear", files={"file": ("x.png", b"not an image", "image/png")}, headers=d).status_code, 422)
        info = self.client.get("/ml/smear-model-info").json()
        self.assertIn("test", info); self.assertIn("warning", info)

    def test_smear_and_screening_results_reach_only_the_doctor(self):
        self.register("p10@example.com", "patient"); pat = self.auth("p10@example.com")
        self.register("p11@example.com", "patient"); other = self.auth("p11@example.com")
        d1, d2 = self.auth("vdoc@example.com"), self.auth("vdoc2@example.com")
        d1_id = self.client.get("/doctor/me", headers=d1).json()["user_id"]
        case = self.client.post("/patient/cases", json={**TRAIT, "cbc_rdw": 16}, headers=pat).json()
        self.assertNotIn("screening", case); self.assertNotIn("cbc_rdw", case)            # the patient never gets the screen
        # a report photo is stored but not analysed; a smear photo is stored AND analysed
        r = self.client.post(f"/patient/cases/{case['id']}/smear", files={"file": ("s.png", synthetic_smear(), "image/png")}, data={"kind": "report"}, headers=pat).json()
        self.assertEqual((r["has_smear"], r["analysed"]), (True, False))
        self.assertEqual(self.client.get(f"/doctor/cases/{case['id']}/smear-analysis", headers=d1).status_code, 404)
        r = self.client.post(f"/patient/cases/{case['id']}/smear", files={"file": ("s.png", synthetic_smear(), "image/png")}, data={"kind": "smear"}, headers=pat).json()
        self.assertTrue(r["analysed"], r)
        bad = self.client.post(f"/patient/cases/{case['id']}/smear", files={"file": ("s.png", synthetic_smear(), "image/png")}, data={"kind": "weird"}, headers=pat)
        self.assertEqual(bad.status_code, 422)
        # no patient endpoint returns the analysis
        for path in (f"/patient/cases/{case['id']}/prediction", "/patient/cases"):
            self.assertNotIn("overlay_jpeg", str(self.client.get(path, headers=pat).json()))
        self.assertEqual(self.client.get(f"/patient/cases/{case['id']}/smear-analysis", headers=pat).status_code, 404)
        self.client.post("/patient/appointments", json={"case_id": case["id"], "doctor_id": d1_id}, headers=pat)
        a = self.client.get(f"/doctor/cases/{case['id']}/smear-analysis", headers=d1)
        self.assertEqual(a.status_code, 200, a.text)
        self.assertEqual(a.json()["cells_analysed"], 20); self.assertTrue(a.json()["overlay_jpeg"])
        detail = self.client.get(f"/doctor/cases/{case['id']}", headers=d1).json()
        self.assertEqual(detail["cbc_rdw"], 16)
        self.assertIn(detail["screening"]["predicted_pattern"], ["alpha_possible", "hbe_trait", "other_thal"])
        self.assertEqual(self.client.get(f"/doctor/cases/{case['id']}/smear-analysis", headers=d2).status_code, 403)   # assigned to d1
        # a lab report mislabelled as a smear is not run through the cell CNN
        rep = (__import__("pathlib").Path(__file__).resolve().parents[2] / "test_images" / "sample_cbc_hplc_trait_report.png").read_bytes()
        r = self.client.post(f"/patient/cases/{case['id']}/smear", files={"file": ("r.png", rep, "image/png")}, data={"kind": "smear"}, headers=pat).json()
        self.assertFalse(r["analysed"]); self.assertIn("lab report", r["note"])
        self.assertEqual(self.client.get(f"/doctor/cases/{case['id']}/smear-analysis", headers=d1).status_code, 404)   # old analysis dropped with the old image
        # an image with no cells is still saved for the doctor, with a note instead of an error
        case2 = self.client.post("/patient/cases", json={}, headers=other).json()
        from PIL import Image as _I; import io as _io
        blank = _io.BytesIO(); _I.new("RGB", (200, 200), (240, 240, 240)).save(blank, "PNG")
        r = self.client.post(f"/patient/cases/{case2['id']}/smear", files={"file": ("b.png", blank.getvalue(), "image/png")}, data={"kind": "smear"}, headers=other).json()
        self.assertEqual((r["has_smear"], r["analysed"]), (True, False)); self.assertTrue(r["note"])

    def test_genny_always_tells_user_to_consult_doctor(self):
        from app import healthbot
        self.assertTrue(healthbot.CONSULT.search("Please consult a doctor."))
        self.assertFalse(healthbot.CONSULT.search("Drink water and rest."))
        self.assertIn("consult a doctor", healthbot.SYSTEM_PROMPT)

    def test_doctor_cannot_touch_case_assigned_to_another(self):
        self.register("p4@example.com", "patient")
        case = self.client.post("/patient/cases", json=TRAIT, headers=self.auth("p4@example.com")).json()
        d1, d2 = self.auth("vdoc@example.com"), self.auth("vdoc2@example.com")
        d1_id = self.client.get("/doctor/me", headers=d1).json()["user_id"]
        self.client.post("/patient/appointments", json={"case_id": case["id"], "doctor_id": d1_id}, headers=self.auth("p4@example.com"))
        self.assertEqual(self.client.get(f"/doctor/cases/{case['id']}", headers=d2).status_code, 403)
        self.assertEqual(self.client.post(f"/doctor/cases/{case['id']}/decision", json={"decision": "accept"}, headers=d2).status_code, 403)
        self.assertEqual(self.client.get(f"/doctor/cases/{case['id']}", headers=d1).status_code, 200)

    def test_reject_keeps_case_open_and_is_not_a_disagreement(self):
        self.register("p5@example.com", "patient")
        case = self.client.post("/patient/cases", json=TRAIT, headers=self.auth("p5@example.com")).json()
        d = self.auth("vdoc@example.com")
        before = self.client.get("/doctor/trust-score", headers=d).json()["total_reviewed"]
        self.assertEqual(self.client.post(f"/doctor/cases/{case['id']}/decision", json={"decision": "reject"}, headers=d).status_code, 200)
        detail = self.client.get(f"/doctor/cases/{case['id']}", headers=d).json()
        self.assertEqual((detail["status"], detail["final_class"]), ("under_review", None))
        self.assertEqual(self.client.get("/doctor/trust-score", headers=d).json()["total_reviewed"], before)

    def test_doctor_signup_checks_nmc_registry(self):
        r = self.register("fake@example.com", "doctor", nmc_registration_number="NMC-NOPE")
        self.assertEqual(r.status_code, 400); self.assertIn("not found", r.json()["detail"])
        r = self.client.post("/auth/register", json={"identifier": "m@example.com", "password": "Secret#123", "full_name": "Somebody Else",
                                                     "role": "doctor", "nmc_registration_number": "nmc-t1"})
        self.assertEqual(r.status_code, 400); self.assertIn("different name", r.json()["detail"])
        r = self.client.post("/auth/register", json={"identifier": "g@example.com", "password": "Secret#123", "full_name": "Gone Doctor",
                                                     "role": "doctor", "nmc_registration_number": "NMC-T2"})
        self.assertEqual(r.status_code, 400); self.assertIn("not active", r.json()["detail"])
        self.assertEqual(self.register("dup1@example.com", "doctor", nmc_registration_number="NMC-T3").status_code, 201)
        r = self.register("dup@example.com", "doctor", nmc_registration_number="NMC-T3")
        self.assertEqual(r.status_code, 400); self.assertIn("already registered", r.json()["detail"])

    def test_doctor_details_are_stored_and_access_is_checked_live(self):
        r = self.register("temp@example.com", "doctor", nmc_registration_number="NMC-T9")
        self.assertEqual(r.status_code, 201)
        db = SessionLocal()
        u = db.query(User).filter(User.email == "temp@example.com").first()
        self.assertEqual(u.full_name, "Temp Doc")                           # official name stored
        self.assertEqual(u.doctor_profile.specialty, "Hematology")           # specialty + council stored
        self.assertEqual(u.doctor_profile.council, "T")
        self.assertNotEqual(u.hashed_password, "Secret#123"); self.assertTrue(u.hashed_password.startswith("$2"))  # bcrypt hash only
        db.close()
        h = self.auth("temp@example.com")
        me = self.client.get("/doctor/me", headers=h).json()
        self.assertEqual((me["full_name"], me["council"]), ("Temp Doc", "T"))
        # removed from the registry -> access disappears immediately, stored record stays
        original = Path(_registry).read_text()
        Path(_registry).write_text(original.replace("NMC-T9,Temp Doc,T,active\n", ""))
        try:
            self.assertEqual(self.client.get("/doctor/me", headers=h).status_code, 403)
        finally:
            Path(_registry).write_text(original)
        self.assertEqual(self.client.get("/doctor/me", headers=h).status_code, 200)

    def test_admin_users_view_has_details_but_no_passwords(self):
        self.register("seen@example.com", "patient")
        admin = self.auth("admin@example.com")
        rows = self.client.get("/admin/users", headers=admin).json()
        me = next(r for r in rows if r["email"] == "seen@example.com")
        self.assertEqual((me["role"], me["full_name"]), ("patient", "seen"))
        self.assertTrue(any(r["role"] == "doctor" and r["nmc_number"] for r in rows))
        self.assertNotIn("password", str(rows).lower())
        self.assertEqual(self.client.get("/admin/users", headers=self.auth("vdoc@example.com")).status_code, 403)

    def test_admin_can_revoke_and_restore(self):
        admin = self.auth("admin@example.com")
        d = self.auth("vdoc2@example.com")
        pid = next(x for x in self.client.get("/admin/doctors", headers=admin).json() if x["email"] == "vdoc2@example.com")["profile_id"]
        self.client.post(f"/admin/doctors/{pid}/reject", headers=admin)
        self.assertEqual(self.client.get("/doctor/me", headers=d).status_code, 403)
        self.client.post(f"/admin/doctors/{pid}/approve", headers=admin)
        self.assertEqual(self.client.get("/doctor/me", headers=d).status_code, 200)

    def test_password_policy(self):
        for bad, word in [("Sh0rt!A", None), ("alllowercase1!", "uppercase"), ("ALLUPPERCASE1!", "lowercase"),
                          ("NoNumbers!!", "number"), ("NoSpecial123", "special"), ("Has Space1!x", "spaces"),
                          ("Newbie#2024x", "email name")]:
            r = self.client.post("/auth/register", json={"identifier": "newbie2@example.com" if word != "email name" else "newbie@example.com",
                                                         "password": bad, "full_name": "N", "role": "patient"})
            self.assertEqual(r.status_code, 422, bad)
            if word:
                self.assertIn(word, r.text)
        ok = self.client.post("/auth/register", json={"identifier": "okpw@example.com", "password": "Str0ng#Pass", "full_name": "N", "role": "patient"})
        self.assertEqual(ok.status_code, 201, ok.text)

    def test_phone_number_as_identifier(self):
        from app import otp
        sent = []
        base = {"password": "Str0ng#Pass", "full_name": "P", "role": "patient"}
        self.assertEqual(self.client.post("/auth/register", json={**base, "identifier": "12345"}).status_code, 422)
        self.assertEqual(self.client.post("/auth/register", json={**base, "identifier": "not an email"}).status_code, 422)
        # SMS not configured -> phone signup refused, no account created
        self.assertEqual(self.client.post("/auth/register", json={**base, "identifier": "98765 43210"}).status_code, 400)
        otp.settings.sms_gateway_url = "http://phone.invalid"
        orig = otp._send_sms_gateway
        otp._send_sms_gateway = lambda user, body: sent.append((user.phone, body))
        try:
            r = self.client.post("/auth/register", json={**base, "identifier": "98765 43210"})
            self.assertEqual(r.status_code, 201, r.text)
            self.assertEqual(r.json()["channel"], "sms"); self.assertEqual(sent[-1][0], "+919876543210")
            self.finish(r.json())
            self.assertEqual(self.client.post("/auth/register", json={**base, "identifier": "+91 98765-43210"}).status_code, 400)  # same number
            # log in with the number (different formats), code goes by SMS
            for typed in ("9876543210", "+919876543210", "98765 43210"):
                r = self.client.post("/auth/login", json={"identifier": typed, "password": "Str0ng#Pass"})
                self.assertEqual(r.status_code, 200, r.text); self.assertIn("access_token", r.json())
            self.assertEqual(self.client.post("/auth/login", json={"identifier": "9876543210", "password": "wrong"}).status_code, 401)
            # forgot/reset with the number
            fp = self.client.post("/auth/forgot-password", json={"identifier": "9876543210"}).json()
            self.assertEqual(fp["channel"], "sms")
            ok = self.client.post("/auth/reset-password", json={"challenge_id": fp["challenge_id"], "otp": fp["dev_otp"], "new_password": "Another#Pw1"})
            self.assertEqual(ok.status_code, 200, ok.text)
            self.assertEqual(self.client.post("/auth/login", json={"identifier": "9876543210", "password": "Another#Pw1"}).status_code, 200)
        finally:
            otp._send_sms_gateway = orig
            otp.settings.sms_gateway_url = ""

    def test_forgot_password_flow(self):
        self.register("forgot@example.com", "patient")
        gen = self.client.post("/auth/forgot-password", json={"identifier": "nobody@example.com"})
        real = self.client.post("/auth/forgot-password", json={"identifier": "forgot@example.com"})
        self.assertEqual(gen.status_code, 200); self.assertEqual(real.status_code, 200)
        self.assertEqual(set(gen.json()) , set(real.json()))                      # same shape for unknown and known emails
        self.assertEqual(real.json()["sent_to"], gen.json()["sent_to"])
        ch = real.json()
        new = "Brand#New9pw"
        bad = self.client.post("/auth/reset-password", json={"challenge_id": ch["challenge_id"], "otp": "000000" if ch["dev_otp"] != "000000" else "111111", "new_password": new})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.post("/auth/reset-password", json={"challenge_id": ch["challenge_id"], "otp": ch["dev_otp"], "new_password": "weak"}).status_code, 422)
        # a login code must not work for resetting, and a reset code must not work for login
        login_ch = self.register("forgot2@example.com", "patient").json()  # a signup code (purpose "login")
        self.assertEqual(self.client.post("/auth/reset-password", json={"challenge_id": login_ch["challenge_id"], "otp": login_ch["dev_otp"], "new_password": new}).status_code, 400)
        self.assertEqual(self.client.post("/auth/verify-otp", json={"challenge_id": ch["challenge_id"], "otp": ch["dev_otp"]}).status_code, 400)
        ok = self.client.post("/auth/reset-password", json={"challenge_id": ch["challenge_id"], "otp": ch["dev_otp"], "new_password": new})
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(self.client.post("/auth/login", json={"identifier": "forgot@example.com", "password": "Secret#123"}).status_code, 401)  # old password dead
        self.assertEqual(self.client.post("/auth/login", json={"identifier": "forgot@example.com", "password": new}).status_code, 200)
        self.assertEqual(self.client.post("/auth/reset-password", json={"challenge_id": ch["challenge_id"], "otp": ch["dev_otp"], "new_password": new}).status_code, 400)  # single use

    def test_smear_upload_rules_and_access(self):
        from app import uploads
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
        self.register("img@example.com", "patient"); self.register("img2@example.com", "patient")
        pat, other = self.auth("img@example.com"), self.auth("img2@example.com")
        d1, d2 = self.auth("vdoc@example.com"), self.auth("vdoc2@example.com")
        case = self.client.post("/patient/cases", json=TRAIT, headers=pat).json()
        self.assertFalse(case["has_smear"])
        up = lambda data, name="s.png", h=pat, cid=case["id"]: self.client.post(f"/patient/cases/{cid}/smear", files={"file": (name, data, "image/png")}, headers=h)
        self.assertEqual(up(b"<svg onload=alert(1)>", "x.png").status_code, 415)          # content sniffed, not trusted by name
        self.assertEqual(up(b"%PDF-1.4 fake", "x.png").status_code, 415)
        self.assertEqual(up(png + b"0" * (uploads.MAX_BYTES + 1)).status_code, 413)
        self.assertEqual(up(png, h=other).status_code, 404)                                # someone else's case
        self.assertEqual(up(png).status_code, 200)
        self.assertEqual(up(b"\xff\xd8\xff" + b"0" * 64, "s.jpg").status_code, 200)    # replace with a JPEG
        self.assertTrue(self.client.get("/patient/cases", headers=pat).json()[0]["has_smear"])
        self.assertEqual(self.client.get(f"/patient/cases/{case['id']}/smear", headers=pat).headers["content-type"], "image/jpeg")
        self.assertEqual(self.client.get(f"/patient/cases/{case['id']}/smear", headers=other).status_code, 404)
        self.assertEqual(self.client.get(f"/doctor/cases/{case['id']}/smear", headers=d1).status_code, 200)  # open queue
        self.client.post("/patient/appointments", json={"case_id": case["id"], "doctor_id": self.client.get("/doctor/me", headers=d1).json()["user_id"]}, headers=pat)
        self.assertEqual(self.client.get(f"/doctor/cases/{case['id']}/smear", headers=d2).status_code, 403)  # now assigned to d1
        self.assertEqual(self.client.get(f"/doctor/cases/{case['id']}/smear").status_code, 401)

    def test_followup_updates_reach_the_doctor(self):
        self.register("fu@example.com", "patient")
        pat, d = self.auth("fu@example.com"), self.auth("vdoc@example.com")
        case = self.client.post("/patient/cases", json=TRAIT, headers=pat).json()
        did = self.client.get("/doctor/me", headers=d).json()["user_id"]
        self.client.post("/patient/appointments", json={"case_id": case["id"], "doctor_id": did}, headers=pat)
        self.client.post("/patient/status-updates", json={"case_id": case["id"], "update_text": "Feeling tired since the transfusion"}, headers=pat)
        self.assertEqual(self.client.get("/doctor/status-updates/unread", headers=d).json()["by_case"], {str(case["id"]): 1})
        ups = self.client.get(f"/doctor/cases/{case['id']}/updates", headers=d).json()
        self.assertEqual(ups[0]["text"], "Feeling tired since the transfusion")
        self.assertEqual(self.client.get("/doctor/status-updates/unread", headers=d).json()["total"], 0)  # marked seen
        self.assertTrue(self.client.get(f"/patient/cases/{case['id']}/updates", headers=pat).json()[0]["seen_by_doctor"])

    def test_health_bot_rules(self):
        import json, threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from app import healthbot
        seen = {}

        class Fake(BaseHTTPRequestHandler):  # stands in for the AI provider
            def do_POST(self):
                seen["path"], seen["key"], seen["ver"] = self.path, self.headers.get("x-api-key"), self.headers.get("anthropic-version")
                seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                out = json.dumps({"content": [{"type": "text", "text": "Possible: viral fever. This is not a diagnosis."}]}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)
            def log_message(self, *a): pass

        srv = HTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.register("bot@example.com", "patient")
        pat, doc = self.auth("bot@example.com"), self.auth("vdoc@example.com")
        self.assertEqual(self.client.post("/patient/chat", json={"message": "fever"}).status_code, 401)
        self.assertEqual(self.client.post("/patient/chat", json={"message": "fever"}, headers=doc).status_code, 403)   # patients only
        self.assertEqual(self.client.post("/patient/chat", json={"message": "fever"}, headers=pat).status_code, 503)   # no key yet
        old = (healthbot.settings.anthropic_api_key, healthbot.settings.anthropic_base_url, healthbot.settings.healthbot_messages_per_10min)
        healthbot.settings.anthropic_api_key, healthbot.settings.anthropic_base_url = "test-key", f"http://127.0.0.1:{srv.server_port}"
        healthbot.settings.healthbot_messages_per_10min = 4
        try:
            r = self.client.post("/patient/chat", json={"message": "I have fever and headache for 2 days"}, headers=pat)
            self.assertEqual(r.status_code, 200, r.text); self.assertIn("viral fever", r.json()["reply"]); self.assertFalse(r.json()["emergency"])
            self.assertEqual((seen["path"], seen["key"], seen["ver"]), ("/v1/messages", "test-key", "2023-06-01"))
            self.assertIn("ONLY discuss health", seen["body"]["system"])                      # the restriction is in OUR system prompt
            self.assertEqual(seen["body"]["messages"][-1], {"role": "user", "content": "I have fever and headache for 2 days"})
            r = self.client.post("/patient/chat", json={"message": "I have chest pain"}, headers=pat)
            self.assertTrue(r.json()["emergency"]); self.assertIn("112", r.json()["reply"])  # fixed emergency notice
            self.assertEqual(len(seen["body"]["messages"]), 3)                                # server-kept history was sent
            self.assertEqual(len(self.client.get("/patient/chat", headers=pat).json()["messages"]), 4)
            self.assertEqual(self.client.post("/patient/chat", json={"message": "x" * 1001}, headers=pat).status_code, 400)
            self.assertEqual(self.client.post("/patient/chat", json={"message": "   "}, headers=pat).status_code, 400)
            self.client.post("/patient/chat", json={"message": "headache again"}, headers=pat)
            self.client.post("/patient/chat", json={"message": "and nausea"}, headers=pat)
            self.assertEqual(self.client.post("/patient/chat", json={"message": "one more"}, headers=pat).status_code, 429)  # rate limit
            self.client.delete("/patient/chat", headers=pat)
            self.assertEqual(self.client.get("/patient/chat", headers=pat).json()["messages"], [])
        finally:
            healthbot.settings.anthropic_api_key, healthbot.settings.anthropic_base_url, healthbot.settings.healthbot_messages_per_10min = old
            srv.shutdown()

    def test_health_bot_openai_compatible_provider(self):
        import json, threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from app import healthbot
        seen = {}

        class Fake(BaseHTTPRequestHandler):
            def do_POST(self):
                seen["path"], seen["auth"] = self.path, self.headers.get("Authorization")
                seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                out = json.dumps({"choices": [{"message": {"role": "assistant", "content": "Try rest and fluids."}}]}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)
            def log_message(self, *a): pass

        srv = HTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.register("bot2@example.com", "patient"); pat = self.auth("bot2@example.com")
        st = healthbot.settings
        old = (st.healthbot_provider, st.healthbot_api_key, st.healthbot_base_url, st.healthbot_model)
        st.healthbot_provider, st.healthbot_api_key, st.healthbot_base_url, st.healthbot_model = "openai", "k", f"http://127.0.0.1:{srv.server_port}/openai/v1", "some-model"
        try:
            r = self.client.post("/patient/chat", json={"message": "sore throat"}, headers=pat)
            self.assertEqual(r.status_code, 200, r.text); self.assertEqual(r.json()["reply"], "Try rest and fluids.\n\n🩺 Please consult a doctor for confirmation.")
            self.assertEqual((seen["path"], seen["auth"]), ("/openai/v1/chat/completions", "Bearer k"))
            self.assertEqual(seen["body"]["messages"][0]["role"], "system"); self.assertIn("ONLY discuss health", seen["body"]["messages"][0]["content"])
            self.assertEqual(seen["body"]["model"], "some-model")
            st.healthbot_model = ""                                                       # model is mandatory for this provider
            self.assertFalse(healthbot.configured())
        finally:
            st.healthbot_provider, st.healthbot_api_key, st.healthbot_base_url, st.healthbot_model = old
            srv.shutdown()

    def test_clinix_scoping_and_safety(self):
        from app import clinix
        # a hostile filter coming back from the AI is reduced to safe, typed values
        f = clinix.sanitize({"entity": "patients", "classes": ["Major", "DROP TABLE"], "limit": 9999, "name_contains": "x" * 500,
                             "sort": "'; --", "status": ["confirmed", "bogus"], "region": "Mars", "days": "abc"}, "doctor")
        self.assertEqual((f["entity"], f["classes"], f["limit"], f["sort"], f["status"]), ("cases", ["Major"], 25, "newest", ["confirmed"]))
        self.assertNotIn("region", f); self.assertNotIn("days", f); self.assertEqual(len(f["name_contains"]), 60)
        self.assertEqual(clinix.keyword_parse("urgent rural cases this week")["region"], "Rural")
        self.register("cx@example.com", "patient"); pat = self.auth("cx@example.com")
        case = self.client.post("/patient/cases", json={**TRAIT, "region": "Rural"}, headers=pat).json()
        d1, d2, admin = self.auth("vdoc@example.com"), self.auth("vdoc2@example.com"), self.auth("admin@example.com")
        did = self.client.get("/doctor/me", headers=d1).json()["user_id"]
        self.client.post("/patient/appointments", json={"case_id": case["id"], "doctor_id": did}, headers=pat)
        self.assertEqual(self.client.get("/clinix/actions", headers=pat).status_code, 403)       # patients have no Clinix
        self.assertEqual(self.client.get("/clinix/actions").status_code, 401)
        ids = lambda r: [c["id"] for c in r.json()["items"]]
        mine = self.client.post("/clinix/query", json={"action": "awaiting"}, headers=d1)
        theirs = self.client.post("/clinix/query", json={"action": "awaiting"}, headers=d2)
        self.assertIn(case["id"], ids(mine)); self.assertNotIn(case["id"], ids(theirs))         # d2 cannot see d1's case
        by_name = self.client.post("/clinix/query", json={"text": "cases for cx"}, headers=d2)   # even by searching its patient's name
        self.assertNotIn(case["id"], ids(by_name))
        self.assertIn(case["id"], ids(self.client.post("/clinix/query", json={"action": "waiting"}, headers=admin)))  # admin sees all
        self.assertEqual(self.client.post("/clinix/query", json={"action": "nope"}, headers=d1).status_code, 400)
        self.assertEqual(self.client.post("/clinix/query", json={"text": "tell me a joke"}, headers=d1).json()["kind"], "text")  # off-topic refused
        users = self.client.post("/clinix/query", json={"action": "patients"}, headers=admin).json()
        self.assertEqual(users["kind"], "users"); self.assertNotIn("password", str(users).lower())
        self.assertEqual(self.client.post("/clinix/query", json={"action": "patients"}, headers=d1).status_code, 400)  # admin-only action
        self.assertEqual(self.client.post("/clinix/query", json={"action": "mystats"}, headers=d1).json()["kind"], "stats")
        self.assertEqual(self.client.post("/clinix/query", json={"action": "summary"}, headers=admin).json()["kind"], "stats")

    def test_admin_sees_history_chats_and_analytics(self):
        self.register("hist@example.com", "patient"); pat = self.auth("hist@example.com")
        d, admin = self.auth("vdoc@example.com"), self.auth("admin@example.com")
        case = self.client.post("/patient/cases", json=TRAIT, headers=pat).json()
        self.client.post(f"/doctor/cases/{case['id']}/decision", json={"decision": "accept"}, headers=d)
        self.client.post("/clinix/query", json={"action": "urgent"}, headers=d)
        acts = self.client.get("/admin/activity?limit=300", headers=admin).json()
        mine = [a["action"] for a in acts if a["case_id"] == case["id"]]
        self.assertIn("case_created", mine); self.assertIn("decision_accept", mine)
        self.assertTrue(any(a["action"] == "login" for a in acts)); self.assertTrue(any(a["action"] == "signup" for a in acts))
        self.assertEqual([a["action"] for a in self.client.get(f"/admin/activity?q={case['id']}", headers=admin).json()][-1], "case_created")
        wild = self.client.get("/admin/activity?action=decision_*", headers=admin).json()
        self.assertTrue(wild and all(w["action"].startswith("decision_") for w in wild))   # tile click: "all decisions"
        chats = self.client.get("/admin/chats", headers=admin).json()
        cx = next(c for c in chats if c["bot"] == "clinix")
        self.assertEqual([m["role"] for m in self.client.get(f"/admin/chats/{cx['user_id']}/clinix", headers=admin).json()][:2], ["user", "assistant"])
        an = self.client.get("/admin/analytics", headers=admin).json()
        self.assertEqual(len(an["daily"]["cases"]), 14); self.assertGreaterEqual(an["totals"]["cases"], 1)
        self.assertIn("accept", an["by_decision"]); self.assertTrue(an["doctors"])
        detail = self.client.get(f"/admin/cases/{case['id']}", headers=admin).json()
        self.assertEqual(detail["decisions"][0]["decision"], "accept"); self.assertTrue(detail["events"])
        for path in ("/admin/analytics", "/admin/activity", "/admin/chats", "/admin/cases", f"/admin/cases/{case['id']}", "/admin/users"):
            self.assertEqual(self.client.get(path, headers=d).status_code, 403, path)           # doctors cannot see admin data
            self.assertEqual(self.client.get(path, headers=pat).status_code, 403, path)

    def test_model_info_reports_both_models(self):
        r = self.client.get("/ml/model-info")
        self.assertEqual(r.status_code, 200, r.text)
        models = r.json()["models"]
        self.assertIn("not_evaluated", models["full"]["external_bangladesh"])
        self.assertIn("Rural", models["cbc_only"]["fairness_by_residence"])

    def test_full_screening_flow(self):
        self.assertEqual(self.register("pat@example.com", "patient").status_code, 201)
        self.assertEqual(self.register("doc@example.com", "doctor", nmc_registration_number="NMC-T1").status_code, 201)
        patient, doctor, admin = self.auth("pat@example.com"), self.auth("doc@example.com"), self.auth("admin@example.com")

        case = self.client.post("/patient/cases", json={**TRAIT, "region": "Rural"}, headers=patient).json()
        self.assertEqual(case["status"], "predicted")
        self.assertNotIn("prediction", case)
        self.assertEqual(len(self.client.get("/patient/cases", headers=patient).json()), 1)

        self.assertEqual(self.client.get("/doctor/case-queue", headers=doctor).status_code, 200)  # registry check passed at signup

        queue = self.client.get("/doctor/case-queue", headers=doctor).json()
        self.assertIn(case["id"], [c["id"] for c in queue])
        self.assertEqual(self.client.post(f"/doctor/cases/{case['id']}/decision",
                                          json={"decision": "modify"}, headers=doctor).status_code, 400)
        self.assertEqual(self.client.get(f"/doctor/cases/{case['id']}", headers=doctor).json()["prediction"]["predicted_class"], "Minor")
        r = self.client.post(f"/doctor/cases/{case['id']}/decision", json={"decision": "accept"}, headers=doctor)
        self.assertEqual(r.status_code, 200, r.text)

        detail = self.client.get(f"/doctor/cases/{case['id']}", headers=doctor).json()
        self.assertEqual((detail["status"], detail["final_class"]), ("confirmed", "Minor"))
        trust = self.client.get("/doctor/trust-score", headers=doctor).json()
        self.assertEqual(trust["by_predicted_class"]["Minor"], {"reviewed": 1, "agreement_rate": 1.0})


if __name__ == "__main__":
    unittest.main()

