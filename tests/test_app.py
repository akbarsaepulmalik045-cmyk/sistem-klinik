"""Pengujian otomatis Sistem Informasi Klinik (black-box lewat Flask test client).

Jalankan:  python -m unittest test_app.py -v
"""
import os, re, sqlite3, tempfile, unittest

os.environ.update(
    SECRET_KEY="k" * 64,
    ADMIN_PASSWORD="AdminPass#123",
    USER_USERNAME="staf",
    USER_PASSWORD="UserPass#123",
    DATABASE_PATH=os.path.join(tempfile.mkdtemp(), "test.db"),
)
import app as klinik  # noqa: E402

PASIEN = {"medical_record": "RM001", "name": "Budi", "birth_date": "2000-01-01",
          "gender": "Laki-laki", "phone": "081234", "address": "Purwakarta"}


def token(client, path="/login"):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def login(client, user, pw):
    return client.post("/login", data={"username": user, "password": pw,
                                       "csrf_token": token(client)})


class KlinikTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = klinik.app.test_client()
        cls.user = klinik.app.test_client()
        cls.admin_login = login(cls.admin, "admin", "AdminPass#123")
        login(cls.user, "staf", "UserPass#123")
        cls.t = token(cls.admin, "/")

    # --- Authentication ---
    def test_01_tanpa_login_dialihkan(self):
        r = klinik.app.test_client().get("/")
        self.assertEqual((r.status_code, r.headers["Location"]), (302, "/login"))

    def test_02_login_benar(self):
        self.assertEqual(self.admin_login.status_code, 302)
        self.assertEqual(self.admin_login.headers["Location"], "/")

    def test_03_login_salah(self):
        r = login(klinik.app.test_client(), "admin", "salah")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Username atau password salah", r.get_data(as_text=True))

    def test_04_login_tanpa_csrf_ditolak(self):
        r = klinik.app.test_client().post("/login", data={"username": "admin", "password": "x"})
        self.assertEqual(r.status_code, 400)

    def test_05_sql_injection_login_gagal(self):
        r = login(klinik.app.test_client(), "admin' OR '1'='1", "x")
        self.assertIn("Username atau password salah", r.get_data(as_text=True))

    def test_06_password_disimpan_hash(self):
        con = sqlite3.connect(klinik.DATABASE)
        hashes = [row[0] for row in con.execute("SELECT password_hash FROM users")]
        con.close()
        self.assertTrue(hashes and all(h.startswith(("scrypt:", "pbkdf2:")) for h in hashes))
        self.assertFalse(any("Pass#123" in h for h in hashes))

    def test_07_cookie_sesi_aman(self):
        cookie = self.admin_login.headers.get("Set-Cookie", "")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertEqual(klinik.app.config["PERMANENT_SESSION_LIFETIME"], 1800)

    # --- Authorization / RBAC ---
    def test_08_user_dilarang_halaman_admin(self):
        self.assertEqual(self.user.get("/admin").status_code, 403)

    def test_09_user_dilarang_form_tambah(self):
        self.assertEqual(self.user.get("/patients/add").status_code, 403)

    def test_10_user_dilarang_post_tambah(self):
        r = self.user.post("/patients/add", data={**PASIEN, "csrf_token": token(self.user, "/")})
        self.assertEqual(r.status_code, 403)

    def test_11_user_boleh_melihat(self):
        for path in ("/", "/patients", "/doctors", "/appointments"):
            self.assertEqual(self.user.get(path).status_code, 200, path)

    def test_12_admin_boleh_halaman_admin(self):
        self.assertEqual(self.admin.get("/admin").status_code, 200)

    # --- CSRF, XSS, header ---
    def test_13_post_tanpa_csrf_ditolak(self):
        self.assertEqual(self.admin.post("/patients/add", data=PASIEN).status_code, 400)

    def test_14_xss_di_escape(self):
        data = {**PASIEN, "medical_record": "RM-XSS", "name": "<script>alert(1)</script>", "csrf_token": self.t}
        self.assertEqual(self.admin.post("/patients/add", data=data).status_code, 302)
        html = self.admin.get("/patients").get_data(as_text=True)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>alert", html)

    def test_15_header_keamanan(self):
        h = self.admin.get("/").headers
        self.assertEqual(h["X-Frame-Options"], "DENY")
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertEqual(h["Cache-Control"], "no-store")
        self.assertIn("default-src 'self'", h["Content-Security-Policy"])

    # --- CRUD ---
    def test_16_crud_dan_validasi(self):
        a, t = self.admin, self.t
        self.assertEqual(a.post("/patients/add", data={**PASIEN, "csrf_token": t}).status_code, 302)
        dup = a.post("/patients/add", data={**PASIEN, "csrf_token": t})
        self.assertIn("sudah digunakan", dup.get_data(as_text=True))
        kosong = a.post("/patients/add", data={**PASIEN, "medical_record": "RM9", "name": "", "csrf_token": t})
        self.assertIn("wajib diisi", kosong.get_data(as_text=True))

        dokter = {"doctor_code": "D01", "name": "dr. Ani", "specialty": "Umum", "phone": "0811", "csrf_token": t}
        self.assertEqual(a.post("/doctors/add", data=dokter).status_code, 302)

        con = sqlite3.connect(klinik.DATABASE)
        pid = con.execute("SELECT id FROM patients WHERE medical_record='RM001'").fetchone()[0]
        did = con.execute("SELECT id FROM doctors WHERE doctor_code='D01'").fetchone()[0]
        con.close()

        jadwal = {"patient_id": pid, "doctor_id": did, "visit_date": "2026-12-20",
                  "visit_time": "09:00", "complaint": "Demam", "csrf_token": t}
        self.assertEqual(a.post("/appointments/add", data=jadwal).status_code, 302)
        salah = a.post("/appointments/add", data={**jadwal, "patient_id": 9999})
        self.assertIn("tidak valid", salah.get_data(as_text=True))

        con = sqlite3.connect(klinik.DATABASE)
        aid = con.execute("SELECT id FROM appointments").fetchone()[0]
        con.close()
        self.assertEqual(a.post(f"/appointments/{aid}/status", data={"status": "Selesai", "csrf_token": t}).status_code, 302)
        self.assertEqual(a.post(f"/appointments/{aid}/status", data={"status": "Hack", "csrf_token": t}).status_code, 400)

        edit = {**PASIEN, "phone": "0899", "csrf_token": t}
        self.assertEqual(a.post(f"/patients/{pid}/edit", data=edit).status_code, 302)
        self.assertIn("0899", a.get("/patients").get_data(as_text=True))

        self.assertEqual(a.post(f"/patients/{pid}/delete", data={"csrf_token": t}).status_code, 302)
        self.assertIn("Belum ada jadwal", a.get("/appointments").get_data(as_text=True))  # ON DELETE CASCADE

    def test_17_data_tidak_ada_404(self):
        self.assertEqual(self.admin.get("/patients/99999/edit").status_code, 404)

    def test_18_logout_mengakhiri_sesi(self):
        c = klinik.app.test_client()
        login(c, "staf", "UserPass#123")
        self.assertEqual(c.post("/logout", data={"csrf_token": token(c, "/")}).status_code, 302)
        self.assertEqual(c.get("/").status_code, 302)


if __name__ == "__main__":
    unittest.main(verbosity=2)
