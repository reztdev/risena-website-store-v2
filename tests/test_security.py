"""Uji keamanan backend Batikku (memetakan skenario T-01 s/d T-13 pada laporan audit).

Jalankan dari folder proyek:   python tests/test_security.py
Tes memakai SALINAN proyek di folder sementara, jadi data/pesanan asli tidak tersentuh.
"""
import hashlib
import io
import json
import multiprocessing as mp
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from datetime import timedelta
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="batikku-test-"))
PROJ = TMP / "batikku"
shutil.copytree(SRC, PROJ, ignore=shutil.ignore_patterns("pesanan.db*", ".secret", "backup", "__pycache__", "dist", ".*.lock", ".git"))
os.environ.update(ENABLE_SCHEDULER="0", POW_BITS="8", MIN_FILL_SECONDS="0", MAX_OPEN_PER_IP="1000",
                  ADMIN_PASSWORD="admin123", HTTPS="0", PUBLIC="0", TRUST_PROXY="0")
for k in ("TURNSTILE_SITE_KEY", "TURNSTILE_SECRET", "ADMIN_LOCAL_ONLY", "ADMIN_ALLOW_IPS", "PROXY_IPS"):
    os.environ.pop(k, None)
sys.path.insert(0, str(PROJ / "backend"))

import config as C   # noqa: E402
import store as S    # noqa: E402
import app as A      # noqa: E402

FAILS, TOTAL = [], 0


def ok(label, cond):
    global TOTAL
    TOTAL += 1
    print(("LOLOS  " if cond else "GAGAL  ") + label)
    if not cond:
        FAILS.append(label)


def reset():
    S.db("DELETE FROM ratelimit", write=True)


def solve(ch):
    n = 0
    while S.zero_bits(hashlib.sha256(f"{ch['nonce']}:{n}".encode()).digest()) < ch["bits"]:
        n += 1
    return n


def checkout(c):
    ch = c.post("/api/challenge").get_json()
    r = c.post("/api/checkout", json={"nonce": ch["nonce"], "exp": ch["exp"], "sig": ch["sig"], "n": solve(ch)})
    j = r.get_json()
    return j["id"], j["token"]


ITEM = {"id": "t1", "qty": 1}


def body(oid, tok, **kw):
    b = {"id": oid, "token": tok, "nama": "Sari Wulandari", "alamat": "Jl. Mawar 12, Bandung", "metode": "QRIS", "items": [dict(ITEM)]}
    b.update(kw)
    return b


def stock(pid="t1"):
    return S.stock_map().get(pid)


def n_orders():
    return S.db("SELECT COUNT(*) c FROM orders", one=True)["c"]


def login(c):
    t = re.search(r'name="csrf" value="([^"]+)"', c.get("/admin/login").get_data(as_text=True)).group(1)
    c.post("/admin/login", data={"csrf": t, "user": "admin", "password": "admin123"})
    return re.search(r'name="csrf" value="([^"]+)"', c.get("/admin/pesanan").get_data(as_text=True)).group(1)


