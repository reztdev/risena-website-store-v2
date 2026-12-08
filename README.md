# Batikku – Toko Handmade Batik

Katalog dengan banner slide, Best Seller/Hot/Trendy, halaman Shop, detail produk (galeri 3–6 foto, harga coret, tombol Shopee),
halaman Cerita, tema terang/gelap, dan checkout WhatsApp. Bisa dijalankan **statis** (tanpa backend) atau **dengan backend Flask**
(admin panel, pencatatan pesanan, stok, backup).

## Struktur
```
batikku/
├── index.html · _headers (dibuat build) · assets/{css,js}/   ← tampilan toko (tanpa inline script, CSP ketat)
├── data/products.js            ← katalog (produk, banner, nomor WA, nama toko)
├── foto/                       ← foto produk & banner
├── backend/                    ← OPSIONAL (jangan diunggah ke hosting statis)
│   ├── app.py                  rute web, API, admin
│   ├── config.py               semua pengaturan + preflight mode publik
│   ├── store.py                database SQLite, stok, pesanan, backup, job
│   ├── seo.py                  meta tag, halaman produk, sitemap, robots, JSON-LD
│   ├── imaging.py              upload gambar aman
│   ├── templates/ static/      admin panel
│   └── .env.example            daftar pengaturan (salin menjadi .env)
├── tools/build_static.py       bangun paket statis aman → dist/
├── tools/check_sync.py         cek metode bayar frontend = backend
└── tests/                      uji keamanan (test_security.py, test_browser.py, test_admin.py)
```

## Menjalankan
**Tanpa backend:** buka `index.html` (atau `python -m http.server`). Edit manual `data/products.js`.

**Dengan backend:**
```
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # isi password, dll
python app.py                                          # toko: localhost:5000 · admin: /admin
```
Termux: `pkg install python-pillow`, lalu `python -m venv --system-site-packages .venv`.
Perintah lain: `python app.py jobs` (job terjadwal sekali) · `python app.py backup` · `python app.py restore <file>`.

## SEO dasar (Tahap 1 roadmap)
**Yang sudah ada**
- **Judul dan meta description** di beranda, di setiap halaman produk, dan berubah mengikuti tampilan (Shop, Cerita, detail produk) untuk tab browser.
- **Satu halaman nyata per produk**: `/produk/<nama-produk>-<id>` berisi teks (nama, harga, deskripsi, spesifikasi, foto), canonical, Open Graph
  (pratinjau saat dibagikan), dan data terstruktur **Product** (harga, ketersediaan) serta Breadcrumb. Halaman ini bisa dirayapi Google; tombolnya membuka toko.
  Rating/ulasan **tidak** dikarang. Produk tersembunyi tidak muncul. Stok database 0 = status "Stok habis". Mengganti nama produk: URL lama otomatis 301 ke URL baru.
- **`sitemap.xml`** (beranda + semua produk aktif) dan **`robots.txt`** (menunjuk sitemap, menyembunyikan `/admin` dan `/api` dari hasil Google; ini bukan pengaman).
- **Tautan katalog** di bagian bawah beranda agar Google menemukan semua produk.
- **Checklist SEO** di admin → Pengaturan (URL situs, deskripsi toko, kode Google, foto, deskripsi dan spesifikasi per produk).

**Cara mengatur** (admin → Pengaturan → "SEO & Google", atau isi `url`, `deskripsi_toko`, `gsc` di `data/products.js`):
1. **URL situs**: alamat toko online, mis. `https://namatoko.com` (wajib https untuk situs publik).
2. **Deskripsi toko**: 70–160 huruf, muncul di hasil Google.
3. **Kode verifikasi Google Search Console** (langkah di bawah).
Mode statis: `python tools/build_static.py` membuat `dist/` berisi `index.html`, `produk/*.html`, `sitemap.xml`, `robots.txt`. Isi `url` dulu, kalau kosong sitemap tidak dibuat.

**Mendaftarkan ke Google Search Console**
1. Buka search.google.com/search-console → *Tambahkan properti* → pilih **Awalan URL** → masukkan `https://namatoko.com`.
2. Pilih verifikasi **Tag HTML**, salin kodenya (atau seluruh tag `<meta>`), tempel di admin → Pengaturan → "Kode verifikasi", simpan. Pastikan situs sudah online dengan kode itu, lalu klik **Verifikasi**.
3. Menu **Sitemap** → isi `sitemap.xml` → Kirim.
4. Menu **Inspeksi URL** → tempel URL beranda dan satu halaman produk → **Minta pengindeksan**.
5. Cek menu **Halaman** dan **Performa** setelah beberapa hari. Pengindeksan butuh hari sampai minggu, peringkat tidak bisa dijamin.

