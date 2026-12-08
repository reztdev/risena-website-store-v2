"""Regresi admin panel (Playwright): login, galeri foto, stok (aman dari timpaan), pesanan, pengaturan.
Jalankan:  python tests/test_admin.py"""
import json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright

SRC = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="batikku-admin-"))
PROJ = TMP / "batikku"
shutil.copytree(SRC, PROJ, ignore=shutil.ignore_patterns("pesanan.db*", ".secret", "backup", "__pycache__", "dist", ".*.lock", ".git"))
PORT, BASE = 5072, "http://127.0.0.1:5072"
FAILS, TOTAL = [], 0


def ok(label, cond):
    global TOTAL
    TOTAL += 1
    print(("LOLOS  " if cond else "GAGAL  ") + label)
    if not cond:
        FAILS.append(label)


def cat():
    return json.loads(re.search(r"=\s*(\{.*\})\s*;?\s*$", (PROJ / "data" / "products.js").read_text("utf-8"), re.S).group(1))


def q(sqlq, *a):
    con = sqlite3.connect(PROJ / "backend" / "pesanan.db", timeout=10)
    r = con.execute(sqlq, a).fetchall()
    con.commit()
    con.close()
    return r


for i, col in enumerate(["#b5651d", "#2f5d4a", "#1f3a5f"]):
    Image.new("RGB", (1200, 1500), col).save(TMP / f"f{i}.jpg")
env = {**os.environ, "PORT": str(PORT), "POW_BITS": "0", "MIN_FILL_SECONDS": "0", "ENABLE_SCHEDULER": "0", "ADMIN_PASSWORD": "admin123"}
for k in ("PUBLIC", "HTTPS", "TURNSTILE_SITE_KEY", "ADMIN_LOCAL_ONLY", "TRUST_PROXY"):
    env.pop(k, None)