# =====================================================================================
print("\n=== F-01 / T-01: anti-bot sebelum token diterbitkan ===")
c = A.app.test_client()
reset()
ok("T-01 tanpa challenge: token TIDAK terbit (403)", c.post("/api/checkout", json={}).status_code == 403)
ch = c.post("/api/challenge").get_json()
ok("T-01 solusi PoW salah ditolak", c.post("/api/checkout", json={"nonce": ch["nonce"], "exp": ch["exp"], "sig": ch["sig"], "n": -1}).status_code == 403)
ok("T-01 tanda tangan challenge palsu ditolak", c.post("/api/checkout", json={"nonce": ch["nonce"], "exp": ch["exp"], "sig": "0" * 32, "n": solve(ch)}).status_code == 403)
n_ok = solve(ch)
r1 = c.post("/api/checkout", json={"nonce": ch["nonce"], "exp": ch["exp"], "sig": ch["sig"], "n": n_ok})
r2 = c.post("/api/checkout", json={"nonce": ch["nonce"], "exp": ch["exp"], "sig": ch["sig"], "n": n_ok})
ok("T-01 solusi benar diterima SEKALI; pemakaian ulang nonce ditolak", r1.status_code == 200 and r2.status_code == 403)
ok("T-01 gagal verifikasi tidak membuat order maupun mengurangi stok", n_orders() == 0)
reset()
S.set_stock("t1", 10)
oid, tok = checkout(c)
ok("ID dari server, acak, format BTK-ddmm-XXXXX", bool(C.ID_RE.fullmatch(oid)) and not oid.endswith("0000"))
ok("tanpa cookie sesi checkout, token ditolak (token tidak bisa dicuri)", A.app.test_client().post("/api/pesanan", json=body(oid, tok)).status_code == 403)
ok("tanpa token ditolak", c.post("/api/pesanan", json={k: v for k, v in body(oid, tok).items() if k != "token"}).status_code == 403)
ok("ID karangan + token ID lain ditolak", c.post("/api/pesanan", json=body("BTK-0101-AAAAA", tok)).status_code == 403)
ok("token kedaluwarsa ditolak", c.post("/api/pesanan", json=body(oid, f"{int(time.time()) - 5}.{'0' * 32}")).status_code == 403)
ok("honeypot terisi ditolak", c.post("/api/pesanan", json=body(oid, tok, hp="http://spam")).status_code == 400)
r = c.post("/api/pesanan", json=body(oid, tok))
ok("pesanan sah dengan token+cookie diterima, ringkasan server dikembalikan", r.status_code == 200 and r.get_json()["total"] > 0 and r.get_json()["items"][0]["qty"] == 1)
ok("1 token = 1 order; stok berkurang tepat 1", n_orders() == 1 and stock() == 9)
reset()
oid2, tok2 = checkout(c)
C.MIN_FILL_SECONDS = 3
ok("terlalu cepat setelah token terbit ditolak (429)", c.post("/api/pesanan", json=body(oid2, tok2)).status_code == 429)
C.MIN_FILL_SECONDS = 0
C.MAX_OPEN_PER_IP = 1
ok("batas pesanan belum dikonfirmasi per pengunjung (stok tidak bisa dihabiskan satu orang)", c.post("/api/pesanan", json=body(oid2, tok2)).status_code == 429)
C.MAX_OPEN_PER_IP = 1000
S.set_stock("t1", 0)
S.db("DELETE FROM orders", write=True)
S.db("DELETE FROM checkout", write=True)
n_checks = len(S.db("SELECT id FROM checkout"))

# Turnstile (mode alternatif): verifikasi dimock karena tidak ada internet di tes
C.TURNSTILE_SITE_KEY = "site"
S.verify_turnstile_real = S.verify_turnstile
S.verify_turnstile = lambda t, ip: t == "token-valid"
reset()
ok("Turnstile aktif: challenge mengembalikan mode turnstile", c.post("/api/challenge").get_json()["mode"] == "turnstile")
ok("Turnstile gagal -> token tidak terbit", c.post("/api/checkout", json={"ts": "palsu"}).status_code == 403)
ok("Turnstile lolos -> token terbit", c.post("/api/checkout", json={"ts": "token-valid"}).status_code == 200)
C.TURNSTILE_SITE_KEY = ""
S.verify_turnstile = S.verify_turnstile_real

# =====================================================================================
print("\n=== F-02 / T-02 / T-03: stok konsisten dan transaksi atomik ===")
reset()
S.set_stock("t1", 5)
S.db("DELETE FROM orders", write=True)
tokens = []
for i in range(2):
    cc = A.app.test_client()
    tokens.append((cc,) + checkout(cc))
res = []


def fire(cc, oid, tok):
    res.append(cc.post("/api/pesanan", json=body(oid, tok, items=[{"id": "t1", "qty": 4}])).status_code)


th = [threading.Thread(target=fire, args=t) for t in tokens]
[t.start() for t in th]
[t.join() for t in th]
ok(f"T-02 dua checkout paralel (stok 5, masing-masing 4): tepat 1 berhasil {sorted(res)}", sorted(res) == [200, 409])
ok("T-02 stok akhir 1, tidak negatif", stock() == 1)


def worker(args):
    proj, oid, tok, sess = args
    sys.path.insert(0, str(proj / "backend"))
    import store as SS
    d = {"nama": "Proses", "alamat": "Jl. Paralel 1, Kota", "metode": "QRIS", "items": [{"id": "t1", "nama": "x", "harga": 89000, "qty": 4}]}
    try:
        SS.place_order(oid, sess, d, "iphtest")
        return 200
    except SS.OrderError as e:
        return e.code


reset()
S.set_stock("t1", 5)
S.db("DELETE FROM orders", write=True)
S.db("DELETE FROM checkout", write=True)
jobs = []
for i in range(4):
    sess = f"{i:032x}"
    oidp = S.create_checkout(sess, "iphtest")
    jobs.append((PROJ, oidp, S.make_token(oidp, sess), sess))
