"""Uji Tahap 2 (Optimasi Produk): pemeriksa kualitas foto, teks alternatif per foto, penanda kelengkapan produk, kerangka di form admin.
Jalankan:  python tests/test_produk.py     (bagian browser butuh playwright)"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="batikku-produk-"))
PROJ = TMP / "batikku"
shutil.copytree(SRC, PROJ, ignore=shutil.ignore_patterns("pesanan.db*", ".secret", "backup", "__pycache__", "dist", ".*.lock", ".git"))
os.environ.update(ENABLE_SCHEDULER="0", POW_BITS="0", MIN_FILL_SECONDS="0", ADMIN_PASSWORD="admin123", HTTPS="0", PUBLIC="0")
for k in ("TURNSTILE_SITE_KEY", "ADMIN_LOCAL_ONLY", "ADMIN_ALLOW_IPS", "TRUST_PROXY"):
    os.environ.pop(k, None)
sys.path.insert(0, str(PROJ / "backend"))
import config as C  # noqa: E402
import imaging  # noqa: E402
import seo  # noqa: E402
import store as S  # noqa: E402
import app as A  # noqa: E402
from PIL import Image, ImageEnhance, ImageFilter  # noqa: E402

FAILS, TOTAL = [], 0


def ok(label, cond):
    global TOTAL
    TOTAL += 1
    print(("LOLOS  " if cond else "GAGAL  ") + label)
    if not cond:
        FAILS.append(label)


def noise(w, h):
    return Image.effect_noise((w, h), 64).convert("RGB")


def png(img):
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def has(ws, word):
    return any(word in w for w in ws)


print("\n=== Pemeriksa kualitas foto (peringatan, bukan penolakan) ===")
sharp = noise(1200, 1200)
ok("foto tajam, 1200x1200, terang normal: tanpa peringatan", imaging.quality_warnings(sharp) == [])
ok("resolusi kecil (400x400) diperingatkan", has(imaging.quality_warnings(noise(400, 400)), "Resolusi kecil"))
ok("foto terlalu memanjang (3000x1000) diperingatkan akan terpotong", has(imaging.quality_warnings(noise(3000, 1000)), "memanjang"))
ok("foto buram diperingatkan", has(imaging.quality_warnings(sharp.filter(ImageFilter.GaussianBlur(14))), "buram"))
ok("foto polos/kosong dianggap buram/polos", has(imaging.quality_warnings(Image.new("RGB", (1200, 1200), "#888888")), "polos"))
ok("foto terlalu gelap diperingatkan", has(imaging.quality_warnings(ImageEnhance.Brightness(sharp).enhance(0.12)), "gelap"))
ok("foto terlalu terang diperingatkan", has(imaging.quality_warnings(ImageEnhance.Brightness(sharp).enhance(4.0)), "terang"))
ok("beberapa masalah sekaligus dilaporkan bersamaan", len(imaging.quality_warnings(ImageEnhance.Brightness(noise(400, 400)).enhance(0.12))) >= 2)

c = A.app.test_client()
tk = re.search(r'name="csrf" value="([^"]+)"', c.get("/admin/login").get_data(as_text=True)).group(1)
c.post("/admin/login", data={"csrf": tk, "user": "admin", "password": "admin123"})
tk = re.search(r'name="csrf" value="([^"]+)"', c.get("/admin/produk/baru").get_data(as_text=True)).group(1)


def upload(img):
    S.db("DELETE FROM ratelimit", write=True)
    r = c.post("/admin/upload", data={"file": (io.BytesIO(png(img)), "a.png")}, headers={"X-CSRF": tk}, content_type="multipart/form-data")
    return r.status_code, r.get_json()


st, j = upload(sharp)
ok("upload foto bagus: berhasil, daftar peringatan kosong", st == 200 and j["ok"] and j["warnings"] == [])
st, j = upload(noise(300, 300))
ok("upload foto kecil: TETAP berhasil dan menyertakan peringatan (tidak memblokir)", st == 200 and j["ok"] and has(j["warnings"], "Resolusi kecil") and (C.ROOT / j["path"]).exists())
st, j = upload(Image.new("RGB", (1000, 1000), "white"))
ok("upload foto putih polos: berhasil + peringatan terang/polos", st == 200 and (has(j["warnings"], "terang") or has(j["warnings"], "polos")))
print("\n=== Kelengkapan produk ===")
good = {"galeri": ["foto/aaaaaaaaaaaa.webp"] * 3, "deskripsi": "Tote bag kanvas berlapis kain batik, kuat dipakai sehari-hari ke kampus atau kantor.",
        "spesifikasi": ["Ukuran: ± 38 x 35 cm", "Berat: ± 300 g", "Bahan: kanvas"]}
ok("produk lengkap -> tidak ada kekurangan", S.completeness(good) == [])
ok("foto kurang dari 3 dilaporkan dengan jumlahnya", S.completeness(dict(good, galeri=["foto/aaaaaaaaaaaa.webp"] * 2)) == ["foto (2/3)"])
ok("tanpa foto sama sekali", S.completeness(dict(good, galeri=[], foto="")) == ["foto (0/3)"])
ok("deskripsi pendek dilaporkan", S.completeness(dict(good, deskripsi="Tas batik")) == ["deskripsi"])
ok("deskripsi yang masih kerangka ('...' atau [ ]) dilaporkan", S.completeness(dict(good, deskripsi="[Kalimat pembuka] " + "x" * 80)) == ["deskripsi"] and S.completeness(dict(good, deskripsi="Cocok untuk: ... " + "x" * 80)) == ["deskripsi"])
ok("ukuran/berat tanpa angka (kerangka belum diisi) dilaporkan", S.completeness(dict(good, spesifikasi=["Ukuran: ± ... x ... cm", "Berat: ± ... g"])) == ["ukuran", "berat"])
ok("berat tidak ada -> hanya berat dilaporkan; nama kunci tidak peka huruf besar/kecil", S.completeness(dict(good, spesifikasi=["UKURAN : 30 cm"])) == ["berat"])

print("\n=== Teks alternatif foto: penyimpanan, urutan, dan tampilan ===")
paths = []
for i in range(3):
    paths.append(upload(noise(1000, 1000))[1]["path"])
base = {"csrf": tk, "nama": "Tas Uji Alt", "kategori": "Tas", "harga": "100000", "ikon": "bag", "tag": "", "terjual": "0", "aktif": "on",
        "deskripsi": "Tas batik uji dengan deskripsi cukup panjang untuk dinilai lengkap oleh sistem kelengkapan.", "spesifikasi": "Ukuran: ± 30 x 25 cm\nBerat: ± 250 g"}
r = c.post("/admin/produk/baru", data={**base, "galeri": paths + ["foto/tidak-ada.webp"], "galeri_alt": ["  Tas   tampak   depan  ", "x" * 300, "<b>belakang</b>", "alt orphan"]})
p = next(x for x in S.load()["produk"] if x["nama"] == "Tas Uji Alt")
ok("alt tersimpan sejajar foto; spasi dirapikan; dipotong 140; alt milik path tidak valid dibuang", p["galeri"] == paths and p["galeri_alt"][0] == "Tas tampak depan" and len(p["galeri_alt"][1]) == 140 and len(p["galeri_alt"]) == 3)
pid = p["id"]
c.post(f"/admin/produk/{pid}/edit", data={**base, "galeri": [paths[2], paths[0], paths[1]], "galeri_alt": ["C", "A", "B"]})
p = S.find(S.load(), pid)
ok("urutan foto diubah: alt ikut berpindah sejajar (C, A, B)", p["galeri"] == [paths[2], paths[0], paths[1]] and p["galeri_alt"] == ["C", "A", "B"] and p["foto"] == paths[2])
form = c.get(f"/admin/produk/{pid}/edit").get_data(as_text=True)
ok("form edit menampilkan alt tersimpan di kolom per foto", len(re.findall(r'name="galeri_alt"', form)) == 3 and 'value="C"' in form and 'value="A"' in form)
c.post(f"/admin/produk/{pid}/edit", data={**base, "galeri": paths, "galeri_alt": ['"><script>alert(1)</script>', "", ""]})
page = seo.render_product(dict(S.load(), url="https://x.example"), S.find(S.load(), pid))
ok("halaman SEO memakai alt tersimpan; alt kosong memakai cadangan 'Nama – foto N'; alt berbahaya di-escape",
   "&lt;script&gt;" in page and "<script>alert(1)" not in page and 'alt="Tas Uji Alt – foto 2"' in page and 'alt="Tas Uji Alt – foto 3"' in page)
ok("checklist SEO menyertakan butir teks alternatif foto", any("teks alternatif" in x[1] for x in seo.audit(S.load())))

print("\n=== Dashboard: penanda kelengkapan ===")
html = c.get("/admin").get_data(as_text=True)
lengkap = len(re.findall(r'data-lengkap="1"', html))
ok("dashboard menampilkan ringkasan 'X dari Y produk lengkap' dan tombol filter", re.search(r"<b>\d+</b> dari \d+ produk lengkap", html) and 'data-flt="kurang"' in html)
ok("baris produk diberi badge Kurang atau Lengkap", "Kurang:" in html and "Lengkap" in html and f"<b>{lengkap}</b>" in html)

print("\n=== Browser: kerangka form, peringatan upload, urutan alt, filter ===")
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None
if sync_playwright:
    for i, (img, n) in enumerate([(noise(1000, 1000), "ok.png"), (noise(300, 300), "kecil.png"), (Image.new("RGB", (1000, 1000), "#777"), "polos.png")]):
        img.save(TMP / n)
    srv = subprocess.Popen([sys.executable, "app.py"], cwd=PROJ / "backend", env={**os.environ, "PORT": "5074"}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    B = "http://127.0.0.1:5074"
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(B + "/api/stok", timeout=1)
                break
            except Exception:
                time.sleep(0.3)
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            pg = b.new_page(viewport={"width": 1100, "height": 1000})
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("console", lambda m: errs.append(m.text) if "Content Security Policy" in m.text else None)
            pg.on("dialog", lambda d: d.accept())
            pg.route("**/fonts.googleapis.com/**", lambda r: r.abort())
            pg.goto(B + "/admin/login")
            pg.fill("[name=user]", "admin"); pg.fill("[name=password]", "admin123"); pg.click("button.btn")
            pg.wait_for_url("**/admin")
            pg.goto(B + "/admin/produk/baru")
            ok("panduan foto & deskripsi tersedia di form", "Panduan foto" in pg.inner_text("main"))
            pg.fill("[name=nama]", "Tas Kerangka"); pg.fill("[name=kategori]", "Tas"); pg.fill("[name=harga]", "90000")
            pg.click("[data-fill=deskripsi]"); pg.click("[data-fill=spesifikasi]")
            ok("tombol kerangka mengisi deskripsi dan spesifikasi", "[Kalimat pembuka" in pg.input_value("[name=deskripsi]") and "Ukuran: ±" in pg.input_value("[name=spesifikasi]"))
            ok("penghitung huruf deskripsi tampil dan memperingatkan bila < 60", "huruf" in pg.inner_text("#dcount"))
            pg.set_input_files("#gfile", [str(TMP / "ok.png"), str(TMP / "kecil.png"), str(TMP / "polos.png")])
            end = time.time() + 20
            while pg.locator("#gl .gi").count() < 3 and time.time() < end:
                time.sleep(0.2)
            warns = pg.locator("#gl .gw").all_inner_texts()
            ok("peringatan kualitas tampil di bawah foto yang bermasalah saja", len(warns) == 3 and warns[0].strip() == "" and "Resolusi kecil" in warns[1] and warns[2].strip() != "")
            for i, t in enumerate(["Tampak depan", "Tampak belakang", "Detail jahitan"]):
                pg.locator("#gl .gi").nth(i).locator(".galt").fill(t)
            pg.locator("#gl .gi").nth(1).locator("[data-gm='-1']").click()
            pg.click("button.btn:has-text('Simpan')"); pg.wait_for_url("**/admin")
            prod = next(x for x in S.load()["produk"] if x["nama"] == "Tas Kerangka")
            ok("simpan lewat UI: urutan foto dan alt tetap sejajar setelah geser (belakang, depan, detail)", prod["galeri_alt"] == ["Tampak belakang", "Tampak depan", "Detail jahitan"])
            row = pg.locator(".row", has_text="Tas Kerangka").inner_text()
            row = row.lower()
            ok("produk dengan kerangka belum diisi ditandai Kurang: deskripsi, ukuran, berat", "kurang" in row and "deskripsi" in row and "ukuran" in row and "berat" in row)
            pg.goto(B + f"/admin/produk/{prod['id']}/edit")
            pg.fill("[name=deskripsi]", "Tas batik kecil untuk harian, dijahit rapi dari kain perca pilihan, muat dompet dan ponsel.")
            pg.fill("[name=spesifikasi]", "Ukuran: ± 22 x 16 cm\nBerat: ± 220 g")
            pg.click("button.btn:has-text('Simpan')"); pg.wait_for_url("**/admin")
            ok("setelah diisi: badge berubah menjadi Lengkap", "lengkap" in pg.locator(".row", has_text="Tas Kerangka").inner_text().lower() and "kurang" not in pg.locator(".row", has_text="Tas Kerangka").inner_text().lower())
            pg.click("[data-flt=kurang]")
            vis = pg.evaluate("[...document.querySelectorAll('#list .row')].filter(r=>r.style.display!=='none').every(r=>r.dataset.lengkap==='0')")
            ok("filter 'Belum lengkap' hanya menyisakan produk yang kurang", vis and not pg.locator(".row", has_text="Tas Kerangka").is_visible())
            # tampilan toko: aria-label dari alt
            sp = b.new_page(viewport={"width": 390, "height": 800})
            sp.route("**/fonts.googleapis.com/**", lambda r: r.abort())
            sp.goto(f"{B}/#item-{prod['id']}")
            sp.wait_for_selector(".gs")
            labels = sp.evaluate("[...document.querySelectorAll('.gs')].map(e=>e.getAttribute('aria-label'))")
            ok("toko: tiap foto galeri memiliki teks alternatif dari admin (role=img + aria-label)", labels == ["Tampak belakang", "Tampak depan", "Detail jahitan"])
            ok("toko: thumbnail memakai alt sebagai nama aksesibel", sp.evaluate("[...document.querySelectorAll('.th2')].map(e=>e.getAttribute('aria-label'))") == labels)
            ok("tidak ada error JS atau pelanggaran CSP", errs == [])
            b.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()
else:
    print("(bagian browser dilewati: playwright tidak terpasang)")

print(f"\nHASIL: {TOTAL - len(FAILS)}/{TOTAL} lolos")
for f in FAILS:
    print("  GAGAL:", f)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if FAILS else 0)
