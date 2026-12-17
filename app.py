import os, secrets, sqlite3
from pathlib import Path
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, g
from werkzeug.security import generate_password_hash, check_password_hash

BASE = Path(__file__).resolve().parent
DATABASE = os.environ.get("DATABASE_PATH", str(BASE / "data" / "klinik.db"))
SECRET_KEY = os.environ.get("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY wajib diatur melalui environment variable.")

app = Flask(__name__)
app.config.update(SECRET_KEY=SECRET_KEY, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
                  PERMANENT_SESSION_LIFETIME=1800, MAX_CONTENT_LENGTH=1024*1024)

def db_conn():
    if "db" not in g:
        Path(DATABASE).parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close_db(_err=None):
    db = g.pop("db", None)
    if db: db.close()

def init_db():
    db = db_conn()
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
      password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','user')));
    CREATE TABLE IF NOT EXISTS patients(
      id INTEGER PRIMARY KEY AUTOINCREMENT, medical_record TEXT UNIQUE NOT NULL,
      name TEXT NOT NULL, birth_date TEXT NOT NULL, gender TEXT NOT NULL,
      phone TEXT NOT NULL, address TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS doctors(
      id INTEGER PRIMARY KEY AUTOINCREMENT, doctor_code TEXT UNIQUE NOT NULL,
      name TEXT NOT NULL, specialty TEXT NOT NULL, phone TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS appointments(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
      doctor_id INTEGER NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
      visit_date TEXT NOT NULL, visit_time TEXT NOT NULL,
      complaint TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Terjadwal'
        CHECK(status IN ('Terjadwal','Selesai','Dibatalkan')));
    """)
    if not db.execute("SELECT id FROM users LIMIT 1").fetchone():
        admin_pw = os.environ.get("ADMIN_PASSWORD")
        if not admin_pw:
            raise RuntimeError("ADMIN_PASSWORD wajib diatur melalui environment variable.")
        db.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
                   (os.environ.get("ADMIN_USERNAME","admin"), generate_password_hash(admin_pw), "admin"))
        user_name, user_pw = os.environ.get("USER_USERNAME"), os.environ.get("USER_PASSWORD")
        if user_name and user_pw:
            db.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
                       (user_name, generate_password_hash(user_pw), "user"))
    db.commit()

@app.before_request
def prepare():
    init_db()
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)

@app.context_processor
def csrf_context():
    return {"csrf_token": session.get("csrf_token","")}

def verify_csrf():
    if request.form.get("csrf_token") != session.get("csrf_token"):
        abort(400, description="Token CSRF tidak valid.")

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"): return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapped(*args, **kwargs):
        if session.get("role") != "admin": abort(403)
        return fn(*args, **kwargs)
    return wrapped

@app.after_request
def headers(resp):
    resp.headers["X-Content-Type-Options"]="nosniff"
    resp.headers["X-Frame-Options"]="DENY"
    resp.headers["Referrer-Policy"]="strict-origin-when-cross-origin"
    resp.headers["Content-Security-Policy"]="default-src 'self'; style-src 'self' 'unsafe-inline'"
    resp.headers["Cache-Control"]="no-store"
    return resp

@app.route("/")
@login_required
def dashboard():
    db=db_conn()
    stats={k:db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
           for k,t in (("patients","patients"),("doctors","doctors"),("appointments","appointments"))}
    return render_template("dashboard.html",stats=stats)

@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        verify_csrf()
        username=request.form.get("username","").strip()
        password=request.form.get("password","")
        user=db_conn().execute("SELECT * FROM users WHERE username=?",(username,)).fetchone()
        if user and check_password_hash(user["password_hash"],password):
            session.clear()
            session.update(user_id=user["id"],username=user["username"],role=user["role"],
                           csrf_token=secrets.token_urlsafe(32))
            session.permanent=True
            return redirect(url_for("dashboard"))
        flash("Username atau password salah.","error")
    return render_template("login.html")

@app.post("/logout")
@login_required
def logout():
    verify_csrf(); session.clear()
    return redirect(url_for("login"))

@app.route("/patients")
@login_required
def patients():
    rows=db_conn().execute("SELECT * FROM patients ORDER BY name").fetchall()
    return render_template("patients.html",rows=rows)

@app.route("/patients/add",methods=["GET","POST"])
@admin_required
def patient_add():
    if request.method=="POST":
        verify_csrf()
        vals=[request.form.get(k,"").strip() for k in ("medical_record","name","birth_date","gender","phone","address")]
        if not all(vals): flash("Semua kolom wajib diisi.","error")
        else:
            try:
                db_conn().execute("INSERT INTO patients(medical_record,name,birth_date,gender,phone,address) VALUES(?,?,?,?,?,?)",vals)
                db_conn().commit(); flash("Data pasien berhasil ditambahkan.","success")
                return redirect(url_for("patients"))
            except sqlite3.IntegrityError: flash("Nomor rekam medis sudah digunakan.","error")
    return render_template("patient_form.html",row=None)

@app.route("/patients/<int:item_id>/edit",methods=["GET","POST"])
@admin_required
def patient_edit(item_id):
    db=db_conn(); row=db.execute("SELECT * FROM patients WHERE id=?",(item_id,)).fetchone()
    if not row: abort(404)
    if request.method=="POST":
        verify_csrf()
        vals=[request.form.get(k,"").strip() for k in ("medical_record","name","birth_date","gender","phone","address")]
        if not all(vals): flash("Semua kolom wajib diisi.","error")
        else:
            try:
                db.execute("UPDATE patients SET medical_record=?,name=?,birth_date=?,gender=?,phone=?,address=? WHERE id=?",(*vals,item_id))
                db.commit(); flash("Data pasien berhasil diubah.","success")
                return redirect(url_for("patients"))
            except sqlite3.IntegrityError: flash("Nomor rekam medis sudah digunakan.","error")
    return render_template("patient_form.html",row=row)

@app.post("/patients/<int:item_id>/delete")
@admin_required
def patient_delete(item_id):
    verify_csrf(); db_conn().execute("DELETE FROM patients WHERE id=?",(item_id,)); db_conn().commit()
    flash("Data pasien dihapus.","success"); return redirect(url_for("patients"))

@app.route("/doctors")
@login_required
def doctors():
    rows=db_conn().execute("SELECT * FROM doctors ORDER BY name").fetchall()
    return render_template("doctors.html",rows=rows)

@app.route("/doctors/add",methods=["GET","POST"])
@admin_required
def doctor_add():
    if request.method=="POST":
        verify_csrf()
        vals=[request.form.get(k,"").strip() for k in ("doctor_code","name","specialty","phone")]
        if not all(vals): flash("Semua kolom wajib diisi.","error")
        else:
            try:
                db_conn().execute("INSERT INTO doctors(doctor_code,name,specialty,phone) VALUES(?,?,?,?)",vals)
                db_conn().commit(); flash("Data dokter berhasil ditambahkan.","success")
                return redirect(url_for("doctors"))
            except sqlite3.IntegrityError: flash("Kode dokter sudah digunakan.","error")
    return render_template("doctor_form.html")

@app.route("/doctors/<int:item_id>/edit",methods=["GET","POST"])
@admin_required
def doctor_edit(item_id):
    db=db_conn(); row=db.execute("SELECT * FROM doctors WHERE id=?",(item_id,)).fetchone()
    if not row: abort(404)
    if request.method=="POST":
        verify_csrf()
        vals=[request.form.get(k,"").strip() for k in ("doctor_code","name","specialty","phone")]
        if not all(vals): flash("Semua kolom wajib diisi.","error")
        else:
            try:
                db.execute("UPDATE doctors SET doctor_code=?,name=?,specialty=?,phone=? WHERE id=?",(*vals,item_id))
                db.commit(); flash("Data dokter berhasil diubah.","success")
                return redirect(url_for("doctors"))
            except sqlite3.IntegrityError: flash("Kode dokter sudah digunakan.","error")
    return render_template("doctor_form.html",row=row)

@app.post("/doctors/<int:item_id>/delete")
@admin_required
def doctor_delete(item_id):
    verify_csrf(); db_conn().execute("DELETE FROM doctors WHERE id=?",(item_id,)); db_conn().commit()
    flash("Data dokter dihapus.","success"); return redirect(url_for("doctors"))

@app.route("/appointments")
@login_required
def appointments():
    rows=db_conn().execute("""SELECT a.*,p.medical_record,p.name patient_name,d.name doctor_name,d.specialty
      FROM appointments a JOIN patients p ON p.id=a.patient_id
      JOIN doctors d ON d.id=a.doctor_id ORDER BY a.visit_date DESC,a.visit_time""").fetchall()
    return render_template("appointments.html",rows=rows)

@app.route("/appointments/add",methods=["GET","POST"])
@admin_required
def appointment_add():
    db=db_conn()
    if request.method=="POST":
        verify_csrf()
        try:
            patient_id=int(request.form.get("patient_id","0")); doctor_id=int(request.form.get("doctor_id","0"))
        except ValueError: patient_id=doctor_id=0
        date=request.form.get("visit_date","").strip(); time=request.form.get("visit_time","").strip()
        complaint=request.form.get("complaint","").strip()
        if not all((patient_id,doctor_id,date,time,complaint)): flash("Semua kolom wajib diisi.","error")
        else:
            try:
                db.execute("INSERT INTO appointments(patient_id,doctor_id,visit_date,visit_time,complaint) VALUES(?,?,?,?,?)",
                           (patient_id,doctor_id,date,time,complaint))
                db.commit(); flash("Jadwal pemeriksaan berhasil dibuat.","success")
                return redirect(url_for("appointments"))
            except sqlite3.IntegrityError: flash("Pasien atau dokter tidak valid.","error")
    ps=db.execute("SELECT id,medical_record,name FROM patients ORDER BY name").fetchall()
    ds=db.execute("SELECT id,name,specialty FROM doctors ORDER BY name").fetchall()
    return render_template("appointment_form.html",patients=ps,doctors=ds)

@app.post("/appointments/<int:item_id>/status")
@admin_required
def appointment_status(item_id):
    verify_csrf(); status=request.form.get("status","")
    if status not in ("Terjadwal","Selesai","Dibatalkan"): abort(400)
    db_conn().execute("UPDATE appointments SET status=? WHERE id=?",(status,item_id)); db_conn().commit()
    flash("Status kunjungan diperbarui.","success"); return redirect(url_for("appointments"))

@app.post("/appointments/<int:item_id>/delete")
@admin_required
def appointment_delete(item_id):
    verify_csrf(); db_conn().execute("DELETE FROM appointments WHERE id=?",(item_id,)); db_conn().commit()
    flash("Jadwal pemeriksaan dihapus.","success"); return redirect(url_for("appointments"))

@app.route("/admin")
@admin_required
def admin():
    return render_template("admin.html")

@app.errorhandler(403)
def forbidden(_e):
    return render_template("error.html",code=403,message="Akses ditolak. Fitur ini khusus ADMIN."),403
@app.errorhandler(400)
def bad_request(e):
    return render_template("error.html",code=400,message=getattr(e,"description","Permintaan tidak valid.")),400

if __name__=="__main__":
    app.run(host="0.0.0.0",port=5000,debug=False)