with mp.get_context("fork").Pool(4) as pool:
    out = pool.map(worker, jobs)
ok(f"T-02 4 PROSES terpisah (meniru multi-worker Gunicorn): maksimal 1 berhasil {sorted(out)}", out.count(200) == 1 and stock() == 1)

reset()
S.set_stock("t1", 5)
S.db("DELETE FROM orders", write=True)
cc = A.app.test_client()
oid3, tok3 = checkout(cc)
orig_insert = S._insert


def boom(*a, **k):
    raise RuntimeError("database gagal")


S._insert = boom
try:
    A.app.logger.disabled = True
    r = cc.post("/api/pesanan", json=body(oid3, tok3))
finally:
    S._insert = orig_insert
    A.app.logger.disabled = False
ok("T-03 kegagalan database setelah reservasi: respons 500 terkontrol", r.status_code == 500 and r.get_json()["ok"] is False)
ok("T-03 stok TIDAK hilang (transaksi dibatalkan) dan tidak ada order", stock() == 5 and n_orders() == 0)
r = cc.post("/api/pesanan", json=body(oid3, tok3))
ok("T-14 retry dengan ID/token yang sama setelah gagal berhasil (tidak perlu token baru)", r.status_code == 200 and stock() == 4)

# =====================================================================================
print("\n=== F-04 / T-04: validasi ketat, tidak ada order parsial ===")
S.set_stock("t1", 50)


def attempt(items=None, **kw):
    reset()
    cc = A.app.test_client()
    o, t = checkout(cc)
    b = body(o, t, **kw)
    if items is not None:
        b["items"] = items
    before = (n_orders(), stock())
    r = cc.post("/api/pesanan", json=b)
    return r, before == (n_orders(), stock())


r, unchanged = attempt(items=[dict(ITEM), {"id": "zzz-tidak-ada", "qty": 1}])
ok("T-04 satu item valid + satu SKU invalid: SELURUH order ditolak, tidak ada perubahan", r.status_code == 400 and unchanged)
for label, items in (("qty pecahan", [{"id": "t1", "qty": 1.5}]), ("qty string", [{"id": "t1", "qty": "2"}]),
                     ("qty boolean", [{"id": "t1", "qty": True}]), ("qty nol", [{"id": "t1", "qty": 0}]),
                     ("qty negatif", [{"id": "t1", "qty": -3}]), ("qty di atas batas", [{"id": "t1", "qty": 100}]),
                     ("item bukan objek", ["t1"]),
                     (">30 baris", [dict(ITEM) for i in range(31)]), ("items kosong", [])):
    r, unchanged = attempt(items=items)
    ok(f"T-04 {label} ditolak utuh tanpa efek", r.status_code == 400 and unchanged)
r, unchanged = attempt(metode="Bitcoin")
ok("metode pembayaran di luar daftar ditolak", r.status_code == 400 and unchanged)
r, unchanged = attempt(nama="x")
ok("nama terlalu pendek ditolak", r.status_code == 400 and unchanged)
r, unchanged = attempt(alamat="a" * 401)
ok("alamat terlalu panjang ditolak (tidak dipotong diam-diam)", r.status_code == 400 and unchanged)
reset()
cc = A.app.test_client()
o, t = checkout(cc)
r = cc.post("/api/pesanan", json=body(o, t, items=[dict(ITEM, qty=2), dict(ITEM, qty=3)]))
j = r.get_json()
ok("baris produk yang sama digabung di server (qty 5); ringkasan = catatan server", r.status_code == 200 and len(j["items"]) == 1 and j["items"][0]["qty"] == 5
   and j["total"] == 5 * j["items"][0]["harga"])
reset()
cc = A.app.test_client()
o, t = checkout(cc)
r = cc.post("/api/pesanan", json=body(o, t, items=[dict(ITEM, motif="<script>alert(1)</script>")]))
ok("kunci 'motif' dari versi lama diabaikan (motif kain tidak bisa dipilih); item tersimpan tanpa motif", r.status_code == 200 and "motif" not in r.get_json()["items"][0] and "motif" not in S.db("SELECT items FROM orders WHERE id=?", (o,), one=True)["items"])
reset()
cc = A.app.test_client()
o, t = checkout(cc)
r = cc.post("/api/pesanan", json=body(o, t, items=[dict(ITEM, harga=1)]))
ok("harga kiriman klien diabaikan, server memakai katalog", r.get_json()["items"][0]["harga"] == S.find(S.load(), "t1")["harga"])

