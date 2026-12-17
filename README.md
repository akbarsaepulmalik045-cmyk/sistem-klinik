# Sistem Informasi Klinik (Secure Containerized Application)

Aplikasi web sederhana untuk mengelola data **pasien**, **dokter**, dan **jadwal pemeriksaan** klinik. Dibangun dengan **Python Flask** dan **SQLite**, dijalankan di dalam **Docker** dengan konfigurasi keamanan (authentication, RBAC, CSRF, secret management, dan container hardening).

Proyek ini disusun untuk memenuhi tugas mata kuliah Cloud Computing / Secure Containerized Application, Program Studi Teknik Informatika, STT Wastukancana.

## Fitur

| Fitur | Admin | User |
|---|---|---|
| Login / Logout | Ya | Ya |
| Dashboard (statistik) | Lihat | Lihat |
| Data Pasien | Lihat, tambah, ubah, hapus | Lihat |
| Data Dokter | Lihat, tambah, ubah, hapus | Lihat |
| Jadwal Pemeriksaan | Lihat, buat, ubah status, hapus | Lihat |
| Halaman Admin | Ya | Ditolak (403) |

## Teknologi

Python 3.12, Flask 3.1.1, SQLite, HTML/CSS + Jinja2, Docker, dan Docker Compose.

## Struktur Proyek

```
.
├── app.py                # Aplikasi Flask (route, auth, RBAC, database)
├── templates/            # Template HTML (Jinja2)
│   ├── base.html
│   ├── login.html
│   ├── dashboard.html
│   ├── patients.html / patient_form.html
│   ├── doctors.html / doctor_form.html
│   ├── appointments.html / appointment_form.html
│   ├── admin.html
│   └── error.html
├── test_app.py           # Pengujian otomatis (18 skenario)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example          # Contoh konfigurasi (salin menjadi .env)
├── .dockerignore
└── .gitignore
```

## Prasyarat

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows/Mac) atau Docker Engine + Compose plugin (Linux)
- Opsional untuk menjalankan tes: Python 3.12

## Cara Menjalankan

### 1. Clone repository

```bash
git clone https://github.com/akbarsaepulmalik045-cmyk/sistem-klinik.git
cd <nama-repo>
```

### 2. Buat file `.env`

Salin contoh konfigurasi:

```bash
# Linux/Mac/Git Bash
cp .env.example .env
# Windows PowerShell
copy .env.example .env
```

Generate `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
# atau
openssl rand -hex 32
```

Isi `.env` (minimal `SECRET_KEY` dan `ADMIN_PASSWORD`):

```env
SECRET_KEY=hasil_generate_tadi
ADMIN_PASSWORD=PasswordAdminYangKuat
USER_USERNAME=staf
USER_PASSWORD=PasswordUserYangKuat
```

### 3. Jalankan dengan Docker Compose

```bash
docker compose up --build -d
```

Buka **http://localhost:5000** lalu login dengan akun dari `.env`.

Perintah berguna:

```bash
docker compose ps          # status container
docker compose logs -f     # lihat log
docker compose down        # hentikan (data tetap aman di volume)
docker compose down -v     # hentikan dan HAPUS data database
```

### Alternatif: tanpa Compose

```bash
docker build -t sistem-klinik .
docker run -p 5000:5000 --env-file .env -v klinik_data:/app/data sistem-klinik
```

## Variabel Lingkungan

| Variabel | Wajib | Keterangan |
|---|---|---|
| `SECRET_KEY` | Ya | Kunci penanda sesi. Aplikasi menolak start jika kosong. |
| `ADMIN_PASSWORD` | Ya* | Password akun admin awal. *Wajib saat database pertama kali dibuat. |
| `ADMIN_USERNAME` | Tidak | Username admin (default `admin`). |
| `USER_USERNAME`, `USER_PASSWORD` | Tidak | Membuat akun dengan role `user` (hanya lihat data). Keduanya harus diisi. |
| `DATABASE_PATH` | Tidak | Lokasi file SQLite (default `data/klinik.db`; di Docker `/app/data`). |
| `COOKIE_SECURE` | Tidak | Isi `1` jika diakses lewat HTTPS. |

> Akun awal hanya dibuat ketika tabel `users` masih kosong. Jika password di `.env` diubah setelah database terbentuk, jalankan `docker compose down -v` untuk membuat ulang database.

## Fitur Keamanan

- **Authentication:** password disimpan dalam bentuk hash (Werkzeug), sesi dibersihkan saat login, masa berlaku sesi 30 menit.
- **Authorization (RBAC):** peran `admin` dan `user` diperiksa di sisi server (`403 Forbidden` untuk akses terlarang).
- **CSRF protection:** semua form POST memakai token CSRF.
- **SQL Injection:** seluruh query memakai parameterized query.
- **XSS:** auto-escaping Jinja2 dan header `Content-Security-Policy`.
- **Security headers:** `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Cache-Control: no-store`.
- **Cookie sesi:** `HttpOnly`, `SameSite=Lax`, `Secure` (opsional via `COOKIE_SECURE`).
- **Secret management:** secret dibaca dari environment variable, tidak ditulis di source code.
- **Container hardening:** base image `python:3.12-slim`, proses berjalan sebagai non-root (`appuser`), `read_only` filesystem, `cap_drop: ALL`, `no-new-privileges`, data database pada named volume.

## Pengujian

Pengujian otomatis (login, RBAC, CSRF, XSS, SQL Injection, CRUD):

```bash
pip install -r requirements.txt
python -m unittest test_app.py -v
```

Hasil yang diharapkan: `Ran 18 tests ... OK`.

Pengujian pada container:

```bash
docker exec sistem-klinik whoami      # harus: appuser (bukan root)
docker inspect sistem-klinik --format "{{.HostConfig.ReadonlyRootfs}}"   # true
```

## Troubleshooting

| Masalah | Penyebab dan solusi |
|---|---|
| `RuntimeError: SECRET_KEY wajib diatur...` | `SECRET_KEY` belum diberikan. Isi di `.env` dan jalankan dengan `--env-file .env` atau Docker Compose. |
| `RuntimeError: ADMIN_PASSWORD wajib diatur...` | Isi `ADMIN_PASSWORD` di `.env`. |
| Port 5000 sudah dipakai | Ubah mapping port, misalnya `"8085:5000"` pada `docker-compose.yml`, lalu buka `http://localhost:8085`. |
| Tidak bisa login setelah mengganti password di `.env` | Akun awal hanya dibuat sekali. Jalankan `docker compose down -v` lalu `docker compose up --build`. |
| Cookie tidak tersimpan saat HTTPS | Set `COOKIE_SECURE=1`. |

## Keterbatasan dan Rencana Pengembangan

- Belum ada pembatasan percobaan login (account lockout) dan kebijakan kompleksitas password.
- Belum ada audit log aktivitas pengguna (saat ini mengandalkan `docker logs`).
- Server menggunakan server bawaan Flask; untuk produksi gunakan Gunicorn di belakang reverse proxy HTTPS.
- Belum ada `HEALTHCHECK` dan batas sumber daya (memory/PID) pada container.
- Pemindaian kerentanan image (Trivy/Docker Scout) dan backup database terjadwal belum dilakukan.

## Penulis

[Nama Lengkap] ([NIM]) - Program Studi Teknik Informatika, STT Wastukancana, Purwakarta.
