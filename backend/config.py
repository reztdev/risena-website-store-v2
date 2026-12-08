"""Konfigurasi & konstanta Batikku (dibaca dari environment / backend/.env).

Semua pengaturan keamanan ada di sini supaya mudah diaudit. Lihat .env.example untuk daftar lengkap.
"""
import ipaddress
import os
import re
import secrets
import sys
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).with_name(".env"))
except ImportError:
    pass

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent                       # folder frontend (index.html, assets, data, foto)
DATA_FILE = ROOT / "data" / "products.js"
FOTO_DIR = ROOT / "foto"
BACKUP_DIR = BASE / "backup"
DB_FILE = BASE / "pesanan.db"            # data pembeli: sengaja di luar folder frontend (tidak publik)
for _d in (FOTO_DIR, BACKUP_DIR):
    _d.mkdir(exist_ok=True)


def env(key, default=""):
    return os.environ.get(key, default)


def flag(key, default="0"):
    return env(key, default) == "1"


def num(key, default):
    try:
        return int(env(key, str(default)))
    except ValueError:
        return default


# ---------------------------------------------------------------- mode & akses
PUBLIC = flag("PUBLIC")                  # 1 = mode produksi publik (preflight ketat)
HTTPS = flag("HTTPS")                    # 1 = situs dilayani lewat HTTPS
DEBUG = flag("DEBUG")
SECURE_COOKIE = HTTPS or PUBLIC
ADMIN_USER = env("ADMIN_USER", "admin")
ADMIN_PASSWORD = env("ADMIN_PASSWORD", "admin123")
ADMIN_LOCAL_ONLY = flag("ADMIN_LOCAL_ONLY")          # /admin hanya dari perangkat ini (bukan lewat tunnel/proxy)
ADMIN_ALLOW_IPS = [x.strip() for x in env("ADMIN_ALLOW_IPS").split(",") if x.strip()]
TRUST_PROXY = flag("TRUST_PROXY")
PROXY_HOPS = max(1, num("PROXY_HOPS", 1))
PROXY_IPS = [x.strip() for x in env("PROXY_IPS").split(",") if x.strip()]   # hanya percayai header proxy dari IP ini

# ---------------------------------------------------------------- anti-bot (F-01)
POW_BITS = num("POW_BITS", 16)           # tingkat kesulitan proof-of-work (0 = nonaktif). 16 = ~0,3 dtk di HP
TURNSTILE_SITE_KEY = env("TURNSTILE_SITE_KEY")
TURNSTILE_SECRET = env("TURNSTILE_SECRET")
MIN_FILL_SECONDS = num("MIN_FILL_SECONDS", 3)        # pesanan tidak boleh dikirim lebih cepat dari ini setelah token terbit
MAX_OPEN_PER_IP = num("MAX_OPEN_PER_IP", 3)          # maks. pesanan belum dikonfirmasi per pengunjung
MAX_ORDERS_PER_DAY = num("MAX_ORDERS_PER_DAY", 15)

# ---------------------------------------------------------------- siklus hidup pesanan
HOLD_HOURS = num("UNCONFIRMED_HOLD_HOURS", 2)        # stok ditahan untuk pesanan yang belum dikonfirmasi admin
EXPIRY_HOURS = num("ORDER_EXPIRY_HOURS", 24)         # batas bayar setelah dikonfirmasi
RETENTION_DAYS = num("RETENTION_DAYS", 365)          # data pribadi pesanan selesai/batal dianonimkan setelah N hari (0 = nonaktif)
TZ_OFFSET = num("TZ_OFFSET_HOURS", 7)                # zona waktu tampilan (WIB = 7). Data disimpan dalam UTC.

# ---------------------------------------------------------------- pekerjaan terjadwal & backup (F-07, F-08)
ENABLE_SCHEDULER = flag("ENABLE_SCHEDULER", "1")
JOB_INTERVAL = max(30, num("JOB_INTERVAL", 300))
BACKUP_KEEP = max(3, num("BACKUP_KEEP", 48))
BACKUP_MIN_MINUTES = num("BACKUP_MIN_MINUTES", 15)
BACKUP_COPY_DIR = env("BACKUP_COPY_DIR")            # salinan backup ke lokasi lain (flashdisk/folder cloud)
NOTIFY_URL = env("NOTIFY_URL")                       # opsional, mis. https://ntfy.sh/topik-rahasia

# ---------------------------------------------------------------- batas upload gambar (F-11)
MAX_UPLOAD_MB = num("MAX_UPLOAD_MB", 10)
MAX_PIXELS = num("MAX_PIXELS", 24_000_000)           # 24 megapiksel
MAX_DIM = num("MAX_DIM", 10_000)
MIN_SIDE_WARN = num("MIN_SIDE_WARN", 800)            # peringatan (bukan penolakan) bila sisi terpendek foto lebih kecil dari ini
BLUR_VAR = num("BLUR_VAR", 40)                       # ambang kekaburan (variance Laplacian); lebih kecil = dianggap buram