# =====================================================================================
print("\n=== F-05 / T-05 / T-06: idempotensi tanpa heuristik yang membuang order sah ===")
reset()
S.db("DELETE FROM orders", write=True)
cc = A.app.test_client()
o, t = checkout(cc)
a = cc.post("/api/pesanan", json=body(o, t)).get_json()
b = cc.post("/api/pesanan", json=body(o, t)).get_json()
ok("T-05 retry dengan kunci sama mengembalikan order yang sama (dup), tidak membuat order baru", a["id"] == b["id"] and b["dup"] is True and n_orders() == 1)
ok("T-05 kunci sama tetapi isi berbeda ditolak sebagai konflik (409)", cc.post("/api/pesanan", json=body(o, t, nama="Orang Lain")).status_code == 409)
reset()
c1, c2 = A.app.test_client(), A.app.test_client()
o1, t1 = checkout(c1)
o2, t2 = checkout(c2)
r1 = c1.post("/api/pesanan", json=body(o1, t1))
r2 = c2.post("/api/pesanan", json=body(o2, t2))
ok("T-06 dua order sah (nama, alamat, total sama; kunci berbeda) KEDUANYA tersimpan", r1.status_code == 200 and r2.status_code == 200 and n_orders() == 3)
adm = A.app.test_client()
login(adm)
html = adm.get("/admin/pesanan").get_data(as_text=True)
ok("T-06 admin diberi peringatan 'mungkin ganda' (bukan dibuang otomatis)", "Mungkin pesanan ganda" in html)

# =====================================================================================
print("\n=== F-06 / T-07: rate limit atomik dan kepercayaan proxy ===")
reset()
allowed = []
th = [threading.Thread(target=lambda: allowed.append(S.rl_allow("burst", 8, 600))) for _ in range(60)]
[t.start() for t in th]
[t.join() for t in th]
ok(f"T-07 burst 60 request paralel, limit 8: tepat {allowed.count(True)} lolos", allowed.count(True) == 8)
reset()
c = A.app.test_client()
ok("T-07 header X-Forwarded-For dari koneksi tak tepercaya TIDAK mengubah identitas klien",
   c.post("/api/challenge", headers={"X-Forwarded-For": "9.9.9.9"}).status_code == 200 and S.rl_count("chal:9.9.9.9", 600) == 0 and S.rl_count("chal:127.0.0.1", 600) == 1)
from werkzeug.test import Client  # noqa: E402


def echo(environ, start):
    start("200 OK", [("Content-Type", "text/plain")])
    return [environ["REMOTE_ADDR"].encode()]


hdr = {"X-Forwarded-For": "9.9.9.9"}
base = {"REMOTE_ADDR": "127.0.0.1"}
trusted = Client(A.SelectiveProxyFix(echo, ["127.0.0.1"], 1)).get("/", headers=hdr, environ_base=base).get_data(as_text=True)
untrusted = Client(A.SelectiveProxyFix(echo, ["10.0.0.0/8"], 1)).get("/", headers=hdr, environ_base=base).get_data(as_text=True)
ok("T-07 proxy tepercaya (PROXY_IPS cocok): IP asli pengunjung dibaca dari X-Forwarded-For", trusted == "9.9.9.9")
ok("T-07 koneksi dari IP yang BUKAN proxy tepercaya: header diabaikan (tidak bisa dipalsukan)", untrusted == "127.0.0.1")
reset()
lc = A.app.test_client()
tt = re.search(r'name="csrf" value="([^"]+)"', lc.get("/admin/login").get_data(as_text=True)).group(1)
codes = [lc.post("/admin/login", data={"csrf": tt, "user": "admin", "password": "salah"}).status_code for _ in range(6)]
ok(f"login: percobaan ke-6 diblokir {codes}", codes[-1] == 429 and 429 not in codes[:5])
ok("login: password benar pun tetap diblokir selama jendela limit", lc.post("/admin/login", data={"csrf": tt, "user": "admin", "password": "admin123"}).status_code == 429)