srv = subprocess.Popen([sys.executable, "app.py"], cwd=PROJ / "backend", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        try:
            urllib.request.urlopen(BASE + "/api/stok", timeout=1)
            break
        except Exception:
            time.sleep(0.3)
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1100, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if "Content Security Policy" in m.text else None)
        pg.on("dialog", lambda d: d.accept())
        pg.route("**/fonts.googleapis.com/**", lambda r: r.abort())
        pg.goto(BASE + "/admin")
        ok("tanpa login /admin diarahkan ke halaman login", "/admin/login" in pg.url)
        pg.fill("[name=user]", "admin"); pg.fill("[name=password]", "admin123"); pg.click("button.btn")
        pg.wait_for_url("**/admin")
        ok("login berhasil; dashboard menampilkan peringatan penjadwal (belum berjalan)", "Penjadwal tidak berjalan" in pg.inner_text("main"))
        # --- produk baru dengan 3 foto, stok, harga coret, link Shopee
        pg.goto(BASE + "/admin/produk/baru")
        pg.fill("[name=nama]", "Tas Uji Admin"); pg.fill("[name=kategori]", "Tas"); pg.fill("[name=harga]", "100000")
        pg.fill("[name=harga_coret]", "120000"); pg.fill("[name=stok]", "5"); pg.fill("[name=shopee]", "https://shopee.co.id/abc")
        pg.set_input_files("#gfile", [str(TMP / "f0.jpg"), str(TMP / "f1.jpg"), str(TMP / "f2.jpg")])
        end = time.time() + 15
        while pg.locator("#gl .gi").count() < 3 and time.time() < end:
            time.sleep(0.2)
        pg.click("button.btn:has-text('Simpan')")
        pg.wait_for_url("**/admin")
        prod = next(x for x in cat()["produk"] if x["nama"] == "Tas Uji Admin")
        pid = prod["id"]
        ok("produk baru tersimpan dengan 3 foto, sampul=foto pertama, harga coret, link Shopee", len(prod["galeri"]) == 3 and prod["foto"] == prod["galeri"][0] and prod["harga_coret"] == 120000 and prod["shopee"].startswith("https://"))
        ok("stok tersimpan di DATABASE (sumber kebenaran) = 5 dan snapshot katalog = 5", q("SELECT qty FROM stock WHERE pid=?", pid) == [(5,)] and prod["stok"] == 5)
        ok("foto ada di disk", all((PROJ / f).exists() for f in prod["galeri"]))
        # --- reservasi lewat API, lalu admin mengedit kolom lain: stok TIDAK boleh ditimpa
        q("UPDATE stock SET qty=2 WHERE pid=?", pid)                          # meniru 3 unit sudah dipesan pembeli
        pg.goto(BASE + f"/admin/produk/{pid}/edit")
        stok_form = pg.input_value("[name=stok]")
        q("UPDATE stock SET qty=1 WHERE pid=?", pid)                          # pembeli lain memesan 1 lagi selagi admin mengedit
        pg.fill("[name=harga]", "110000")
        pg.click("button.btn:has-text('Simpan')"); pg.wait_for_url("**/admin")
        ok("admin mengubah harga saja: stok berjalan (1) TIDAK tertimpa nilai lama form (2)", q("SELECT qty FROM stock WHERE pid=?", pid) == [(1,)] and next(x for x in cat()["produk"] if x["id"] == pid)["harga"] == 110000)
        ok("snapshot katalog ikut menyesuaikan stok database", next(x for x in cat()["produk"] if x["id"] == pid)["stok"] == 1)
        pg.goto(BASE + f"/admin/produk/{pid}/edit")
        pg.fill("[name=stok]", "9"); pg.click("button.btn:has-text('Simpan')"); pg.wait_for_url("**/admin")
        ok("admin sengaja mengubah stok -> database mengikuti (9)", q("SELECT qty FROM stock WHERE pid=?", pid) == [(9,)])
        # --- validasi form
        pg.goto(BASE + f"/admin/produk/{pid}/edit")
        pg.fill("[name=harga_coret]", "50000"); pg.click("button.btn:has-text('Simpan')")
        ok("harga coret <= harga ditolak dengan pesan", "Harga coret harus lebih besar" in pg.inner_text("main"))
        pg.fill("[name=harga_coret]", ""); pg.fill("[name=shopee]", "http://bukan-https")
        pg.click("button.btn:has-text('Simpan')")
        ok("link Shopee non-HTTPS ditolak", "https://" in pg.inner_text("main") and "harus diawali" in pg.inner_text("main"))
        # --- pesanan: alur penuh dari admin
        con_id = None
        env_api = urllib.request
        # buat order lewat API (POW_BITS=0 -> mode none)
        import http.cookiejar
        cj = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        def post(path, body):
            req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
            try:
                return json.loads(op.open(req).read())
            except urllib.error.HTTPError as e:
                return json.loads(e.read())
        post("/api/challenge", {})
        ck = post("/api/checkout", {})
        r = post("/api/pesanan", {"id": ck["id"], "token": ck["token"], "nama": "Sari Wulandari", "alamat": "Jl. Mawar 12, Bandung", "metode": "QRIS",
                                   "items": [{"id": pid, "qty": 2}]})
        ok("pesanan dari toko diterima via API", r.get("ok") is True and q("SELECT qty FROM stock WHERE pid=?", pid) == [(7,)])
        oid = ck["id"]
        pg.goto(BASE + "/admin/pesanan")
        ok("daftar pesanan menampilkan ID, status Menunggu konfirmasi, dan badge", oid in pg.inner_text("main") and "Menunggu konfirmasi" in pg.inner_text("main"))
        def set_status(val, **fields):
            card = pg.locator(".oc", has_text=oid)
            card.locator("select[name=status]").select_option(val)
            for k, v in fields.items():
                if k == "cek":
                    card.locator("[name=cek]").check()
                else:
                    card.locator(f"[name={k}]").fill(v)
            card.locator("button:has-text('Simpan')").click()
            pg.wait_for_load_state()
        set_status("dikonfirmasi")
        ok("menunggu -> dikonfirmasi (menunggu bayar)", q("SELECT status FROM orders WHERE id=?", oid) == [("dikonfirmasi",)])
        card = pg.locator(".oc", has_text=oid)
        ok("opsi status berikutnya dibatasi aturan alur (tidak ada 'Dikirim' sebelum dibayar)", "Dikirim" not in card.locator("select[name=status]").inner_text())
        set_status("dibayar")
        ok("dibayar tanpa cek mutasi + referensi ditolak", q("SELECT status FROM orders WHERE id=?", oid) == [("dikonfirmasi",)])
        set_status("dibayar", paid_ref="masuk 10.45 Rp 220.000 a.n. Sari", cek=True)
        ok("dibayar dengan cek mutasi + referensi diterima", q("SELECT status FROM orders WHERE id=?", oid) == [("dibayar",)])
        set_status("dikirim", resi="JNE123")
        set_status("selesai")
        ok("alur dibayar -> dikirim -> selesai", q("SELECT status FROM orders WHERE id=?", oid) == [("selesai",)])
        ok("tombol hapus data pribadi tersedia untuk pesanan selesai", pg.locator(".oc", has_text=oid).locator("button:has-text('Hapus data pribadi')").count() == 1)
        pg.goto(BASE + "/admin/log")
        ok("log aktivitas mencatat login, produk, status pesanan (tanpa nama pembeli)", "status pesanan" in pg.inner_text("main") and "login" in pg.inner_text("main") and "Sari" not in pg.inner_text("main"))
        # --- pesanan manual memakai stok juga
        pg.goto(BASE + "/admin/pesanan/baru")
        pg.fill("[name=nama]", "Budi"); pg.select_option("[name=p_0]", pid); pg.fill("[name=q_0]", "3")
        pg.click("button.btn:has-text('Simpan Pesanan')")
        ok("pesanan manual mengurangi stok (7 -> 4)", q("SELECT qty FROM stock WHERE pid=?", pid) == [(4,)])
        pg.goto(BASE + "/admin/pesanan/baru")
        pg.fill("[name=nama]", "Budi"); pg.select_option("[name=p_0]", pid); pg.fill("[name=q_0]", "50")
        pg.click("button.btn:has-text('Simpan Pesanan')")
        ok("pesanan manual melebihi stok ditolak", q("SELECT qty FROM stock WHERE pid=?", pid) == [(4,)])
        # --- pengaturan
        pg.goto(BASE + "/admin/pengaturan")
        pg.fill("[name=nama_toko]", "Risena"); pg.click("button.btn:has-text('Simpan Pengaturan')")
        ok("nama toko tersimpan dan tampil di storefront", cat()["nama_toko"] == "Risena")
        # --- hapus produk -> foto dan stok ikut bersih
        files = prod["galeri"]
        pg.goto(BASE + "/admin")
        pg.locator(".row", has_text="Tas Uji Admin").locator("form[data-confirm] button").click()
        pg.wait_for_load_state()
        ok("hapus produk membersihkan foto di disk dan baris stok", not any((PROJ / f).exists() for f in files) and q("SELECT COUNT(*) FROM stock WHERE pid=?", pid) == [(0,)])
        ok("tidak ada error JS / pelanggaran CSP di admin", errs == [])
        b.close()
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
print(f"\nHASIL: {TOTAL - len(FAILS)}/{TOTAL} lolos")
for f in FAILS:
    print("  GAGAL:", f)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if FAILS else 0)
