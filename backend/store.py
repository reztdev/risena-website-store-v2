"""Lapisan data Batikku: katalog JSON, SQLite (pesanan, stok, rate limit, audit), backup, dan job terjadwal.

Prinsip keamanan di modul ini:
  * SATU sumber kebenaran untuk stok + pesanan = SQLite. Reservasi stok dan pembuatan pesanan terjadi
    dalam SATU transaksi (BEGIN IMMEDIATE), aman untuk banyak worker/proses (F-02).
  * Rate limit dihitung atomik di database (F-06).
  * Semua waktu disimpan UTC; tampilan memakai zona waktu eksplisit (F-07).
Modul ini tidak bergantung pada Flask supaya bisa diuji dan dijalankan dari cron.
"""
import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import config as C

try:
    import fcntl
except ImportError:          # Windows
    fcntl = None


# ====================================================================== waktu (UTC)
def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def now_str():
    return utcnow().strftime("%Y-%m-%d %H:%M:%S")


def parse_ts(s):
    """Parse cap waktu ke UTC. Format lama (16 karakter, tanpa detik) dianggap waktu lokal."""
    s = s or ""
    try:
        if len(s) == 16:
            return datetime.strptime(s, "%Y-%m-%d %H:%M") - timedelta(hours=C.TZ_OFFSET)
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def to_local(s):
    """Tampilkan cap waktu dalam zona waktu toko (TZ_OFFSET_HOURS)."""
    d = parse_ts(s)
    if not d or len(s or "") == 16:
        return s or ""
    return (d + timedelta(hours=C.TZ_OFFSET)).strftime("%Y-%m-%d %H:%M")


rp = lambda n: "Rp " + f"{int(n):,}".replace(",", ".")


# ====================================================================== kunci file (lintas proses)
_tlock = threading.RLock()


@contextlib.contextmanager
def file_lock(name, blocking=True):
    """Kunci lintas proses (flock) + lintas thread. Dengan blocking=False menghasilkan False jika sedang dipakai."""
    with _tlock:
        if fcntl is None:
            yield True
            return
        f = open(C.BASE / name, "a+")
        try:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
            except OSError:
                yield False
                return
            try:
                yield True
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)
        finally:
            f.close()


# ====================================================================== katalog (data/products.js)
def load():
    txt = C.DATA_FILE.read_text("utf-8")
    m = re.search(r"=\s*(\{.*\})\s*;?\s*$", txt, re.S)
    return json.loads(m.group(1))


def _dump(data):
    return "window.BATIKKU = " + json.dumps(data, indent=2, ensure_ascii=False) + ";\n"


def _write_catalog(data, backup):
    if backup and C.DATA_FILE.exists():
        shutil.copy(C.DATA_FILE, C.BACKUP_DIR / f"products-{utcnow():%Y%m%d-%H%M%S}.js")
        for old in sorted(C.BACKUP_DIR.glob("products-*.js"))[:-20]:
            old.unlink()
    tmp = C.DATA_FILE.with_suffix(".tmp")
    tmp.write_text(_dump(data), "utf-8")
    os.replace(tmp, C.DATA_FILE)


@contextlib.contextmanager
def catalog_edit(backup=True):
    """Baca-ubah-tulis katalog secara aman (kunci lintas proses). Disimpan hanya jika ada perubahan."""
    with file_lock(".catalog.lock"):
        data = load()
        before = json.dumps(data, sort_keys=True)
        yield data
        if json.dumps(data, sort_keys=True) != before:
            _write_catalog(data, backup)


def save(data, backup=True):
    with file_lock(".catalog.lock"):
        _write_catalog(data, backup)


def find(data, pid):
    return next((p for p in data["produk"] if p["id"] == pid), None)


def categories(data):
    return sorted({p["kategori"] for p in data["produk"]})


def used_photos(data):
    s = {b.get("foto") for b in data["banner"]}
    for p in data["produk"]:
        s.add(p.get("foto"))
        s.update(p.get("galeri") or [])
    return {x for x in s if x}