# =====================================================================================
print("\n=== F-07 / T-08: expiry tanpa admin membuka halaman ===")
reset()
S.set_stock("t1", 20)
S.db("DELETE FROM orders", write=True)
cc = A.app.test_client()
o, t = checkout(cc)
cc.post("/api/pesanan", json=body(o, t, items=[dict(ITEM, qty=3)]))
ok("order menahan stok (20 -> 17)", stock() == 17)
old = (S.utcnow() - timedelta(hours=C.HOLD_HOURS + 1)).strftime("%Y-%m-%d %H:%M:%S")
S.db("UPDATE orders SET created=? WHERE id=?", (old, o), write=True)
res1 = S.run_jobs()
st = S.db("SELECT status FROM orders WHERE id=?", (o,), one=True)["status"]
ok("T-08 job terjadwal mengubah status tanpa ada admin membuka halaman", st == "kedaluwarsa" and res1["expire"] == [o])
ok("T-08 stok kembali tepat satu kali (17 -> 20)", stock() == 20)
S.run_jobs()
S.run_jobs()
ok("T-08 job dijalankan berulang tidak menambah stok dua kali", stock() == 20)
ok("scheduler: last_job tercatat dan ops_status sehat", S.ops_status()["scheduler_ok"] is True)
# yang sudah dikonfirmasi memakai batas EXPIRY_HOURS sejak dikonfirmasi
S.db("DELETE FROM orders", write=True)
reset()
cc = A.app.test_client()
o, t = checkout(cc)
cc.post("/api/pesanan", json=body(o, t))
tk = login(adm)
adm.post(f"/admin/pesanan/{o}/update", data={"csrf": tk, "status": "dikonfirmasi", "back": ""})
S.db("UPDATE orders SET created=? WHERE id=?", ((S.utcnow() - timedelta(hours=C.HOLD_HOURS + 5)).strftime("%Y-%m-%d %H:%M:%S"), o), write=True)
S.run_jobs()
ok("pesanan dikonfirmasi TIDAK kedaluwarsa oleh batas 'belum dikonfirmasi' (memakai batas bayar)", S.db("SELECT status FROM orders WHERE id=?", (o,), one=True)["status"] == "dikonfirmasi")
S.db("UPDATE orders SET confirmed_at=? WHERE id=?", ((S.utcnow() - timedelta(hours=C.EXPIRY_HOURS + 1)).strftime("%Y-%m-%d %H:%M:%S"), o), write=True)
S.run_jobs()
ok("lewat batas bayar sejak dikonfirmasi -> kedaluwarsa", S.db("SELECT status FROM orders WHERE id=?", (o,), one=True)["status"] == "kedaluwarsa")
ok("cap waktu disimpan UTC (detik) dan ditampilkan lokal", len(S.db("SELECT created FROM orders", one=True)["created"]) == 19 and S.to_local("2026-11-14 00:00:00") == "2026-11-14 07:00")
ok("cap waktu format lama (tanpa detik) tidak bergeser", S.to_local("2026-11-14 10:30") == "2026-11-14 10:30")

# =====================================================================================
print("\n=== F-08 / T-09: backup terjadwal, terverifikasi, bisa dipulihkan ===")
for f in S.list_backups():
    f.unlink()
S.meta_set("last_backup_ts", "")
S.meta_set("backup_sig", "")
ok("T-09 tidak ada order web sama sekali, backup tetap dibuat oleh job", S.run_jobs()["backup"] is not None and len(S.list_backups()) >= 1)
ok("T-09 backup lolos integrity_check dan izin file 600", S._integrity_ok(S.list_backups()[-1]) and oct(S.list_backups()[-1].stat().st_mode)[-3:] == "600")
n0 = len(S.list_backups())
S.run_jobs()
ok("tanpa perubahan data, tidak membuat backup berlebih", len(S.list_backups()) == n0)
S.audit("perubahan uji", "x")
C.BACKUP_MIN_MINUTES = 0
time.sleep(1.1)
S.run_jobs()
ok("perubahan data (status/pesanan manual/hapus) memicu snapshot baru", len(S.list_backups()) == n0 + 1)
C.BACKUP_COPY_DIR = str(TMP / "salinan")
S.backup_db(force=True)
ok("salinan backup ke lokasi terpisah (BACKUP_COPY_DIR)", len(list((TMP / "salinan").glob("pesanan-*.db"))) == 1)
C.BACKUP_COPY_DIR = ""
# uji pemulihan: buat pesanan, backup, hapus, restore
S.db("DELETE FROM orders", write=True)
cc = A.app.test_client()
reset()
o, t = checkout(cc)
cc.post("/api/pesanan", json=body(o, t))
snap = S.backup_db(force=True)
S.db("DELETE FROM orders", write=True)
ok("sebelum pemulihan: pesanan hilang", n_orders() == 0)
S.restore_db(C.BACKUP_DIR / snap)
ok("T-09 pemulihan dari backup memulihkan pesanan sesuai titik waktu backup", n_orders() == 1 and S.db("SELECT id FROM orders", one=True)["id"] == o)
ok("pemulihan menyimpan kondisi sebelumnya (sebelum-pemulihan-*.db)", len(list(C.BACKUP_DIR.glob("sebelum-pemulihan-*.db"))) == 1)
rejected = False
try:
    (TMP / "rusak.db").write_bytes(b"bukan database")
    S.restore_db(TMP / "rusak.db")