**Batasan**
- **Shop dan Cerita** adalah tampilan di beranda (`#shop`, `#cerita`), bukan URL terpisah, jadi Google menganggapnya satu halaman. Halaman yang diindeks: beranda dan produk.
- Link yang dibagikan dari tampilan toko (`/#item-…`) pratinjaunya memakai data beranda; bagikan link `/produk/…` agar pratinjau memuat foto dan harga produk.
- Foto produk asli, deskripsi lengkap, dan spesifikasi sangat menentukan hasil; isi dulu (Tahap 2).

## Optimasi produk (Tahap 2 roadmap)
- **Pemeriksa kualitas foto** saat upload: peringatan (tidak memblokir) bila resolusi kecil (< `MIN_SIDE_WARN` = 800px), terlalu memanjang (terpotong di tampilan persegi),
  buram/polos (ambang `BLUR_VAR`), terlalu gelap, atau terlalu terang. Peringatan tampil di bawah foto di form produk. Ini heuristik: foto yang ditandai bukan pasti buruk.
- **Teks alternatif per foto** ("Deskripsi foto"): dipakai Google Gambar, pembaca layar (aria-label di galeri toko), dan halaman produk SEO. Kosong = otomatis "Nama produk – foto N".
- **Penanda kelengkapan** di dashboard: "X dari Y produk lengkap", badge *Lengkap* / *Kurang: …*, dan filter "Belum lengkap". Lengkap = foto minimal 3, deskripsi ≥ 60 huruf (bukan kerangka),
  spesifikasi **Ukuran** dan **Berat** berisi angka.
- **Form produk**: panduan foto dan deskripsi, tombol *Isi kerangka deskripsi* / *Isi kerangka spesifikasi*, dan penghitung huruf deskripsi.
- Checklist SEO di Pengaturan ikut memeriksa teks alternatif foto.

## Motif kain, spesifikasi, dan ongkir
- **Tidak ada pilihan motif.** Produk dibuat dari kain perca/batik lembaran, jadi motif tidak bisa dipilih atau dijamin. Di halaman produk, keranjang,
  dan halaman produk SEO tampil **catatan motif** (bisa diubah di admin → Pengaturan → "Catatan motif kain"). Pesanan lama yang sudah berisi motif tetap tampil.
- **Spesifikasi (berat, ukuran, bahan)**: admin → Edit produk → kotak "Spesifikasi", satu baris satu item, format `Nama: Isi`
  (mis. `Ukuran: ± 30 x 25 cm`, `Berat: 250 g`). Karena tiap produk unik, tulis "±" agar tidak dianggap angka pasti.
- **Alur kerja:** jalankan backend (`python app.py`) → edit produk, harga, foto di `/admin` → hentikan → `python tools/build_static.py` → unggah isi `dist/`.
  `build_static.py` hanya mengemas (tidak mengubah data).
- **Ongkir ikut harga:** admin → Pengaturan → centang "Harga sudah termasuk ongkir". Efeknya: label "Gratis ongkir" di toko, keterangan di produk dan keranjang,
  pesan WhatsApp "(sudah termasuk ongkir)", dan data terstruktur Google dengan tarif pengiriman 0. Harga jual tetap angka yang kamu isi di produk;
  gunakan **Kalkulator harga jual** di form produk (harga barang + ongkir). Kolom ongkir di pesanan berubah menjadi "Tambahan ongkir wilayah terpencil".
  Kalau ongkir tidak dicentang, perilaku lama berlaku: ongkir ditambahkan admin per pesanan setelah chat.

