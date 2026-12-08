"""Uji browser Batikku (Playwright): T-10 XSS, T-14 jaringan putus saat checkout, proof-of-work, CSP, mode statis.

Jalankan:  python tests/test_browser.py     (butuh: pip install playwright && playwright install chromium)
Memakai SALINAN proyek di folder sementara dan server Flask sementara.
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

SRC = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="batikku-browser-"))
PROJ = TMP / "batikku"
shutil.copytree(SRC, PROJ, ignore=shutil.ignore_patterns("pesanan.db*", ".secret", "backup", "__pycache__", "dist", ".*.lock", ".git"))
PORT = 5071
BASE = f"http://127.0.0.1:{PORT}"
DB = PROJ / "backend" / "pesanan.db"
DATA = PROJ / "data" / "products.js"
FAILS, TOTAL = [], 0


def ok(label, cond):
    global TOTAL
    TOTAL += 1
    print(("LOLOS  " if cond else "GAGAL  ") + label)
    if not cond:
        FAILS.append(label)


def waitjs(pg, expr, timeout=15):
    """Polling dengan evaluate (bukan wait_for_function, karena CSP ketat melarang eval)."""
    end = time.time() + timeout
    while time.time() < end:
        if pg.evaluate("() => !!(" + expr + ")"):
            return
        time.sleep(0.15)
    raise TimeoutError(expr)


def catalog():
    return json.loads(re.search(r"=\s*(\{.*\})\s*;?\s*$", DATA.read_text("utf-8"), re.S).group(1))


def write_catalog(d):
    DATA.write_text("window.BATIKKU = " + json.dumps(d, ensure_ascii=False) + ";\n", "utf-8")


def orders():
    con = sqlite3.connect(DB)
    try:
        return con.execute("SELECT id, nama, total, status FROM orders").fetchall()
    finally:
        con.close()


def sql(q, *a):
    con = sqlite3.connect(DB, timeout=10)
    con.execute(q, a)
    con.commit()
    con.close()


env = {**os.environ, "PORT": str(PORT), "POW_BITS": "10", "MIN_FILL_SECONDS": "1", "ENABLE_SCHEDULER": "0", "MAX_OPEN_PER_IP": "1000",
       "ADMIN_PASSWORD": "admin123"}
for k in ("PUBLIC", "HTTPS", "TURNSTILE_SITE_KEY", "TURNSTILE_SECRET", "TRUST_PROXY"):
    env.pop(k, None)
server = subprocess.Popen([sys.executable, "app.py"], cwd=PROJ / "backend", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        try:
            urllib.request.urlopen(BASE + "/api/stok", timeout=1)
            break
        except Exception:
            time.sleep(0.3)

    with sync_playwright() as p:
        b = p.chromium.launch()

        def newpage(**kw):
            ctx = b.new_context(viewport={"width": 390, "height": 800}, **kw)
            pg = ctx.new_page()
            pg.route("**/fonts.googleapis.com/**", lambda r: r.abort())
            pg.csp, pg.errs = [], []
            pg.on("console", lambda m: pg.csp.append(m.text) if "Content Security Policy" in m.text else None)
            pg.on("pageerror", lambda e: pg.errs.append(str(e)))
            return ctx, pg

        # ================================================================= proof-of-work di browser
        ctx, pg = newpage()
        pg.goto(BASE + "/")
        pg.wait_for_selector(".sd")
        same = True
        for s in ["", "abc", "a" * 55, "a" * 56, "a" * 64, "nonce123:42", "😀:7"]:
            js = pg.evaluate("s => Array.from(sha256(new TextEncoder().encode(s))).map(b=>b.toString(16).padStart(2,'0')).join('')", s)
            same &= js == hashlib.sha256(s.encode()).hexdigest()
        ok("SHA-256 di browser identik dengan hashlib (7 kasus termasuk batas padding 55/56/64)", same)
        n = pg.evaluate("solvePow('0123456789abcdef01234567', 10)")
        ok("solver PoW di browser menemukan solusi yang valid", hashlib.sha256(f"0123456789abcdef01234567:{n}".encode()).digest()[0] == 0 and hashlib.sha256(f"0123456789abcdef01234567:{n}".encode()).digest()[1] >> 6 == 0)
        ctx.close()

        # ================================================================= checkout sukses
        ctx, pg = newpage()
        wa_pages = []
        ctx.route("**/wa.me/**", lambda r: r.fulfill(body="<html>wa</html>", content_type="text/html"))
        ctx.on("page", lambda x: wa_pages.append(x))
        pg.goto(BASE + "/#item-t1")
        pg.wait_for_selector("#add")
        ok("tidak ada pilihan motif di detail produk; catatan motif acak tampil", pg.locator(".sw").count() == 0 and "Pilih motif" not in pg.inner_text("#dt") and "acak" in pg.inner_text("#dt"))
        pg.click("#add")
        pg.wait_for_selector("#wa")
        waitjs(pg, "document.getElementById('oidv').textContent.startsWith('BTK-')")
        oid = pg.inner_text("#oidv")
        ok("ID pesanan diterbitkan server (setelah PoW diselesaikan di browser)", bool(re.fullmatch(r"BTK-\d{4}-[A-Z0-9]{5}", oid)))
        pg.click("#wa")
        pg.wait_for_selector("#nm.bad")
        ok("nama/alamat kosong: ditolak di browser, tidak ada permintaan ke server", orders() == [] and "wajib" in pg.inner_text("#werr"))
        pg.fill("#nm", "Sari Wulandari")
        pg.fill("#al", "Jl. Mawar 12, Bandung")
        pg.click("#wa")
        pg.wait_for_selector(".okbox", timeout=15000)
        pg.wait_for_timeout(500)
        rows = orders()
        ok("T-14 sukses: ID yang sama muncul di dashboard (DB) dan di panel konfirmasi", len(rows) == 1 and rows[0][0] == oid and oid in pg.inner_text(".okbox"))
        txt = urllib.parse.unquote(pg.get_attribute("#wa2", "href").split("text=")[1])
        ok("pesan WhatsApp dibuat dari RINGKASAN server: ID, item, total, nama sesuai catatan", oid in txt and "Sari Wulandari" in txt and f"Total: Rp {rows[0][2]:,}".replace(",", ".") in txt)
        ok("WhatsApp dibuka SETELAH pesanan tersimpan", any("wa.me" in x.url for x in wa_pages))
        ok("keranjang dikosongkan setelah sukses", pg.inner_text("#cn") == "0")
        ok("tidak ada pelanggaran CSP / error JS pada alur checkout", pg.csp == [] and pg.errs == [])
        ctx.close()

        # ================================================================= T-14: jaringan putus
        ctx, pg = newpage()
        wa_pages = []
        ctx.route("**/wa.me/**", lambda r: r.fulfill(body="<html>wa</html>", content_type="text/html"))
        ctx.on("page", lambda x: wa_pages.append(x))
        before = len(orders())
        pg.goto(BASE + "/#item-t2")
        pg.wait_for_selector("#add")
        pg.click("#add")
        waitjs(pg, "document.getElementById('oidv').textContent.startsWith('BTK-')")
        oid2 = pg.inner_text("#oidv")
        pg.fill("#nm", "Budi Santoso")
        pg.fill("#al", "Jl. Kenanga 9, Jakarta")
        pg.route("**/api/pesanan", lambda r: r.abort("connectionfailed"))
        pg.click("#wa")
        waitjs(pg, "document.getElementById('werr').textContent.length>0")
        pg.wait_for_timeout(800)
        err_txt = pg.inner_text("#werr")
        ok("T-14 jaringan putus: UI menyatakan pesanan BELUM tersimpan", "BELUM tersimpan" in err_txt)
        ok("T-14 tombol berubah menjadi 'Coba lagi' dan aktif", pg.inner_text("#wa").lower() == "coba lagi" and pg.is_enabled("#wa"))
        ok("T-14 WhatsApp TIDAK dianggap sukses: tidak ada tab WhatsApp tersisa, tidak ada panel sukses", not any("wa.me" in x.url and not x.is_closed() for x in wa_pages) and pg.locator(".okbox").count() == 0)
        ok("T-14 tidak ada order tercatat dan keranjang tetap utuh", len(orders()) == before and pg.inner_text("#cn") == "1")
        pg.unroute("**/api/pesanan")
        pg.click("#wa")
        pg.wait_for_selector(".okbox", timeout=15000)
        ok("retry setelah jaringan pulih memakai ID YANG SAMA dan menghasilkan tepat 1 order", len(orders()) == before + 1 and oid2 in pg.inner_text(".okbox") and any(r[0] == oid2 for r in orders()))
        ctx.close()

        # ================================================================= server menolak (stok) -> pesan jelas
        ctx, pg = newpage()
        ctx.route("**/wa.me/**", lambda r: r.fulfill(body="<html>wa</html>", content_type="text/html"))
        sql("INSERT OR REPLACE INTO stock(pid, qty) VALUES('t3', 5)")
        pg.goto(BASE + "/#item-t3")
        pg.wait_for_selector("#add")
        pg.click("#add")
        pg.click("[data-d='0'][data-v='1']")
        waitjs(pg, "document.getElementById('oidv').textContent.startsWith('BTK-')")
        sql("UPDATE stock SET qty=1 WHERE pid='t3'")           # stok habis di server saat halaman masih lama
        pg.fill("#nm", "Rina Putri")
        pg.fill("#al", "Jl. Dahlia 5, Surabaya")
        n0 = len(orders())
        pg.click("#wa")
        waitjs(pg, "document.getElementById('werr').textContent.length>0")
        ok("server menolak karena stok: pembeli melihat alasan jelas, tidak ada order, tidak ada panel sukses",
           "tidak cukup" in pg.inner_text("#werr") and len(orders()) == n0 and pg.locator(".okbox").count() == 0)
        ctx.close()

        # ================================================================= T-10: XSS
        cat = catalog()
        pay = ["<img src=x onerror=window.__x=1>", '"><svg/onload=window.__x=1>', "'-window.__x=1-'", "</script><script>window.__x=1</script>",
               "<iframe srcdoc='<script>parent.__x=1</script>'>", "`${window.__x=1}`"]
        snap = json.loads(json.dumps(cat))
        p0, p1 = cat["produk"][0], cat["produk"][1]
        p0["nama"], p0["kategori"], p0["deskripsi"] = pay[0], pay[1], pay[3]
        p0["spesifikasi"] = [f"{pay[0]}: {pay[1]}", f"Bahan: {pay[2]}"]
        p0["label_diskon"] = pay[0][:20]
        p0["shopee"] = "javascript:window.__x=1"
        p0["foto"], p0["galeri"] = 'foto/x" onerror="window.__x=1', ['foto/a" onload="window.__x=1', "javascript:window.__x=1", "https://x.com/a\" onerror=\"window.__x=1"]
        p0["tag"], p0["ikon"] = "<b>", "<script>"
        p0["id"] = "x1"
        p1["nama"], p1["deskripsi"], p1["kategori"] = pay[4], pay[5], pay[2]
        cat["banner"] = [{"atas": pay[0], "judul": pay[1], "foto": "javascript:window.__x=1"}]
        cat["nama_toko"] = pay[0]
        write_catalog(cat)
        ctx, pg = newpage()
        dialogs = []
        pg.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
        for hash_ in ("", "#shop", "#item-x1", "#cerita"):
            pg.goto(BASE + "/" + hash_)
            pg.wait_for_selector(".v.on")
            pg.wait_for_timeout(400)
        pg.goto(BASE + "/#item-x1")
        pg.wait_for_selector("#dt")
        pg.click("#add") if pg.locator("#add").count() else None      # membuka keranjang (merender nama produk di keranjang)
        pg.wait_for_timeout(500)
        executed = pg.evaluate("window.__x")
        ok("T-10 payload HTML/JS di nama, kategori, deskripsi, spesifikasi, banner, galeri, label, nama toko TIDAK dieksekusi", executed is None and dialogs == [])
        ok("T-10 tidak ada elemen berbahaya yang tercipta (img onerror, svg onload, iframe, script sisipan)",
           pg.evaluate("document.querySelectorAll('img[src=x],svg[onload],iframe,script:not([src]):not([type=\"application/ld+json\"])').length") == 0)
        pg.goto(BASE + "/#item-x1")
        pg.wait_for_selector("#dt h1")
        ok("T-10 nama produk tampil sebagai TEKS literal", "<img src=x" in pg.inner_text("#dt h1"))
        ok("T-10 tautan Shopee 'javascript:' tidak dirender sebagai tombol", pg.locator(".acts a").count() == 0)
        ok("T-10 URL foto berbahaya ditolak (jatuh ke pola batik, tanpa atribut sisipan)", pg.evaluate("[...document.querySelectorAll('[onerror],[onload]')].length") == 0)
        pg.goto(BASE + "/#shop")
        pg.wait_for_selector("#v-shop .card")
        ok("T-10 halaman Shop: kategori/nama berisi payload tampil literal", "<img src=x" in pg.inner_text("#v-shop") and pg.evaluate("window.__x") is None)
        pg.goto(BASE + "/#<img src=x onerror=window.__x=1>")
        pg.wait_for_timeout(300)
        ok("T-10 payload di URL hash tidak dieksekusi", pg.evaluate("window.__x") is None)
        ok("T-10 tidak ada pelanggaran CSP maupun error JS saat membuka semua halaman", pg.csp == [] and pg.errs == [])
        ctx.close()
        write_catalog(snap)

        # ================================================================= CSP benar-benar memblokir injeksi
        ctx, pg = newpage()
        pg.goto(BASE + "/")
        pg.wait_for_selector(".sd")
        pg.evaluate("""() => { const s=document.createElement('script'); s.textContent='window.__csp=1'; document.body.appendChild(s);
                              const d=document.createElement('div'); d.innerHTML='<img src=x onerror="window.__csp2=1">'; document.body.appendChild(d); }""")
        pg.wait_for_timeout(500)
        ok("CSP storefront memblokir script/handler inline yang disisipkan (pertahanan berlapis)", pg.evaluate("window.__csp") is None and pg.evaluate("window.__csp2") is None and len(pg.csp) >= 1)
        ctx.close()

        # ================================================================= mode statis (tanpa backend)
        ctx, pg = newpage()
        sp = []
        ctx.on("page", lambda x: sp.append(x))
        ctx.route("**/wa.me/**", lambda r: r.fulfill(body="<html>wa</html>", content_type="text/html"))
        pg.goto((PROJ / "index.html").as_uri() + "#item-t4")
        pg.wait_for_selector("#add")
        pg.click("#add")
        pg.wait_for_selector("#wa")
        pg.fill("#nm", "Dewi")
        pg.fill("#al", "Jl. Kamboja 3, Medan")
        pg.click("#wa")
        pg.wait_for_timeout(800)
        ok("mode statis (file://): tanpa backend, WhatsApp tetap terbuka langsung, tanpa error", any("wa.me" in x.url for x in sp) and pg.errs == [])
        ok("mode statis: tidak ada permintaan /api (BATIKKU_API tidak ada)", pg.evaluate("typeof window.BATIKKU_API") == "undefined")
        ctx.close()
        b.close()
finally:
    server.terminate()
    try:
        server.wait(timeout=5)
    except Exception:
        server.kill()

print(f"\nHASIL: {TOTAL - len(FAILS)}/{TOTAL} lolos")
for f in FAILS:
    print("  GAGAL:", f)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if FAILS else 0)