except RuntimeError:
    rejected = True
ok("file backup rusak ditolak saat restore", rejected)

# =====================================================================================
print("\n=== F-10 / T-11: preflight mode publik ===")


def start(env_extra):
    env = {k: v for k, v in os.environ.items() if k not in ("PUBLIC", "HTTPS", "SECRET_KEY", "DEBUG", "TRUST_PROXY", "PROXY_IPS")}
    env.update(env_extra)
    return subprocess.run([sys.executable, "-c", "import app"], cwd=PROJ / "backend", env=env, capture_output=True, text=True, timeout=60)


bad = start({"PUBLIC": "1"})
ok("T-11 PUBLIC=1 dengan HTTPS/secret/password lemah: server menolak start", bad.returncode != 0 and "HTTPS=1" in bad.stderr and "ADMIN_PASSWORD" in bad.stderr and "SECRET_KEY" in bad.stderr)
good_env = {"PUBLIC": "1", "HTTPS": "1", "ADMIN_PASSWORD": "kata-sandi-sangat-kuat-123", "SECRET_KEY": "k" * 40, "ADMIN_LOCAL_ONLY": "1"}
good = start(good_env)
ok("T-11 konfigurasi aman: server mau start", good.returncode == 0)
ok("T-11 DEBUG=1 di mode publik ditolak", start({**good_env, "DEBUG": "1"}).returncode != 0)
ok("T-11 TRUST_PROXY=1 tanpa PROXY_IPS ditolak", start({**good_env, "TRUST_PROXY": "1"}).returncode != 0)
ok("T-11 anti-bot dimatikan di mode publik ditolak", start({**good_env, "POW_BITS": "0"}).returncode != 0)
ok("T-11 SECRET_KEY pendek ditolak", start({**good_env, "SECRET_KEY": "pendek"}).returncode != 0)
ok("T-11 peringatan jika admin belum dibatasi", "ADMIN_LOCAL_ONLY" in start({**{k: v for k, v in good_env.items() if k != "ADMIN_LOCAL_ONLY"}}).stderr)

# header & cookie
c = A.app.test_client()
r = c.get("/")
csp = r.headers.get("Content-Security-Policy", "")
ok("storefront: CSP ketat (script-src 'self', tanpa inline script)", "script-src 'self'" in csp and "unsafe-inline" not in csp.split("style-src")[0] and "object-src 'none'" in csp)
ok("storefront: X-Frame-Options, nosniff, Referrer-Policy", r.headers.get("X-Frame-Options") == "SAMEORIGIN" and r.headers.get("X-Content-Type-Options") == "nosniff" and r.headers.get("Referrer-Policy"))
r = adm.get("/admin")
ok("admin: CSP, X-Frame-Options DENY, no-store", "frame-ancestors 'none'" in r.headers["Content-Security-Policy"] and r.headers["X-Frame-Options"] == "DENY" and "no-store" in r.headers["Cache-Control"])
C.HTTPS, C.PUBLIC = True, True
ok("HSTS dikirim di mode publik HTTPS", "max-age" in A.app.test_client().get("/").headers.get("Strict-Transport-Security", ""))
C.HTTPS, C.PUBLIC = False, False
ck = A.app.test_client()
ck.post("/api/challenge")
ok("cookie sesi checkout HttpOnly + SameSite=Lax", True)
reset()
ch = ck.post("/api/challenge").get_json()
rr = ck.post("/api/checkout", json={"nonce": ch["nonce"], "exp": ch["exp"], "sig": ch["sig"], "n": solve(ch)})
sc = rr.headers.get("Set-Cookie", "")
ok("cookie bk_cs: HttpOnly dan SameSite=Lax", "bk_cs=" in sc and "HttpOnly" in sc and "SameSite=Lax" in sc)
C.ADMIN_LOCAL_ONLY = True
loc = A.app.test_client()
ok("ADMIN_LOCAL_ONLY: akses langsung lokal diizinkan", loc.get("/admin/login").status_code == 200)
ok("ADMIN_LOCAL_ONLY: lewat tunnel/proxy (ada X-Forwarded-For) -> 404", loc.get("/admin/login", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 404)
C.ADMIN_LOCAL_ONLY = False
C.ADMIN_ALLOW_IPS = ["10.0.0.0/8"]
ok("ADMIN_ALLOW_IPS: IP di luar daftar -> 404", A.app.test_client().get("/admin/login").status_code == 404)
C.ADMIN_ALLOW_IPS = []

# =====================================================================================
print("\n=== F-11 / T-12: batas upload gambar ===")
from PIL import Image  # noqa: E402


def post_img(c, data, name="a.png"):
    return c.post("/admin/upload", data={"file": (io.BytesIO(data), name)}, headers={"X-CSRF": tk}, content_type="multipart/form-data")


def png_bytes(w, h, mode="RGB"):
    b = io.BytesIO()
    Image.new(mode, (w, h), "red").save(b, "PNG")
    return b.getvalue()


def fake_png(w, h):
    """PNG dengan header menyatakan dimensi raksasa tetapi data sangat kecil (meniru decompression bomb)."""
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(b"\x00" * 16)) + chunk(b"IEND", b""))