# ---------------------------------------------------------------- konstanta aplikasi
ICONS = {"bag": "Tas", "wallet": "Dompet", "pouch": "Pouch", "key": "Gantungan"}
TAGS = {"": "Tanpa label", "best": "Best Seller", "hot": "Hot", "trendy": "Trendy"}
ALLOWED_EXT = {"png", "jpg", "jpeg", "webp"}
MAX_BANNER = 5
MIN_FOTO, MAX_FOTO = 3, 6
PHOTO_RE = re.compile(r"foto/[a-f0-9]{12}\.webp")
# Harus sama dengan <option> metode bayar di assets/js/app.js (dicek oleh tools/check_sync.py). Motif kain TIDAK dipilih pembeli.
METODE = ["Transfer Bank", "QRIS", "Belum tahu, tanya admin"]
MAX_LINES, MAX_QTY = 30, 99                          # batas keranjang (jumlah baris, qty per baris)

STATUS = {"menunggu": "Menunggu konfirmasi", "dikonfirmasi": "Menunggu bayar", "dibayar": "Sudah dibayar",
          "diproses": "Diproses", "dikirim": "Dikirim", "selesai": "Selesai", "batal": "Batal",
          "kedaluwarsa": "Kedaluwarsa"}
# siklus hidup pesanan: status mana yang boleh menjadi status berikutnya
TRANS = {
    "menunggu": {"dikonfirmasi", "dibayar", "batal", "kedaluwarsa"},
    "dikonfirmasi": {"dibayar", "batal", "kedaluwarsa"},
    "dibayar": {"diproses", "dikirim", "batal"},
    "diproses": {"dikirim", "batal"},
    "dikirim": {"selesai", "batal"},
    "selesai": set(),
    "batal": {"menunggu"},
    "kedaluwarsa": {"menunggu", "dikonfirmasi", "dibayar"},
}
INACTIVE = {"batal", "kedaluwarsa"}                  # tidak menahan stok
HOLDING = {"menunggu", "dikonfirmasi"}               # belum dibayar: bisa kedaluwarsa
ID_RE = re.compile(r"BTK-\d{4}-[A-Z0-9]{4,8}")
ADMIN_PATH_PREFIX = "/admin"


# ---------------------------------------------------------------- rahasia
def load_secret():
    """SECRET_KEY dari environment, atau dibuat sekali lalu disimpan di backend/.secret."""
    s = env("SECRET_KEY")
    if s:
        return s
    f = BASE / ".secret"
    if f.exists():
        return f.read_text().strip()
    s = secrets.token_hex(32)
    f.write_text(s)
    try:
        f.chmod(0o600)
    except OSError:
        pass
    return s


SECRET = load_secret()


# ---------------------------------------------------------------- jaringan
def ip_allowed(ip, rules):
    """True jika ip cocok dengan salah satu aturan (IP tunggal atau CIDR)."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for r in rules:
        try:
            if "/" in r:
                if addr in ipaddress.ip_network(r, strict=False):
                    return True
            elif addr == ipaddress.ip_address(r):
                return True
        except ValueError:
            continue
    return False


# ---------------------------------------------------------------- preflight mode publik (F-10)
def preflight():
    """Kembalikan (errors, warnings). Dipakai saat PUBLIC=1 agar server menolak jalan dengan konfigurasi lemah."""
    errors, warnings = [], []
    if not HTTPS:
        errors.append("HTTPS=1 wajib di mode publik (cookie login harus Secure).")
    if ADMIN_PASSWORD in ("", "admin123") or len(ADMIN_PASSWORD) < 14:
        errors.append("ADMIN_PASSWORD harus minimal 14 karakter dan bukan password bawaan.")
    if len(env("SECRET_KEY")) < 32:
        errors.append("SECRET_KEY harus diisi eksplisit di environment (minimal 32 karakter), jangan mengandalkan file .secret.")
    if DEBUG:
        errors.append("DEBUG=1 tidak boleh aktif di mode publik.")
    if TRUST_PROXY and not PROXY_IPS:
        errors.append("TRUST_PROXY=1 wajib disertai PROXY_IPS (daftar IP proxy tepercaya) agar header X-Forwarded-For tidak bisa dipalsukan.")
    if not TURNSTILE_SITE_KEY and POW_BITS <= 0:
        errors.append("Anti-bot nonaktif: isi TURNSTILE_SITE_KEY/TURNSTILE_SECRET atau set POW_BITS > 0.")
    if bool(TURNSTILE_SITE_KEY) != bool(TURNSTILE_SECRET):
        errors.append("TURNSTILE_SITE_KEY dan TURNSTILE_SECRET harus diisi keduanya.")
    for label, d in (("folder database", DB_FILE.parent), ("folder backup", BACKUP_DIR), ("folder foto", FOTO_DIR)):
        if not os.access(d, os.W_OK):
            errors.append(f"{label} tidak bisa ditulis ({d}). Pastikan penyimpanan persisten dan izin benar.")
    if not (ADMIN_LOCAL_ONLY or ADMIN_ALLOW_IPS):
        warnings.append("Akses /admin belum dibatasi (ADMIN_LOCAL_ONLY / ADMIN_ALLOW_IPS). Sangat disarankan: VPN/Zero Trust/allowlist.")
    if not BACKUP_COPY_DIR:
        warnings.append("BACKUP_COPY_DIR kosong: backup hanya ada di server yang sama.")
    return errors, warnings


def check_public():
    if not PUBLIC:
        return
    errors, warnings = preflight()
    for w in warnings:
        print("[PERINGATAN]", w, file=sys.stderr)
    if errors:
        print("\nPUBLIC=1 tetapi konfigurasi belum aman:", file=sys.stderr)
        for e in errors:
            print("  -", e, file=sys.stderr)
        sys.exit(1)