def cleanup_orphans(data):
    """Hapus foto yang tidak dipakai siapa pun dan sudah lebih dari 1 jam (agar upload yang sedang berjalan aman)."""
    used, now = used_photos(data), time.time()
    for f in C.FOTO_DIR.glob("*.webp"):
        if f"foto/{f.name}" not in used and now - f.stat().st_mtime > 3600:
            f.unlink()


def remove_photo(path, data):
    if path and path.startswith("foto/") and path not in used_photos(data):
        f = (C.ROOT / path).resolve()
        if f.parent == C.FOTO_DIR.resolve() and f.exists():
            f.unlink()


# ====================================================================== database
def _connect():
    con = sqlite3.connect(C.DB_FILE, timeout=15, isolation_level=None)   # autocommit; transaksi manual lewat tx()
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=15000")
    return con


def db(sql, args=(), one=False, write=False):
    con = _connect()
    try:
        cur = con.execute(sql, args)
        if write:
            return cur.rowcount
        rows = cur.fetchall()
        return (rows[0] if rows else None) if one else rows
    finally:
        con.close()


@contextlib.contextmanager
def tx():
    """Transaksi tulis eksklusif (BEGIN IMMEDIATE): semua berhasil atau semua dibatalkan.
    JANGAN memanggil db(write=True)/audit() di dalam blok ini (koneksi lain akan menunggu kunci tulis)."""
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except BaseException:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()


def harden_permissions():
    for suffix in ("", "-wal", "-shm"):
        f = C.DB_FILE.with_name(C.DB_FILE.name + suffix)
        if f.exists():
            try:
                f.chmod(0o600)
            except OSError:
                pass
    try:
        C.BACKUP_DIR.chmod(0o700)
    except OSError:
        pass


def init_db():
    con = _connect()
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("""CREATE TABLE IF NOT EXISTS orders(
            id TEXT PRIMARY KEY, created TEXT, nama TEXT, alamat TEXT, metode TEXT, items TEXT,
            total INTEGER, ongkir INTEGER DEFAULT 0, status TEXT DEFAULT 'menunggu',
            resi TEXT DEFAULT '', catatan TEXT DEFAULT '')""")
        cols = {r["name"] for r in con.execute("PRAGMA table_info(orders)")}
        for name, ddl in (("paid_ref", "TEXT DEFAULT ''"), ("paid_at", "TEXT DEFAULT ''"), ("src", "TEXT DEFAULT 'web'"),
                          ("iph", "TEXT DEFAULT ''"), ("phash", "TEXT DEFAULT ''"), ("confirmed_at", "TEXT DEFAULT ''")):
            if name not in cols:
                con.execute(f"ALTER TABLE orders ADD COLUMN {name} {ddl}")
        con.execute("CREATE INDEX IF NOT EXISTS ord_status ON orders(status, created)")
        con.execute("CREATE TABLE IF NOT EXISTS stock(pid TEXT PRIMARY KEY, qty INTEGER NOT NULL CHECK(qty >= 0))")
        con.execute("CREATE TABLE IF NOT EXISTS checkout(id TEXT PRIMARY KEY, sess TEXT, created REAL, iph TEXT, used INTEGER DEFAULT 0)")
        con.execute("CREATE TABLE IF NOT EXISTS ratelimit(k TEXT, ts REAL)")
        con.execute("CREATE INDEX IF NOT EXISTS rl_idx ON ratelimit(k, ts)")
        con.execute("""CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT, admin TEXT, action TEXT, detail TEXT)""")
        con.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    finally:
        con.close()
    harden_permissions()


def meta_get(k, default=None):
    r = db("SELECT v FROM meta WHERE k=?", (k,), one=True)
    return r["v"] if r else default