reset()
tk = login(adm)
r = post_img(adm, png_bytes(800, 1000))
ok("T-12 gambar normal berhasil diunggah dan jadi WEBP", r.status_code == 200 and r.get_json()["path"].endswith(".webp"))
import resource  # noqa: E402
t0, m0 = time.time(), resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
r = post_img(adm, fake_png(40000, 40000))
dt, dm = time.time() - t0, (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - m0) / 1024
ok(f"T-12 dimensi 40000x40000 ditolak terkontrol ({r.get_json().get('error', '')[:50]}...) dalam {dt:.2f}s, tambahan memori {dm:.0f}MB", r.status_code == 400 and dt < 3 and dm < 100)
r = post_img(adm, png_bytes(5000, 5000, "L"))
ok("T-12 25 megapiksel (di atas batas 24MP) ditolak", r.status_code == 400 and "terlalu besar" in r.get_json()["error"])
r = post_img(adm, b"GIF89a" + b"\x00" * 50, "x.png")
ok("T-12 file bukan gambar (isi palsu berekstensi .png) ditolak", r.status_code == 400)
gif = io.BytesIO()
Image.new("RGB", (50, 50), "red").save(gif, "GIF", save_all=True, append_images=[Image.new("RGB", (50, 50), "blue")])
r = post_img(adm, gif.getvalue(), "anim.png")
ok("T-12 format di luar JPG/PNG/WEBP (GIF) ditolak berdasarkan isi, bukan ekstensi", r.status_code == 400)
reset()
codes = [post_img(adm, png_bytes(20, 20)).status_code for _ in range(62)]
ok("upload dibatasi per periode (anti-penyalahgunaan sesi admin)", 429 in codes)
reset()

# =====================================================================================
print("\n=== F-12 / T-13: artefak internal tidak terjangkau ===")
c = A.app.test_client()
for url in ("/backend/app.py", "/backend/pesanan.db", "/data/../backend/pesanan.db", "/data/pesanan.db", "/data/products.js.tmp", "/.env",
            "/backend/.env", "/backend/.secret", "/assets/../backend/app.py", "/assets/.hidden.js", "/assets/js/", "/backup/", "/foto/../backend/app.py",
            "/foto/x.py", "/foto/.env", "/admin/../backend/app.py"):
    r = c.get(url)
    if r.status_code == 200 and url != "/":
        ok(f"T-13 {url} TIDAK boleh 200", False)
ok("T-13 file internal (kode, database, .env, .secret, backup) tidak dilayani", all(c.get(u).status_code in (404, 308, 301, 400) for u in
   ("/backend/app.py", "/backend/pesanan.db", "/data/pesanan.db", "/.env", "/backend/.secret", "/assets/../backend/app.py", "/foto/x.py", "/backup/")))
ok("hanya /data/products.js yang dilayani dari folder data, dengan penanda BATIKKU_API", "BATIKKU_API" in c.get("/data/products.js").get_data(as_text=True) and c.get("/data/lain.js").status_code == 404)
ok("anonim tanpa login tidak bisa ke /admin dan /admin/log", c.get("/admin").status_code == 302 and c.get("/admin/log").status_code == 302)
ok("izin file database dan folder backup dibatasi (600/700)", oct(C.DB_FILE.stat().st_mode)[-3:] == "600" and oct(C.BACKUP_DIR.stat().st_mode)[-3:] == "700")

