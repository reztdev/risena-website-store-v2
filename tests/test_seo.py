"""Uji SEO dasar (Tahap 1): meta tag, halaman produk, sitemap, robots, JSON-LD, build statis, dan judul per tampilan.
Jalankan:  python tests/test_seo.py      (bagian browser butuh playwright; dilewati bila tidak ada)"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="batikku-seo-"))
PROJ = TMP / "batikku"
shutil.copytree(SRC, PROJ, ignore=shutil.ignore_patterns("pesanan.db*", ".secret", "backup", "__pycache__", "dist", ".*.lock", ".git"))
os.environ.update(ENABLE_SCHEDULER="0", POW_BITS="0", MIN_FILL_SECONDS="0", ADMIN_PASSWORD="admin123", HTTPS="0", PUBLIC="0")
for k in ("TURNSTILE_SITE_KEY", "ADMIN_LOCAL_ONLY", "ADMIN_ALLOW_IPS", "TRUST_PROXY"):
    os.environ.pop(k, None)
sys.path.insert(0, str(PROJ / "backend"))
import config as C  # noqa: E402
import seo  # noqa: E402
import store as S  # noqa: E402
import app as A  # noqa: E402
from PIL import Image  # noqa: E402

FAILS, TOTAL = [], 0


def ok(label, cond):
    global TOTAL
    TOTAL += 1
    print(("LOLOS  " if cond else "GAGAL  ") + label)
    if not cond:
        FAILS.append(label)


def ldblocks(h):
    return [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)]


def cat():
    return S.load()


URL = "https://batikku.example"
base = {"nama_toko": "Batikku", "url": URL, "wa": "6281234567890", "gsc": "", "deskripsi_toko": "",
        "banner": [], "produk": [
            {"id": "t1", "nama": "Tote Bag Batik", "kategori": "Tas", "harga": 89000, "harga_coret": 105000, "foto": "", "galeri": [], "aktif": True, "stok": 5,
             "deskripsi": "Tote bag kanvas berlapis kain batik, kuat untuk dipakai sehari-hari ke kampus, kantor, atau belanja.", "spesifikasi": ["Ukuran: 38 x 35 cm", "Bahan: Kanvas + batik"], "shopee": "https://shopee.co.id/x"},
            {"id": "tote-bag-batik-1a93", "nama": "Tote Bag Batik", "kategori": "Tas", "harga": 99000, "aktif": True, "deskripsi": "", "spesifikasi": []},
            {"id": "x9", "nama": "Disembunyikan", "kategori": "Tas", "harga": 1000, "aktif": False, "deskripsi": "rahasia", "spesifikasi": []}]}

# ====================================================================== unit
print("\n=== Unit: slug, potong deskripsi, redirect ===")
p0, p1, px = base["produk"]
ok("slug: nama + id", seo.product_slug(p0) == "tote-bag-batik-t1")
ok("slug: id yang sudah memuat nama tidak digandakan", seo.product_slug(p1) == "tote-bag-batik-1a93")
ok("find_product: slug persis", seo.find_product(base, "tote-bag-batik-t1") == (p0, True))
ok("find_product: slug lama (nama berubah) dikenali lewat id -> exact False", seo.find_product(base, "nama-lama-t1") == (p0, False))
ok("find_product: tidak ada", seo.find_product(base, "tidak-ada") == (None, False))
t = seo.truncate("kata " * 80)
ok("deskripsi dipotong ≤ 156 karakter di batas kata dengan elipsis", len(t) <= 156 and t.endswith("…") and not t[:-1].endswith(" "))

print("\n=== Unit: index (meta, canonical, Open Graph, JSON-LD, tautan produk) ===")
idx = (SRC / "index.html").read_text("utf-8")
h = seo.render_index(idx, dict(base, gsc="abcDEF123456xyz", deskripsi_toko="Toko tas batik handmade dari perajin lokal Pekalongan."))
ok("title dan meta description ada", "<title>Batikku – Tas, Dompet &amp; Souvenir Batik Handmade</title>" in h and 'name="description" content="Toko tas batik' in h)
ok("canonical memakai URL situs", f'<link rel="canonical" href="{URL}/">' in h)
ok("Open Graph + Twitter card", 'property="og:title"' in h and f'property="og:url" content="{URL}/"' in h and 'name="twitter:card"' in h)
ok("kode verifikasi Google Search Console disisipkan", '<meta name="google-site-verification" content="abcDEF123456xyz">' in h)
lds = ldblocks(h)
ok("JSON-LD Organization + WebSite valid (JSON) dan memuat kontak WhatsApp", {b["@type"] for b in lds} == {"Organization", "WebSite"} and lds[0]["contactPoint"]["telephone"] == "+6281234567890")
ok("tautan katalog hanya produk aktif", 'href="produk/tote-bag-batik-t1"' in h and "x9" not in h and "Disembunyikan" not in h)
h2 = seo.render_index(idx, dict(base, url=""))
ok("tanpa URL situs: tidak ada canonical/og:url palsu", "canonical" not in h2 and "og:url" not in h2)
ok("penanda SEO diganti tepat satu kali (tidak ada tag title ganda)", h.count("<title>") == 1)

print("\n=== Unit: halaman produk ===")
S.set_stock("t1", 5)
pg = seo.render_product(base, p0)
ok("halaman produk memuat h1, harga, deskripsi, spesifikasi sebagai TEKS", "<h1>Tote Bag Batik</h1>" in pg and "Rp 89.000" in pg and "kuat untuk dipakai" in pg and "<td>Ukuran</td><td>38 x 35 cm</td>" in pg)
ok("title produk berisi nama + kategori + toko", "<title>Tote Bag Batik – Tas Batik Handmade | Batikku</title>" in pg)
ok("canonical produk = URL situs + /produk/slug", f'<link rel="canonical" href="{URL}/produk/tote-bag-batik-t1">' in pg)
pl = ldblocks(pg)
prod = next(b for b in pl if b["@type"] == "Product")
ok("JSON-LD Product: harga IDR, tersedia, SKU", prod["offers"]["price"] == "89000" and prod["offers"]["priceCurrency"] == "IDR" and prod["offers"]["availability"].endswith("InStock") and prod["sku"] == "t1")
ok("JSON-LD tidak mengarang rating/ulasan", "aggregateRating" not in prod and "review" not in prod)
ok("JSON-LD BreadcrumbList ada", any(b["@type"] == "BreadcrumbList" for b in pl))
ok("CTA menuju toko: ../#item-t1; aset memakai jalur relatif", 'href="../#item-t1"' in pg and 'href="../assets/css/style.css"' in pg)
oos = seo.render_product(dict(base, produk=[dict(p0, stok=0)]), dict(p0, stok=0))
ok("stok 0 -> JSON-LD OutOfStock", ldblocks(oos)[0]["offers"]["availability"].endswith("OutOfStock") and "Stok habis" in oos)
ok("produk tanpa deskripsi memakai teks cadangan, tanpa error", "handmade dari kain batik pilihan" in seo.render_product(base, p1))

print("\n=== Unit: XSS pada halaman SEO ===")
ev = dict(p0, nama="<img src=x onerror=alert(1)>", deskripsi="</script><script>alert(1)</script>\n\"'><svg onload=alert(2)>", kategori='"><b>x',
          spesifikasi=["<i>a</i>: <u>b</u>"], shopee="javascript:alert(1)", foto='foto/x" onerror="alert(3)', galeri=['foto/y" onerror="alert(4)'])
evd = dict(base, nama_toko="<script>x</script>", produk=[ev], gsc='"><script>alert(5)</script>', deskripsi_toko="</script><script>alert(6)</script>")
bad = seo.render_product(evd, ev) + seo.render_index(idx, evd)
scripts = re.findall(r"<script\b[^>]*>", bad)
ok("tidak ada skrip inline sisipan (hanya file .js bawaan dan JSON-LD)", all((re.search(r'src="(\.\./)?(assets/js/(theme|app)\.js|data/products\.js)"', s) or "ld+json" in s) for s in scripts))
ok("tidak ada elemen/atribut berbahaya yang lolos", not re.search(r"<img src=x|<svg onload|<b>x|<i>a|onerror=\"alert", bad) and "javascript:" not in bad)
ok("JSON-LD tetap JSON valid dan mengembalikan teks asli (aman di dalam script)", ldblocks(seo.render_product(evd, ev))[0]["name"] == ev["nama"])
ok("string '</script>' tidak muncul di dalam JSON-LD", all("</script" not in b for b in re.findall(r'ld\+json">(.*?)</script>', bad, re.S)))

print("\n=== Unit: sitemap dan robots ===")
sm = ET.fromstring(seo.render_sitemap(base))
locs = [e.text for e in sm.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
ok("sitemap: XML valid, absolut, beranda + produk aktif saja", locs == [URL + "/", URL + "/produk/tote-bag-batik-t1", URL + "/produk/tote-bag-batik-1a93"])
ok("sitemap: tanpa lastmod karangan", "lastmod" not in seo.render_sitemap(base))
rb = seo.render_robots(base)
ok("robots.txt: Allow, Disallow /admin dan /api, baris Sitemap", "Allow: /" in rb and "Disallow: /admin" in rb and "Disallow: /api/" in rb and f"Sitemap: {URL}/sitemap.xml" in rb)
ok("robots.txt statis: tanpa Disallow admin; tanpa URL: tanpa baris Sitemap", "Disallow" not in seo.render_robots(base, backend=False) and "Sitemap" not in seo.render_robots(dict(base, url="")))
au = seo.audit(dict(base, produk=[p0]))
ok("audit: URL siap, deskripsi toko/GSC belum", au[0][0] is True and au[1][0] is False and au[2][0] is False)

# ====================================================================== Flask
print("\n=== Flask: rute SEO dan pengaturan admin ===")
(PROJ / "data" / "products.js").write_text("window.BATIKKU = " + json.dumps(dict(base, url=""), ensure_ascii=False) + ";\n", "utf-8")
S.db("DELETE FROM stock", write=True)
S.seed_stock()
c = A.app.test_client()
r = c.get("/")
ok("/ : 200 HTML dengan title dan meta description", r.status_code == 200 and "text/html" in r.content_type and "<title>Batikku" in r.get_data(as_text=True))
slug = seo.product_slug(p0)
r = c.get(f"/produk/{slug}")
ok("/produk/<slug>: 200, HTML, berisi h1 dan JSON-LD", r.status_code == 200 and "text/html" in r.content_type and "<h1>Tote Bag Batik</h1>" in r.get_data(as_text=True) and ldblocks(r.get_data(as_text=True)))
ok("halaman produk memakai CSP ketat + X-Frame-Options", "script-src 'self'" in r.headers["Content-Security-Policy"] and r.headers["X-Frame-Options"] == "SAMEORIGIN")
ok("produk tersembunyi dan slug tak dikenal -> 404", c.get("/produk/disembunyikan-x9").status_code == 404 and c.get("/produk/tidak-ada").status_code == 404)
r = c.get("/produk/nama-lama-t1")
ok("slug lama diarahkan 301 ke slug baru", r.status_code == 301 and r.headers["Location"].endswith(f"/produk/{slug}"))
r = c.get("/sitemap.xml")
ET.fromstring(r.get_data())
ok("/sitemap.xml: XML valid, tanpa URL situs memakai domain permintaan (tidak kosong)", r.status_code == 200 and "application/xml" in r.content_type and "http://localhost/produk/" in r.get_data(as_text=True))
ok("/robots.txt: text/plain dan menunjuk sitemap", "text/plain" in c.get("/robots.txt").content_type and "Sitemap: http://localhost/sitemap.xml" in c.get("/robots.txt").get_data(as_text=True))
S.set_stock("t1", 0)
ok("stok database 0 -> halaman produk OutOfStock (stok dari database, bukan file)", "OutOfStock" in c.get(f"/produk/{slug}").get_data(as_text=True))
S.set_stock("t1", 5)

adm = A.app.test_client()
tk = re.search(r'name="csrf" value="([^"]+)"', adm.get("/admin/login").get_data(as_text=True)).group(1)
adm.post("/admin/login", data={"csrf": tk, "user": "admin", "password": "admin123"})
tk = re.search(r'name="csrf" value="([^"]+)"', adm.get("/admin/pengaturan").get_data(as_text=True)).group(1)
page = adm.get("/admin/pengaturan").get_data(as_text=True)
ok("pengaturan: ada checklist SEO dan kolom URL/deskripsi/kode Google", "Checklist SEO" in page and 'name="url"' in page and 'name="deskripsi_toko"' in page and 'name="gsc"' in page)


def save_settings(**kw):
    form = {"csrf": tk, "nama_toko": "Batikku", "wa": "6281234567890", "atas_0": "A", "judul_0": "B", "foto_lama_0": "", "url": "", "deskripsi_toko": "", "gsc": ""}
    form.update(kw)
    return adm.post("/admin/pengaturan", data=form, content_type="multipart/form-data")


save_settings(url="javascript:alert(1)")
ok("URL situs tidak valid ditolak", cat().get("url", "") == "")
save_settings(url="http://domain-publik.com")
ok("URL publik tanpa https ditolak", cat().get("url", "") == "")
save_settings(url="https://batikku.example/", deskripsi_toko="Toko tas batik handmade dari perajin lokal Pekalongan.   Kirim ke seluruh Indonesia.",
              gsc='<meta name="google-site-verification" content="abcDEF123456xyz" />')
d = cat()
ok("URL valid disimpan tanpa garis miring akhir; spasi deskripsi dirapikan; kode diekstrak dari tag meta", d["url"] == URL and "  " not in d["deskripsi_toko"] and d["gsc"] == "abcDEF123456xyz")
save_settings(url=URL, gsc='"><script>alert(1)</script>')
ok("kode verifikasi berbahaya ditolak", cat()["gsc"] == "abcDEF123456xyz")
home = c.get("/").get_data(as_text=True)
ok("setelah diatur: canonical, deskripsi, dan kode Google muncul di beranda", f'rel="canonical" href="{URL}/"' in home and "Toko tas batik handmade" in home and "abcDEF123456xyz" in home)
ok("sitemap memakai URL situs yang diatur", f"{URL}/produk/{slug}" in c.get("/sitemap.xml").get_data(as_text=True))
ok("checklist: URL dan kode Google kini 'Siap'", adm.get("/admin/pengaturan").get_data(as_text=True).count("Siap") >= 3)

save_settings(url=URL, gsc="abcDEF123456xyz", gratis_ongkir="on", ongkir_info="Gratis ongkir seluruh Indonesia.", catatan_motif="Motif acak, bukan pilihan.")
d = cat()
ok("pengaturan: gratis ongkir, keterangan, dan catatan motif tersimpan", d["gratis_ongkir"] is True and d["ongkir_info"].startswith("Gratis ongkir") and d["catatan_motif"].startswith("Motif acak"))
pgp = c.get(f"/produk/{slug}").get_data(as_text=True)
shipld = next(b for b in ldblocks(pgp) if b["@type"] == "Product")["offers"].get("shippingDetails", {})
ok("halaman produk menampilkan catatan motif + gratis ongkir; JSON-LD shippingDetails tarif 0 IDR", "Motif acak, bukan pilihan." in pgp and "Gratis ongkir seluruh Indonesia." in pgp and shipld.get("shippingRate", {}).get("value") == "0")
save_settings(url=URL, gsc="abcDEF123456xyz", gratis_ongkir="", catatan_motif="<script>alert(1)</script>")
pgp = c.get(f"/produk/{slug}").get_data(as_text=True)
ok("tanpa gratis ongkir: tidak ada klaim ongkir; catatan motif berbahaya di-escape", "Gratis ongkir" not in pgp and "shippingDetails" not in pgp and "<script>alert(1)</script>" not in pgp and "&lt;script&gt;" in pgp)
save_settings(url=URL, gsc="abcDEF123456xyz")
ok("teks bawaan catatan motif dipakai bila kosong", "dipilihkan acak" in c.get(f"/produk/{slug}").get_data(as_text=True))

# ====================================================================== build statis
print("\n=== Build statis ===")
for f in (PROJ / "dist",):
    shutil.rmtree(f, ignore_errors=True)
r = subprocess.run([sys.executable, "tools/build_static.py"], cwd=PROJ, capture_output=True, text=True, timeout=120)
dist = PROJ / "dist"
act = [p for p in cat()["produk"] if p.get("aktif", True)]
pages = sorted(f.name for f in (dist / "produk").glob("*.html")) if (dist / "produk").exists() else []
ok("build berhasil; satu halaman per produk aktif", r.returncode == 0 and len(pages) == len(act) and f"{slug}.html" in pages)
ok("build: sitemap.xml valid dan berisi semua halaman", ET.parse(dist / "sitemap.xml") and (dist / "sitemap.xml").read_text().count("<loc>") == len(act) + 1)
ok("build: robots.txt statis menunjuk sitemap, tanpa Disallow admin", "Sitemap:" in (dist / "robots.txt").read_text() and "Disallow" not in (dist / "robots.txt").read_text())
ok("build: index.html berisi canonical + tautan produk; halaman produk berisi JSON-LD", f'rel="canonical" href="{URL}/"' in (dist / "index.html").read_text() and ldblocks((dist / "produk" / f"{slug}.html").read_text()))
ok("build: tetap tidak ada backend/.env/.secret/database/backup", not any(x in str(f.relative_to(dist)) for f in dist.rglob("*") for x in ("backend", ".env", ".secret", ".db", "backup", ".py")))
d2 = cat()
d2["url"] = ""
(PROJ / "data" / "products.js").write_text("window.BATIKKU = " + json.dumps(d2, ensure_ascii=False) + ";\n", "utf-8")
r = subprocess.run([sys.executable, "tools/build_static.py"], cwd=PROJ, capture_output=True, text=True, timeout=120)
ok("tanpa URL situs: build tidak membuat sitemap rusak dan memberi peringatan jelas", not (PROJ / "dist" / "sitemap.xml").exists() and "URL situs" in r.stdout)
d2["url"] = URL
(PROJ / "data" / "products.js").write_text("window.BATIKKU = " + json.dumps(d2, ensure_ascii=False) + ";\n", "utf-8")

# ====================================================================== browser
print("\n=== Browser: halaman produk dan judul per tampilan ===")
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None
    print("(dilewati: playwright tidak terpasang)")
if sync_playwright:
    for i in range(3):
        n = f"{i:012x}"
        Image.new("RGB", (800, 800), ["#b5651d", "#2f5d4a", "#1f3a5f"][i]).save(PROJ / "foto" / f"{n}.webp", "WEBP")
    d3 = cat()
    d3["produk"][0]["galeri"] = [f"foto/{i:012x}.webp" for i in range(3)]
    d3["produk"][0]["foto"] = d3["produk"][0]["galeri"][0]
    (PROJ / "data" / "products.js").write_text("window.BATIKKU = " + json.dumps(d3, ensure_ascii=False) + ";\n", "utf-8")
    env = {**os.environ, "PORT": "5073"}
    srv = subprocess.Popen([sys.executable, "app.py"], cwd=PROJ / "backend", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    B = "http://127.0.0.1:5073"
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(B + "/api/stok", timeout=1)
                break
            except Exception:
                time.sleep(0.3)
        html_p = urllib.request.urlopen(f"{B}/produk/{slug}").read().decode()
        ok("halaman produk dengan foto: 3 gambar bertanda alt, og:image absolut", html_p.count('class="pimg"') == 3 and f'content="{URL}/foto/000000000000.webp"' in html_p and 'alt="Tote Bag Batik"' in html_p)
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            pgx = b.new_page(viewport={"width": 390, "height": 800})
            csp, errs = [], []
            pgx.on("console", lambda m: csp.append(m.text) if "Content Security Policy" in m.text else None)
            pgx.on("pageerror", lambda e: errs.append(str(e)))
            pgx.route("**/fonts.googleapis.com/**", lambda r: r.abort())
            pgx.goto(f"{B}/produk/{slug}")
            ok("halaman produk tampil rapi di browser (h1 terlihat, gambar dimuat, tanpa pelanggaran CSP)", pgx.is_visible("h1") and pgx.evaluate("[...document.images].every(i=>i.complete&&i.naturalWidth>0)") and csp == [] and errs == [])
            pgx.click("a.btn.full")
            pgx.wait_for_selector("#dt h1")
            ok("tombol 'Lihat & Pesan di Toko' membuka detail produk yang sama di toko", pgx.inner_text("#dt h1") == "Tote Bag Batik" and "#item-t1" in pgx.url)
            ok("judul tab berubah mengikuti produk", pgx.title() == "Tote Bag Batik – Tas Batik Handmade | Batikku")
            desc = lambda: pgx.get_attribute("meta[name=description]", "content")
            ok("deskripsi meta mengikuti produk (≤155)", desc().startswith("Tote bag kanvas") and len(desc()) <= 155)
            pgx.goto(f"{B}/#shop"); pgx.wait_for_selector("#v-shop.on")
            ok("judul tab Shop", pgx.title().startswith("Shop – Tas, Dompet"))
            pgx.goto(f"{B}/#cerita"); pgx.wait_for_selector("#v-cerita.on")
            ok("judul tab Cerita", pgx.title() == "Cerita Kami – Batikku")
            pgx.goto(f"{B}/"); pgx.wait_for_selector(".sd")
            ok("beranda: judul default dan tautan katalog tampil di bagian bawah", pgx.title().startswith("Batikku – Tas, Dompet") and pgx.locator(".seo-links a").count() == len(act))
            ok("tidak ada error JS/CSP di seluruh tampilan", csp == [] and errs == [])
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
