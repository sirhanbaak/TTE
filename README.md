# TTE Demo — Tanda Tangan Elektronik PDF

Aplikasi demo sederhana untuk menempelkan **sertifikat elektronik** ke dalam file PDF
menggunakan tanda tangan digital kriptografis standar **PAdES** (subfilter
`ETSI.CAdES.detached`) disertai **stempel visual** di halaman PDF.

> ⚠️ Sertifikat yang dibuat di sini adalah **self-signed** dan hanya untuk
> demo/pengembangan. Untuk keperluan produksi gunakan sertifikat dari PSrE
> (Penyelenggara Sertifikasi Elektronik) yang tersertifikasi Kominfo, dan simpan
> private key di HSM/token perangkat keras.

## Tech stack

| Komponen | Peran |
|---|---|
| Python 3.14 | bahasa utama |
| [pyHanko](https://github.com/MatthiasValvekens/pyHanko) | penandatanganan & verifikasi PDF sesuai PAdES (termasuk DSS/LTV) |
| [cryptography](https://cryptography.io) | pembuatan sertifikat self-signed (X.509) |
| [reportlab](https://www.reportlab.com) | pembuatan PDF contoh |
| [FastAPI](https://fastapi.tiangolo.com) + uvicorn + Jinja2 | aplikasi web interaktif |
| [py_webauthn](https://github.com/duo-labs/py_webauthn) | konfirmasi passkey (WebAuthn / Windows Hello / sidik jari) |
| certifi | trust store root CA publik (termasuk TSA) |
| pytest | tes otomatis |

## Struktur folder

```
TTE/
├── app/
│   ├── generate_cert.py      # buat sertifikat self-signed (PEM + PKCS#12)
│   ├── create_sample_pdf.py  # buat PDF contoh
│   ├── sign_pdf.py           # tempel sertifikat ke PDF (TSA + LTV) -> signed/
│   ├── verify_pdf.py         # verifikasi tanda tangan, timestamp & LTV
│   ├── trust.py              # validation context (certifi + trust/ + cert demo)
│   ├── web.py                # aplikasi web FastAPI
│   ├── templates/index.html  # UI
│   └── static/app.js         # logika WebAuthn di browser
├── certs/                    # hasil sertifikat (tidak di-commit)
├── trust/                    # root CA TSA publik (mis. DigiCert)
├── input/                    # PDF sebelum ditandatangani
├── signed/                   # PDF hasil tanda tangan
├── data/                     # kredensial passkey & upload (tidak di-commit)
├── tests/
├── requirements.txt
└── README.md
```

## Instalasi

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

## Cara pakai

### Persiapan

```powershell
# Buat sertifikat self-signed (passphrase default: demo1234)
.\.venv\Scripts\python app\generate_cert.py

# Buat PDF contoh
.\.venv\Scripts\python app\create_sample_pdf.py
```

### Aplikasi web (interaktif, dengan passkey)

```powershell
.\.venv\Scripts\python -m uvicorn app.web:app --port 8000
```

Buka **http://localhost:8000** lalu:
1. Pilih PDF dari `input/` atau unggah dari komputer.
2. Klik **Daftarkan passkey** (sekali saja per perangkat).
3. Klik **Tanda tangani PDF** → muncul layar "Tempelkan sidik jari Anda" dan
   prompt Windows Hello / Touch ID / PIN:
   - sidik jari **cocok** → sertifikat ditempelkan, hasil tersimpan di `signed/`;
   - sidik jari **tidak cocok / ditolak** → ditampilkan pesan **UNAUTHORIZED**
     dan PDF tidak ditandatangani.

Setiap konfirmasi hanya berlaku untuk satu aksi tanda tangan (challenge sekali pakai).

> WebAuthn hanya berjalan di `localhost` atau HTTPS. RP ID diatur ke `localhost`
> dan origin `http://localhost:8000` di `app/web.py`.

### CLI

```powershell
# Tanda tangan dengan TSA DigiCert + LTV (default)
.\.venv\Scripts\python app\sign_pdf.py input\contoh.pdf

# Alternatif: FreeTSA, atau tanpa TSA (offline)
.\.venv\Scripts\python app\sign_pdf.py input\contoh.pdf --tsa freetsa
.\.venv\Scripts\python app\sign_pdf.py input\contoh.pdf --no-tsa

# Verifikasi (termasuk timestamp TSA / LTV)
.\.venv\Scripts\python app\verify_pdf.py signed\contoh-signed.pdf --ltv --trust-cert certs\demo-cert.pem
```

Contoh output verifikasi dengan LTV:

```
Field          : Signature1
Penanda tangan : 2026-12-19 17:17:24+07:00
Intact         : True
Covered        : ENTIRE_REVISION
Trusted        : True
Valid          : True
Timestamp TSA  : ada (valid=True, trusted=True)
--------------------------------------------------
Field          : Timestamp-c1056ef3-... (document timestamp)
Waktu TSA      : 2026-12-19 10:17:26+00:00
Intact         : True
Trusted        : True
Valid          : True
```

Contoh output verifikasi:

```
Field          : Signature1
Penanda tangan : 2026-12-19 16:50:31+07:00
Intact         : True
Covered        : ENTIRE_FILE
Trusted        : True
Valid          : True
```

Tanpa `--trust-cert`, sertifikat self-signed akan dilaporkan `Trusted: False`
(wajar, karena tidak diterbitkan CA publik), tetapi integritas dokumen tetap diperiksa.

Jika PDF diubah setelah ditandatangani, `Intact` menjadi `False` dan skrip keluar dengan kode 1.

## Opsi umum

- `generate_cert.py --cn "Nama" --org "Instansi" --days 365 --key-size 3072`
- `sign_pdf.py input\contoh.pdf --out signed\custom.pdf --reason "Persetujuan" --location "Jakarta"`

## Tes otomatis

```powershell
.\.venv\Scripts\python -m pytest tests -v
```

## Deploy ke Railway (Docker)

Repo sudah dilengkapi `Dockerfile`, `docker-entrypoint.sh`, `.dockerignore`, dan
`railway.toml`, jadi deploy tidak perlu konfigurasi tambahan yang rumit.

1. Buat project baru di [Railway](https://railway.com) → **Deploy from GitHub repo** →
   pilih repo ini (Railway otomatis memakai `Dockerfile` dari `railway.toml`).
2. Tambahkan **Volume** dan mount ke `/app/data`, `/app/signed`, `/app/certs`, dan
   `/app/input` agar kredensial passkey, PDF hasil tanda tangan, dan sertifikat
   tetap tersimpan antar restart.
3. Di tab **Variables**, isi (contoh di `.env.example`):

   | Variabel | Nilai |
   |---|---|
   | `TTE_RP_ID` | `nama-app.up.railway.app` (tanpa `https://`) |
   | `TTE_ORIGIN` | `https://nama-app.up.railway.app` |
   | `TTE_PASSPHRASE` | passphrase rahasia (ganti dari `demo1234`) |

4. Di **Settings → Networking**, klik **Generate Domain** (HTTPS otomatis).
   WebAuthn mensyaratkan HTTPS di domain non-localhost, jadi domain Railway ini
   langsung memenuhi syarat.
5. Deploy. Saat boot pertama, entrypoint membuat sertifikat demo otomatis jika
   `certs/demo.p12` belum ada di volume.

Catatan penting:

- Jalankan **satu replika saja** (`numReplicas = 1` di `railway.toml`): challenge
  passkey disimpan di memori proses, sehingga scale-out akan memecah sesi.
- Untuk TTE yang sah secara hukum, private key seharusnya berada di HSM/PSrE
  tersertifikasi, bukan di container aplikasi.
- Uji image secara lokal:

  ```powershell
  docker build -t tte-demo .
  docker run --rm -p 8000:8000 -e TTE_RP_ID=localhost -e TTE_ORIGIN=http://localhost:8000 tte-demo
  ```

## Tentang TSA, LTV & "tidak ada kadaluarsa"

- **TSA (RFC 3161)**: setiap tanda tangan diberi timestamp dari penyedia TSA gratis
  (default DigiCert `http://timestamp.digicert.com`; alternatif FreeTSA
  `https://freetsa.org/tsr`). Waktu tanda tangan dibuktikan oleh pihak ketiga.
- **LTV (Long-Term Validation)**: pyHanko menanamkan bukti validasi (sertifikat TSA,
  token timestamp, info revocation) ke dalam DSS (*Document Security Store*) PDF,
  lalu menambahkan *document timestamp* di atasnya → profil **PAdES-LTA**.
  Akibatnya dokumen tetap dapat diverifikasi **setelah** sertifikat kedaluwarsa.
- Perlu dipahami: LTV **tidak menghapus** masa berlaku sertifikat. Sertifikat demo
  dibuat berlaku 1 tahun; verifier yang memeriksa "saat ini" tetap melihat tanggal
  kedaluwarsa. Yang dijaga LTV adalah *validitas pada saat penandatanganan* beserta
  bukti-buktinya tetap tersimpan dan dapat diverifikasi kapan pun.
- Verifikasi TSA/LTV membutuhkan root CA TSA yang dipercaya. Root DigiCert klasik
  disimpan di `trust/`; jalankan `verify_pdf.py` dengan `--ltv`.

## Catatan keamanan

- Private key dibuat dengan passphrase (PEM terenkripsi & PKCS#12) dan folder `certs/` di-`.gitignore`.
- Kunci RSA 3072-bit (bisa diatur) dengan algoritma hash SHA-256.
- Ekstensi sertifikat: `BasicConstraints(ca=False)` dan `KeyUsage(digitalSignature, nonRepudiation)`.
- Passkey berperan sebagai **konfirmasi kehadiran & persetujuan** (user verification).
  Pada demo, kunci penanda tangan tetap sertifikat di server; di produksi kunci privat
  seharusnya berada di secure element/passkey itu sendiri.
- TSA gratis dan sertifikat self-signed tidak menjamin status hukum TTE tersertifikasi;
  untuk keperluan hukum di Indonesia gunakan PSrE tersertifikasi.