## Hasil audit pra-rilis → perbaikan → bukti uji
| Temuan | Perbaikan | Uji |
|---|---|---|
| **F-01** token anonim | `/api/checkout` hanya menerbitkan ID+token setelah lolos **anti-bot**: proof-of-work bawaan (`POW_BITS`) atau Cloudflare Turnstile (`TURNSTILE_*`). Token ditandatangani HMAC dan **terikat cookie sesi checkout**, sekali pakai (tercatat di DB), dengan waktu minimum, kolom jebakan (honeypot), batas pesanan belum dikonfirmasi per pengunjung, batas harian, dan log penolakan yang di-throttle (IP disimpan sebagai pseudonim). Status awal **Menunggu konfirmasi** menahan stok hanya `UNCONFIRMED_HOLD_HOURS` (2 jam); setelah admin konfirmasi: **Menunggu bayar** (`ORDER_EXPIRY_HOURS`). | T-01 |
| **F-02** race stok | Stok pindah ke **SQLite** (satu sumber kebenaran). Reservasi stok + simpan pesanan + tandai token terpakai terjadi dalam **satu transaksi** `BEGIN IMMEDIATE` (aman multi-worker), `UPDATE … WHERE qty >= n`. Gagal di tengah = rollback otomatis. Katalog ditulis dengan kunci lintas proses. `/api/stok` memberi stok terkini ke toko. | T-02 (thread + 4 proses), T-03 |
| **F-03** checkout tak menunggu server | Tombol **menunggu respons server**: status "Menyimpan pesanan…", tampil error + **Coba lagi** (ID/token tidak dibuang), WhatsApp dibuka **hanya setelah tersimpan**. Pesan WhatsApp dibuat dari **ringkasan resmi server**. | T-14 |
| **F-04** validasi longgar | Validasi ketat: tolak **seluruh** pesanan bila ada satu baris tidak valid; qty harus integer 1–99; metode bayar dari daftar; baris sama digabung di server; teks tidak dipotong diam-diam. | T-04 |
| **F-05** duplikasi salah | Heuristik nama/alamat/total **dihapus**. Idempotensi lewat ID (kunci): isi sama = hasil pertama dikembalikan; isi beda = 409. Admin hanya diberi **peringatan "mungkin ganda"**. | T-05, T-06 |
| **F-06** rate limit & proxy | Cek+catat **atomik** dalam satu transaksi. Header proxy hanya dipercaya dari `PROXY_IPS`; login memakai limit atomik; ada limit per sesi/pengunjung. | T-07 |
| **F-07** expiry tanpa scheduler | Job terjadwal (thread penjadwal dengan kunci lintas proses, atau `python app.py jobs` via cron): kedaluwarsa, GC rate limit, backup, sinkron stok, retensi. Update bersyarat dalam transaksi = stok kembali **tepat sekali**. Dashboard memperingatkan jika penjadwal mati. Waktu disimpan **UTC**, tampil WIB (`TZ_OFFSET_HOURS`). | T-08 |
| **F-08** backup | Backup **di luar request**: harian (walau tanpa pesanan) + setelah ada perubahan data, via SQLite Online Backup API, dicek `integrity_check`, izin 600, retensi `BACKUP_KEEP`, salinan ke `BACKUP_COPY_DIR`. `python app.py restore <file>` + **uji pemulihan** otomatis. | T-09 |
| **F-09** XSS | Semua teks katalog di-escape sesuai konteks (teks/atribut/tanda petik/backtick); URL gambar & tautan di-allowlist (`foto/…`, `https://…`); **CSP ketat** (tanpa inline script, `script-src 'self'`) untuk toko dan admin; payload uji pada 8+ kolom tidak dieksekusi — dan terbukti **dieksekusi pada kode lama**. | T-10 |
| **F-10** konfigurasi publik | `PUBLIC=1` = **preflight**: server menolak start tanpa HTTPS, password ≥14 karakter, `SECRET_KEY` eksplisit, DEBUG mati, `PROXY_IPS` (bila proxy), anti-bot aktif, folder dapat ditulis. Cookie Secure, HSTS, CSP storefront. Akses admin dapat dibatasi (`ADMIN_LOCAL_ONLY`, `ADMIN_ALLOW_IPS`). | T-11 |
| **F-11** upload gambar | Header dibaca dulu (format asli, dimensi, jumlah frame) **sebelum decode**; batas 24 MP / 10.000 px, tolak animasi, peringatan decompression bomb dijadikan penolakan, JPEG di-decode terkecil (`draft`), batas upload per periode. | T-12 |
| **F-12** data & artefak | Hanya `/data/products.js`, `/foto/*.webp|jpg|png`, `/assets/*` yang dilayani; **`tools/build_static.py`** membangun `dist/` dan **menolak** backend/.env/.secret/database/backup/kode. DB & backup izin 600/700. Retensi data pribadi (`RETENTION_DAYS`) + tombol **Hapus data pribadi**. Log audit tanpa nama/alamat. | T-13 |