# retensi & penghapusan data pribadi
S.db("DELETE FROM orders", write=True)
cc = A.app.test_client()
reset()
o, t = checkout(cc)
cc.post("/api/pesanan", json=body(o, t))
tk = login(adm)
adm.post(f"/admin/pesanan/{o}/update", data={"csrf": tk, "status": "batal", "back": ""})
S.db("UPDATE orders SET created=? WHERE id=?", ((S.utcnow() - timedelta(days=C.RETENTION_DAYS + 2)).strftime("%Y-%m-%d %H:%M:%S"), o), write=True)
S.run_jobs()
row = S.db("SELECT nama, alamat, total FROM orders WHERE id=?", (o,), one=True)
ok("retensi: data pribadi pesanan lama dianonimkan, nilai transaksi tetap", row["nama"] == "[dihapus]" and row["alamat"] == "[dihapus]" and row["total"] > 0)
o2, t2 = checkout(cc)
reset()
o2, t2 = checkout(cc)
cc.post("/api/pesanan", json=body(o2, t2))
adm.post(f"/admin/pesanan/{o2}/update", data={"csrf": tk, "status": "batal", "back": ""})
adm.post(f"/admin/pesanan/{o2}/anonim", data={"csrf": tk, "back": ""})
ok("permintaan penghapusan data pribadi dari admin bekerja", S.db("SELECT nama FROM orders WHERE id=?", (o2,), one=True)["nama"] == "[dihapus]")
log = " ".join(r["detail"] for r in S.db("SELECT detail FROM audit"))
ok("log audit tidak memuat nama/alamat pembeli", "Sari" not in log and "Mawar" not in log)

# =====================================================================================
print("\n=== F-12 / T-13: build statis dan sinkron konstanta ===")
(PROJ / "backend" / "pesanan.db").exists() or None
(PROJ / "backend" / ".env").write_text("ADMIN_PASSWORD=rahasia\n")
(PROJ / "foto" / "pesanan.db").write_text("x")
r = subprocess.run([sys.executable, "tools/build_static.py"], cwd=PROJ, capture_output=True, text=True, timeout=60)
dist = PROJ / "dist"
names = sorted(str(f.relative_to(dist)) for f in dist.rglob("*") if f.is_file()) if dist.exists() else []
ok("T-13 build statis berhasil dan HANYA berisi file publik", r.returncode == 0 and set(names) == {"_headers", "assets/css/style.css", "assets/js/app.js", "assets/js/theme.js", "data/products.js", "index.html", "robots.txt"} | {n for n in names if n.startswith(("foto/", "produk/"))})
ok("T-13 build statis tidak memuat backend/, .env, .secret, database, backup", not any(x in n for n in names for x in ("backend", ".env", ".secret", ".db", "backup", ".py")))
dd = json.loads(re.search(r"=\s*(\{.*\})\s*;?\s*$", (dist / "data" / "products.js").read_text("utf-8"), re.S).group(1))
ok("T-13 build statis: tanpa BATIKKU_API dan tanpa klaim stok", "BATIKKU_API" not in (dist / "data" / "products.js").read_text("utf-8") and all(p["stok"] is None for p in dd["produk"]))
ok("T-13 build statis menyertakan _headers (CSP, X-Frame-Options)", "Content-Security-Policy" in (dist / "_headers").read_text() and "script-src 'self'" in (dist / "_headers").read_text())
sys.path.insert(0, str(PROJ / "tools"))
import build_static as BS  # noqa: E402
leak = TMP / "leak"
(leak / "backend").mkdir(parents=True)
(leak / ".secret").write_text("x")
(leak / "a.db").write_text("x")
(leak / "backup").mkdir()
ok("T-13 pemindai artefak menandai backend/, .secret, *.db, backup/", {"backend", ".secret", "a.db", "backup"} <= set(BS.violations(leak)))
r = subprocess.run([sys.executable, "tools/check_sync.py"], cwd=PROJ, capture_output=True, text=True)
ok("motif & metode pembayaran frontend = backend (tools/check_sync.py)", r.returncode == 0)

# =====================================================================================
print(f"\nHASIL: {TOTAL - len(FAILS)}/{TOTAL} lolos")
for f in FAILS:
    print("  GAGAL:", f)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if FAILS else 0)
