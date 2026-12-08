"""Bangun paket hosting STATIS yang aman  ->  dist/

Pakai:   python tools/build_static.py            (stok disembunyikan: mode statis tidak menghitung stok)
         python tools/build_static.py --keep-stock

Hanya file publik yang disalin (index.html, assets/, data/products.js, foto/). Folder backend/, tests/, tools/,
.env, .secret, database, backup, dan file kode TIDAK PERNAH ikut. Setelah dibangun, hasilnya dipindai ulang dan
build GAGAL (exit 1) bila ditemukan artefak terlarang. Unggah isi folder dist/ ke Netlify/Cloudflare Pages/GitHub Pages.
"""
import fnmatch
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
FORBIDDEN_DIRS = {"backend", "backup", "tests", "tools", ".git", "__pycache__", "node_modules", ".venv", "venv"}
FORBIDDEN_NAMES = [".env", ".env.*", "*.env", ".secret", "*.db", "*.db-wal", "*.db-shm", "*.sqlite", "*.sqlite3", "*.py", "*.pyc",
                   "*.lock", "*.zip", "*.tmp", "*.bak", "*.log", "requirements*.txt", "pesanan*", "products-*.js", "*.pem", "*.key"]
HEADERS = """/*
  X-Frame-Options: SAMEORIGIN
  X-Content-Type-Options: nosniff
  Referrer-Policy: same-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=()
  Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; frame-src 'none'; frame-ancestors 'self'; form-action 'self'; base-uri 'self'; object-src 'none'
  # Aktifkan HSTS setelah HTTPS dan domain stabil (hapus tanda # di bawah):
  # Strict-Transport-Security: max-age=31536000
"""


def violations(base):
    bad = []
    for f in sorted(base.rglob("*")):
        rel = f.relative_to(base)
        if any(part in FORBIDDEN_DIRS for part in rel.parts[:-1]) or (f.is_dir() and f.name in FORBIDDEN_DIRS):
            bad.append(str(rel))
        elif f.is_file() and any(fnmatch.fnmatch(f.name.lower(), pat) for pat in FORBIDDEN_NAMES):
            bad.append(str(rel))
    return bad


def main():
    keep_stock = "--keep-stock" in sys.argv
    if DIST.exists():
        shutil.rmtree(DIST)
    (DIST / "data").mkdir(parents=True)
    (DIST / "foto").mkdir()
    shutil.copy(ROOT / "index.html", DIST / "index.html")
    shutil.copytree(ROOT / "assets", DIST / "assets", ignore=shutil.ignore_patterns("__pycache__", "*.map"))
    txt = (ROOT / "data" / "products.js").read_text("utf-8")
    m = re.search(r"=\s*(\{.*\})\s*;?\s*$", txt, re.S)
    data = json.loads(m.group(1))
    if not keep_stock:
        for p in data["produk"]:
            p["stok"] = None
    (DIST / "data" / "products.js").write_text("window.BATIKKU = " + json.dumps(data, indent=2, ensure_ascii=False) + ";\n", "utf-8")
    for f in (ROOT / "foto").iterdir():
        if f.is_file() and f.suffix.lower() in {".webp", ".jpg", ".jpeg", ".png"}:
            shutil.copy(f, DIST / "foto" / f.name)
    (DIST / "_headers").write_text(HEADERS, "utf-8")
    # ---- SEO: meta + JSON-LD di index.html, satu halaman per produk, sitemap.xml, robots.txt ----
    sys.path.insert(0, str(ROOT / "backend"))
    import seo
    idx = (ROOT / "index.html").read_text("utf-8")
    (DIST / "index.html").write_text(seo.render_index(idx, data), "utf-8")
    (DIST / "produk").mkdir()
    for p in seo.aktif(data):
        (DIST / "produk" / f"{seo.product_slug(p)}.html").write_text(seo.render_product(data, p), "utf-8")
    if seo.site(data)["url"]:
        (DIST / "sitemap.xml").write_text(seo.render_sitemap(data), "utf-8")
    (DIST / "robots.txt").write_text(seo.render_robots(data, backend=False), "utf-8")
    todo = [f"  - {judul}: {saran}" for ok, judul, saran in seo.audit(data) if not ok]

    bad = violations(DIST)
    if "BATIKKU_API" in (DIST / "data" / "products.js").read_text("utf-8"):
        bad.append("data/products.js mengandung BATIKKU_API (hanya boleh disisipkan server)")
    for f in DIST.rglob("*"):
        if f.is_file() and f.suffix in {".js", ".html", ".css", ".txt"} and re.search(r"(ADMIN_PASSWORD|SECRET_KEY|TURNSTILE_SECRET)\s*=", f.read_text("utf-8", "ignore")):
            bad.append(f"{f.relative_to(DIST)} tampak memuat rahasia")
    if bad:
        shutil.rmtree(DIST)
        sys.exit("BUILD DIBATALKAN. Artefak terlarang terdeteksi:\n  - " + "\n  - ".join(bad))
    files = [f for f in sorted(DIST.rglob("*")) if f.is_file()]
    print(f"Build statis aman: {len(files)} file di {DIST}")
    for f in files:
        print("  ", f.relative_to(DIST), f"({f.stat().st_size:,} B)")
    if todo:
        print("\nSEO yang masih perlu dilengkapi:\n" + "\n".join(todo))
        if not seo.site(data)["url"]:
            print("  (sitemap.xml TIDAK dibuat karena URL situs belum diisi di data/products.js: \"url\")")
    print("\nTidak ada backend/, .env, .secret, database, backup, atau file kode di dalam dist/.")
    if not keep_stock:
        print("Catatan: stok disembunyikan dari build statis (mode statis tidak menghitung stok).")


if __name__ == "__main__":
    main()