### Menjalankan uji
```
python tests/test_security.py        # backend (tanpa dependensi tambahan)
pip install -r tests/requirements-dev.txt && playwright install chromium
python tests/test_browser.py         # checkout, jaringan putus, XSS, CSP, mode statis
python tests/test_admin.py           # admin panel
python tests/test_seo.py             # SEO: meta, halaman produk, sitemap, robots, build statis
python tests/test_produk.py          # Tahap 2: kualitas foto, teks alternatif, kelengkapan produk
```
Semua uji memakai **salinan** proyek di folder sementara. Jalankan ulang setelah perubahan besar (checkout, stok, konfigurasi).

## Publikasi
**A. Statis (disarankan untuk tes trafik):** `python tools/build_static.py`, lalu unggah **isi `dist/`** ke Netlify/Cloudflare Pages/GitHub Pages
(file `_headers` ikut memasang CSP). Admin tidak online. Mode statis **tidak mencatat pesanan dan tidak menghitung stok**
(stok disembunyikan dari build); rekonsiliasi pesanan dari WhatsApp secara manual.

**B. Backend online:** isi `.env` (lihat `.env.example`), `PUBLIC=1`, `HTTPS=1`, `SECRET_KEY` eksplisit, password kuat, batasi admin
(`ADMIN_ALLOW_IPS`/VPN/Zero Trust), pasang di belakang HTTPS + WAF/Cloudflare, `TRUST_PROXY=1` + `PROXY_IPS=<IP proxy>`.
Jalankan dengan `gunicorn -w 2 app:app` (aman multi-worker). Jika `ENABLE_SCHEDULER=0`, pasang cron:
`*/5 * * * * cd /path/backend && python app.py jobs`. Simpan `pesanan.db`, `backup/`, `foto/` di **volume persisten di luar web root**
dan isi `BACKUP_COPY_DIR`. Enkripsi salinan backup (mis. `gpg`/`restic`) dan **uji pemulihan** berkala.

**Memakai ngrok/tunnel:** `ADMIN_LOCAL_ONLY=1` agar `/admin` hanya bisa dibuka dari perangkat ini; `TRUST_PROXY=1`, `PROXY_IPS=127.0.0.1`.
Login admin lewat `http://127.0.0.1:5000/admin` (bukan lewat link tunnel).

## Operasional
| Frekuensi | Periksa |
|---|---|
| Harian | Dashboard: peringatan penjadwal/backup, pesanan Menunggu konfirmasi, error API, stok anomali |
| Mingguan | Menu **Log**, pesanan kedaluwarsa/batal, akun admin, tren 4xx/5xx |
| Bulanan | **Uji restore** backup, update dependensi (`pip list --outdated`), cek header/TLS, retensi data |
| Setelah perubahan besar | Jalankan ketiga suite uji, cek `tools/check_sync.py`, jangan unggah `backend/` ke hosting statis |

Pemulihan: hentikan server → `python app.py restore backend/backup/pesanan-YYYYMMDD-HHMMSS.db` → jalankan lagi.
Foto tidak ada di backup database: salin folder `foto/` secara terpisah.

## Batasan yang perlu diketahui
- Pembayaran **diverifikasi manual**: ubah status ke "Sudah dibayar" hanya setelah mencocokkan **mutasi/penyedia pembayaran**, bukan screenshot.
- Identitas pembeli tidak diverifikasi otomatis (tanpa login/OTP); pesanan baru berstatus *belum dikonfirmasi* sampai admin menghubungi lewat WhatsApp.
- Anti-bot bawaan (proof-of-work) memperlambat penyalahgunaan massal, bukan menghentikan bot yang sangat gigih; untuk lalu lintas publik besar
  pakai Turnstile/WAF. Integrasi Turnstile di browser belum diuji end-to-end (butuh internet & kunci akun Cloudflare); sisi server diuji dengan simulasi.
- Admin satu akun tanpa 2FA/MFA. Panel hanya cocok untuk skala toko kecil; batasi aksesnya.
- Konten (foto asli, stok, tautan Shopee, angka terjual, cerita brand, kebijakan privasi/retur/pengiriman, SEO) perlu dilengkapi sebelum promosi.
- Bukan sertifikasi keamanan atau penetration test terhadap server live.