def meta_set(k, v):
    db("INSERT INTO meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)), write=True)


# ====================================================================== rate limit atomik (F-06)
def rl_allow(key, limit, window):
    """Cek + catat dalam SATU transaksi: burst paralel tidak bisa melewati batas."""
    now = time.time()
    with tx() as con:
        con.execute("DELETE FROM ratelimit WHERE k=? AND ts<=?", (key, now - window))
        n = con.execute("SELECT COUNT(*) FROM ratelimit WHERE k=?", (key,)).fetchone()[0]
        if n >= limit:
            return False
        con.execute("INSERT INTO ratelimit(k, ts) VALUES(?, ?)", (key, now))
        return True


def rl_count(key, window):
    return db("SELECT COUNT(*) c FROM ratelimit WHERE k=? AND ts>?", (key, time.time() - window), one=True)["c"]


def rl_clear(key):
    db("DELETE FROM ratelimit WHERE k=?", (key,), write=True)


def gc_ratelimit():
    return db("DELETE FROM ratelimit WHERE ts<?", (time.time() - 86400,), write=True)


# ====================================================================== audit
def audit(action, detail="", who="-"):
    """Catat aktivitas. JANGAN menaruh nama/alamat pembeli di sini (hindari data pribadi di log)."""
    db("INSERT INTO audit(ts, admin, action, detail) VALUES(?,?,?,?)", (now_str(), who, action, str(detail)[:300]), write=True)


def audit_throttled(reason, detail="", who="-", limit=5, window=60):
    """Catat penolakan API (anti-flood): maksimal `limit` catatan per `window` detik per alasan."""
    if rl_allow(f"alog:{reason}", limit, window):
        audit(f"api ditolak: {reason}", detail, who)


# ====================================================================== identitas, token, anti-bot (F-01)
def _hmac(msg):
    return hmac.new(C.SECRET.encode(), msg.encode(), "sha256").hexdigest()


def ip_hash(ip):
    """Pseudonim IP (tidak menyimpan IP asli)."""
    return _hmac("ip." + (ip or "?"))[:16]


def sess_hash(sess):
    return _hmac("sess." + (sess or ""))[:32]


def make_token(oid, sess, ttl=7200):
    exp = int(time.time()) + ttl
    return f"{exp}.{_hmac(f'tok.{oid}.{exp}.{sess_hash(sess)}')[:32]}"


def check_token(oid, token, sess):
    try:
        exp, sig = str(token).split(".", 1)
        exp = int(exp)
    except ValueError:
        return False
    return exp > time.time() and hmac.compare_digest(sig, _hmac(f"tok.{oid}.{exp}.{sess_hash(sess)}")[:32])


def zero_bits(digest):
    n = 0
    for b in digest:
        if b == 0:
            n += 8
            continue
        n += 8 - b.bit_length()
        break
    return n


def pow_challenge():
    nonce = secrets.token_hex(12)
    exp = int(time.time()) + 300
    return {"mode": "pow", "nonce": nonce, "exp": exp, "bits": C.POW_BITS, "sig": _hmac(f"pow.{nonce}.{exp}")[:32]}


def pow_verify(nonce, exp, sig, n):
    """Proof-of-work: tanda tangan benar, belum kedaluwarsa, hash memenuhi tingkat kesulitan, dan nonce sekali pakai."""
    try:
        exp, n = int(exp), int(n)
        nonce = str(nonce)
        if not re.fullmatch(r"[0-9a-f]{24}", nonce) or n < 0:
            return False
        if exp < time.time() or not hmac.compare_digest(str(sig), _hmac(f"pow.{nonce}.{exp}")[:32]):
            return False
        if zero_bits(hashlib.sha256(f"{nonce}:{n}".encode()).digest()) < C.POW_BITS:
            return False
    except (TypeError, ValueError):
        return False
    return rl_allow("pow:" + nonce, 1, 600)          # satu nonce = satu kali pakai


def verify_turnstile(token, ip):
    """Verifikasi Cloudflare Turnstile di server. False untuk semua kegagalan."""
    try:
        data = urllib.parse.urlencode({"secret": C.TURNSTILE_SECRET, "response": str(token)[:2048], "remoteip": ip or ""}).encode()
        req = urllib.request.Request("https://challenges.cloudflare.com/turnstile/v0/siteverify", data=data, method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read().decode()).get("success") is True
    except Exception:
        return False


ALPHA = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def create_checkout(sess, iph):
    """Terbitkan ID pesanan (acak, dari server) dan catat sesi checkout sekali pakai."""
    while True:
        oid = f"BTK-{utcnow() + timedelta(hours=C.TZ_OFFSET):%d%m}-" + "".join(secrets.choice(ALPHA) for _ in range(5))
        try:
            with tx() as con:
                if con.execute("SELECT 1 FROM orders WHERE id=?", (oid,)).fetchone():
                    continue
                con.execute("INSERT INTO checkout(id, sess, created, iph, used) VALUES(?,?,?,?,0)",
                            (oid, sess_hash(sess), time.time(), iph))
            return oid
        except sqlite3.IntegrityError:
            continue


# ====================================================================== stok (satu sumber kebenaran: SQLite)
class OrderError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.msg, self.code = msg, code


def seed_stock(data=None):
    """Isi tabel stok dari katalog HANYA untuk produk yang belum punya baris (tidak menimpa stok berjalan)."""
    data = data or load()
    with tx() as con:
        for p in data["produk"]:
            if p.get("stok") is not None:
                con.execute("INSERT OR IGNORE INTO stock(pid, qty) VALUES(?, ?)", (p["id"], max(0, int(p["stok"]))))


def set_stock(pid, value):
    with tx() as con:
        if value is None:
            con.execute("DELETE FROM stock WHERE pid=?", (pid,))
        else:
            con.execute("INSERT INTO stock(pid, qty) VALUES(?, ?) ON CONFLICT(pid) DO UPDATE SET qty=excluded.qty", (pid, max(0, int(value))))


def stock_map():
    return {r["pid"]: r["qty"] for r in db("SELECT pid, qty FROM stock")}


def sync_snapshot():
    """Salin stok dari database ke products.js (hanya tampilan untuk hosting statis). Mengembalikan True bila berubah."""
    sm = stock_map()
    with catalog_edit(backup=False) as data:
        before = json.dumps(data, sort_keys=True)
        for p in data["produk"]:
            p["stok"] = sm.get(p["id"])
        return json.dumps(data, sort_keys=True) != before


def completeness(p):
    """Daftar kekurangan produk (kosong = lengkap): foto, deskripsi, ukuran, berat."""
    miss = []
    n = len(p.get("galeri") or ([p["foto"]] if p.get("foto") else []))
    if n < C.MIN_FOTO:
        miss.append(f"foto ({n}/{C.MIN_FOTO})")
    d = (p.get("deskripsi") or "").strip()
    if len(d) < 60 or "..." in d or "[" in d:
        miss.append("deskripsi")
    spec = [(k.strip().lower(), v) for k, _, v in (x.partition(":") for x in p.get("spesifikasi") or [])]
    for key in ("ukuran", "berat"):
        if not any(k.startswith(key) and re.search(r"\d", v) for k, v in spec):
            miss.append(key)
    return miss


def view_products(data):
    """Produk dengan stok terkini dari database (untuk admin)."""
    sm = stock_map()
    return [dict(p, stok=sm.get(p["id"])) for p in data["produk"]]


def _need(items):
    need = {}
    for i in items:
        need[i["id"]] = need.get(i["id"], 0) + i["qty"]
    return need


def _reserve(con, need):
    for pid, q in need.items():
        row = con.execute("SELECT qty FROM stock WHERE pid=?", (pid,)).fetchone()
        if row is None:
            continue                                      # produk tanpa pelacakan stok
        cur = con.execute("UPDATE stock SET qty=qty-? WHERE pid=? AND qty>=?", (q, pid, q))
        if cur.rowcount == 0:
            p = find(load(), pid)
            raise OrderError(f"Stok {p['nama'] if p else pid} tidak cukup (sisa {row['qty']}).", 409)


def _release(con, need):
    for pid, q in need.items():
        con.execute("UPDATE stock SET qty=qty+? WHERE pid=?", (q, pid))


# ====================================================================== validasi & pembuatan pesanan (F-04, F-05)
def _clean(v, maxlen, multiline):
    if not isinstance(v, str):
        return None
    v = v.replace("\r\n", "\n").replace("\r", "\n")
    v = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", v)
    if not multiline:
        v = v.replace("\n", " ")
    v = v.strip()
    return v if len(v) <= maxlen else None


def parse_order(j):
    """Validasi ketat. Mengembalikan (data, None) atau (None, pesan). Tidak ada item yang diam-diam dibuang atau diubah."""
    if not isinstance(j, dict):
        return None, "Data pesanan tidak valid."
    raw = j.get("items")
    if not isinstance(raw, list) or not (1 <= len(raw) <= C.MAX_LINES):
        return None, f"Keranjang harus berisi 1 sampai {C.MAX_LINES} baris."
    catalog = {p["id"]: p for p in load()["produk"] if p.get("aktif", True)}
    merged = {}
    for it in raw:
        if not isinstance(it, dict):
            return None, "Item pesanan tidak valid."
        pid, qty = it.get("id"), it.get("qty")        # kunci "motif" dari versi lama diabaikan: motif kain tidak bisa dipilih
        if not isinstance(pid, str) or pid not in catalog:
            return None, "Ada produk yang tidak tersedia. Muat ulang halaman."
        if type(qty) is not int or qty < 1 or qty > C.MAX_QTY:
            return None, f"Jumlah harus bilangan bulat 1 sampai {C.MAX_QTY}."
        merged[pid] = merged.get(pid, 0) + qty
        if merged[pid] > C.MAX_QTY:
            return None, f"Jumlah per produk maksimal {C.MAX_QTY}."
    items = [{"id": pid, "nama": catalog[pid]["nama"], "harga": int(catalog[pid]["harga"]), "qty": q}
             for pid, q in merged.items()]
    nama, alamat, metode = _clean(j.get("nama"), 80, False), _clean(j.get("alamat"), 400, True), j.get("metode")
    if nama is None or len(nama) < 2:
        return None, "Nama penerima wajib diisi (2 sampai 80 karakter)."
    if alamat is None or len(alamat) < 8:
        return None, "Alamat lengkap wajib diisi (8 sampai 400 karakter)."
    if metode not in C.METODE:
        return None, "Metode pembayaran tidak valid."
    return {"nama": nama, "alamat": alamat, "metode": metode, "items": items}, None


def payload_hash(d):
    norm = sorted((i["id"], i["qty"]) for i in d["items"])
    return hashlib.sha256(json.dumps([d["nama"], d["alamat"], d["metode"], norm], ensure_ascii=False).encode()).hexdigest()[:32]


def summary(row):
    items = json.loads(row["items"])
    return {"id": row["id"], "status": row["status"], "total": row["total"], "nama": row["nama"], "alamat": row["alamat"],
            "metode": row["metode"], "items": [{"nama": i["nama"], "qty": i["qty"], "harga": i["harga"]} for i in items]}


def _insert(con, oid, d, src, iph, ph):
    total = sum(i["harga"] * i["qty"] for i in d["items"])
    con.execute("INSERT INTO orders(id, created, nama, alamat, metode, items, total, src, iph, phash) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (oid, now_str(), d["nama"], d["alamat"], d["metode"], json.dumps(d["items"], ensure_ascii=False), total, src, iph, ph))


def place_order(oid, sess, d, iph):
    """Buat pesanan web dalam SATU transaksi: cek sesi checkout -> batas pesanan terbuka -> reservasi stok -> simpan -> tandai terpakai.
    Mengembalikan (ringkasan, duplikat?). Kirim ulang dengan ID dan isi yang sama mengembalikan pesanan pertama (idempoten)."""
    ph = payload_hash(d)
    with tx() as con:
        ex = con.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        if ex:
            if ex["phash"] == ph:
                return summary(ex), True
            raise OrderError("ID pesanan sudah dipakai dengan isi berbeda.", 409)
        ck = con.execute("SELECT * FROM checkout WHERE id=?", (oid,)).fetchone()
        if not ck or ck["used"] or not hmac.compare_digest(ck["sess"], sess_hash(sess)):
            raise OrderError("Sesi checkout tidak valid. Muat ulang halaman lalu coba lagi.", 403)
        if time.time() - ck["created"] < C.MIN_FILL_SECONDS:
            raise OrderError("Terlalu cepat. Coba lagi sebentar.", 429)
        n_open = con.execute("SELECT COUNT(*) FROM orders WHERE iph=? AND status='menunggu'", (iph,)).fetchone()[0]
        if n_open >= C.MAX_OPEN_PER_IP:
            raise OrderError("Masih ada pesanan Anda yang menunggu konfirmasi. Selesaikan dulu lewat WhatsApp.", 429)
        _reserve(con, _need(d["items"]))
        _insert(con, oid, d, "web", iph, ph)
        con.execute("UPDATE checkout SET used=1 WHERE id=?", (oid,))
        return summary(con.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()), False


def create_manual(nama, alamat, metode, raw_items):
    """Pesanan manual dari admin (dari chat WhatsApp). raw_items: [(pid, qty)]."""
    catalog = {p["id"]: p for p in load()["produk"] if p.get("aktif", True)}
    items = []
    for pid, qty in raw_items:
        p = catalog.get(pid)
        if p and 1 <= qty <= C.MAX_QTY:
            items.append({"id": pid, "nama": p["nama"], "harga": int(p["harga"]), "qty": qty})
    if not items:
        raise OrderError("Pilih minimal satu produk dengan jumlah 1 sampai %d." % C.MAX_QTY)
    d = {"nama": (nama or "")[:80], "alamat": (alamat or "")[:400], "metode": (metode or "")[:40], "items": items}
    oid = None
    while oid is None:
        cand = f"BTK-{utcnow() + timedelta(hours=C.TZ_OFFSET):%d%m}-" + "".join(secrets.choice(ALPHA) for _ in range(5))
        with tx() as con:
            if con.execute("SELECT 1 FROM orders WHERE id=?", (cand,)).fetchone():
                continue
            _reserve(con, _need(items))
            _insert(con, cand, d, "manual", "", payload_hash(d))
            oid = cand
    return oid


def set_status(oid, new, ongkir, resi, catatan, paid_ref, cek):
    """Ubah status/isian pesanan dalam satu transaksi (termasuk stok). Mengembalikan status lama."""
    with tx() as con:
        row = con.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        if not row:
            raise OrderError("Pesanan tidak ditemukan.", 404)
        cur = row["status"]
        if ongkir > 500000:
            raise OrderError("Ongkir tidak wajar (maksimal Rp 500.000).")
        if new != cur and new not in C.TRANS[cur]:
            raise OrderError(f"Perpindahan status tidak diizinkan: {C.STATUS[cur]} → {C.STATUS[new]}.")
        if new == "dibayar" and cur != "dibayar" and (not cek or len(paid_ref) < 3):
            raise OrderError("Untuk status Sudah dibayar: centang konfirmasi cek mutasi dan isi referensi pembayaran.")
        items = json.loads(row["items"])
        if new != cur:
            if cur in C.INACTIVE and new not in C.INACTIVE:
                _reserve(con, _need(items))               # dibuka lagi: ambil stok lagi
            elif new in C.INACTIVE and cur not in C.INACTIVE:
                _release(con, _need(items))               # batal: stok kembali
        paid_at, ref, conf = row["paid_at"], row["paid_ref"], row["confirmed_at"]
        if new in ("dikonfirmasi", "dibayar") and not conf:
            conf = now_str()
        if new == "dikonfirmasi" and cur != "dikonfirmasi":
            conf = now_str()
        if new == "dibayar" and cur != "dibayar":
            paid_at, ref = now_str(), paid_ref
        con.execute("UPDATE orders SET status=?, resi=?, ongkir=?, catatan=?, paid_at=?, paid_ref=?, confirmed_at=? WHERE id=?",
                    (new, resi, ongkir, catatan, paid_at, ref, conf, oid))
        return cur, (ref if new == "dibayar" and cur != "dibayar" else "")


def expire_old():
    """Pesanan yang melewati batas waktu -> Kedaluwarsa dan stok dikembalikan SATU kali (update bersyarat dalam transaksi).
    menunggu: HOLD_HOURS sejak dibuat; dikonfirmasi: EXPIRY_HOURS sejak dikonfirmasi."""
    now, expired = utcnow(), []
    for r in db("SELECT id, status, created, confirmed_at, items FROM orders WHERE status IN ('menunggu','dikonfirmasi')"):
        if r["status"] == "menunggu":
            base, hours = parse_ts(r["created"]), C.HOLD_HOURS
        else:
            base, hours = parse_ts(r["confirmed_at"] or r["created"]), C.EXPIRY_HOURS
        if base and now - base > timedelta(hours=hours):
            with tx() as con:
                cur = con.execute("UPDATE orders SET status='kedaluwarsa' WHERE id=? AND status=?", (r["id"], r["status"]))
                if cur.rowcount:
                    _release(con, _need(json.loads(r["items"])))
                    expired.append(r["id"])
    for oid in expired:
        audit("pesanan kedaluwarsa", oid, "sistem")
    return expired


def anonymize_order(oid):
    return db("UPDATE orders SET nama='[dihapus]', alamat='[dihapus]', catatan='' WHERE id=? AND status IN ('selesai','batal','kedaluwarsa') "
              "AND nama!='[dihapus]'", (oid,), write=True)


def anonymize_old():
    """Retensi data pribadi: pesanan selesai/batal/kedaluwarsa lebih tua dari RETENTION_DAYS dianonimkan."""
    if C.RETENTION_DAYS <= 0:
        return 0
    cutoff, n = utcnow() - timedelta(days=C.RETENTION_DAYS), 0
    for r in db("SELECT id, created FROM orders WHERE status IN ('selesai','batal','kedaluwarsa') AND nama!='[dihapus]'"):
        d = parse_ts(r["created"])
        if d and d < cutoff:
            n += anonymize_order(r["id"])
    if n:
        audit("retensi data pribadi", f"{n} pesanan dianonimkan", "sistem")
    return n


def notify(text):
    if not C.NOTIFY_URL:
        return

    def _send():
        try:
            req = urllib.request.Request(C.NOTIFY_URL, data=text.encode("utf-8"), method="POST", headers={"Title": "Pesanan baru"})
            urllib.request.urlopen(req, timeout=5).read()
        except Exception:
            pass
    threading.Thread(target=_send, daemon=True).start()


# ====================================================================== backup & pemulihan (F-08)
def list_backups():
    return sorted(C.BACKUP_DIR.glob("pesanan-*.db"))


def _integrity_ok(path):
    con = sqlite3.connect(path)
    try:
        return con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    except sqlite3.Error:
        return False
    finally:
        con.close()


def backup_db(force=False):
    """Snapshot konsisten (SQLite Online Backup API). Dibuat bila: belum ada backup 24 jam terakhir, atau data berubah
    sejak backup terakhir (dan sudah lewat BACKUP_MIN_MINUTES). Tidak bergantung pada adanya pesanan web."""
    if not C.DB_FILE.exists():
        return None
    now = utcnow()
    last = parse_ts(meta_get("last_backup_ts"))
    sig = str(db("SELECT COALESCE(MAX(id), 0) m FROM audit", one=True)["m"])
    changed = sig != meta_get("backup_sig")
    due = last is None or now - last > timedelta(hours=24) or (changed and now - last >= timedelta(minutes=C.BACKUP_MIN_MINUTES))
    if not (force or due):
        return None
    target = C.BACKUP_DIR / f"pesanan-{now:%Y%m%d-%H%M%S}.db"
    src, dst = _connect(), sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    if not _integrity_ok(target):
        target.unlink(missing_ok=True)
        meta_set("last_backup_ok", "0")
        raise RuntimeError("Backup gagal verifikasi integritas")
    try:
        target.chmod(0o600)
    except OSError:
        pass
    meta_set("last_backup_ts", now_str())
    meta_set("backup_sig", sig)
    meta_set("last_backup_ok", "1")
    if C.BACKUP_COPY_DIR:
        try:
            os.makedirs(C.BACKUP_COPY_DIR, exist_ok=True)
            shutil.copy(target, os.path.join(C.BACKUP_COPY_DIR, target.name))
            meta_set("last_copy_ok", "1")
        except OSError:
            meta_set("last_copy_ok", "0")
    for old in list_backups()[:-C.BACKUP_KEEP]:
        old.unlink(missing_ok=True)
    return target.name


def restore_db(path):
    """Pulihkan database dari file backup (JALANKAN SAAT SERVER BERHENTI). Backup kondisi sekarang disimpan dulu."""
    path = os.fspath(path)
    if not os.path.isfile(path) or not _integrity_ok(path):
        raise RuntimeError("File backup tidak ada atau rusak (integrity_check gagal).")
    chk = sqlite3.connect(path)
    try:
        if not chk.execute("SELECT 1 FROM sqlite_master WHERE name='orders'").fetchone():
            raise RuntimeError("File ini bukan backup pesanan Batikku.")
    finally:
        chk.close()
    if C.DB_FILE.exists():
        keep = C.BACKUP_DIR / f"sebelum-pemulihan-{utcnow():%Y%m%d-%H%M%S}.db"
        s, d = _connect(), sqlite3.connect(keep)
        try:
            s.backup(d)
        finally:
            d.close()
            s.close()
    src, dst = sqlite3.connect(path), _connect()
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    harden_permissions()
    init_db()


# ====================================================================== job terjadwal (F-07)
def run_jobs():
    """Semua job idempoten dan aman dijalankan bersamaan (update bersyarat dalam transaksi)."""
    out = {}
    for name, fn in (("expire", expire_old), ("ratelimit", gc_ratelimit), ("backup", backup_db),
                     ("snapshot", sync_snapshot), ("retensi", anonymize_old)):
        try:
            out[name] = fn()
        except Exception as e:                       # satu job gagal tidak menghentikan yang lain
            out[name] = f"ERROR {e}"
            try:
                audit("job gagal", f"{name}: {e}", "sistem")
            except Exception:
                pass
    meta_set("last_job_ts", now_str())
    return out


def ops_status():
    """Ringkasan kesehatan operasional untuk dashboard admin."""
    now = utcnow()
    job, bak = parse_ts(meta_get("last_job_ts")), parse_ts(meta_get("last_backup_ts"))
    return {
        "scheduler_ok": bool(job) and (now - job).total_seconds() < C.JOB_INTERVAL * 3,
        "last_job": to_local(meta_get("last_job_ts") or ""),
        "backup_ok": bool(bak) and (now - bak) < timedelta(hours=26) and meta_get("last_backup_ok") == "1",
        "last_backup": to_local(meta_get("last_backup_ts") or ""),
        "scheduler_enabled": C.ENABLE_SCHEDULER,
    }


_sched_started = False


def start_scheduler():
    """Thread latar belakang: menjalankan job tiap JOB_INTERVAL detik. Aman untuk banyak worker (kunci lintas proses)."""
    global _sched_started
    if _sched_started or not C.ENABLE_SCHEDULER:
        return
    _sched_started = True

    def loop():
        time.sleep(3)
        while True:
            try:
                with file_lock(".jobs.lock", blocking=False) as got:
                    if got:
                        run_jobs()
            except Exception:
                pass
            time.sleep(C.JOB_INTERVAL)
    threading.Thread(target=loop, daemon=True, name="batikku-jobs").start()


init_db()
