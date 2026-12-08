"""Batikku – backend Flask: admin panel + penyaji website + API checkout.

Jalankan:  python app.py             → toko di http://localhost:5000 , admin di /admin
           python app.py jobs        → jalankan job terjadwal sekali (untuk cron)
           python app.py backup      → buat backup database sekarang
           python app.py restore F   → pulihkan database dari file backup F (hentikan server dulu)

Struktur: config.py (pengaturan & preflight) · store.py (database, stok, pesanan, backup, job)
          imaging.py (upload gambar aman) · app.py (rute web).
"""
import csv
import io
import json
import os
import re
import secrets
import sys
import uuid
from datetime import timedelta
from functools import wraps

from flask import (Flask, Response, abort, flash, has_request_context, jsonify, redirect, render_template,
                   request, send_from_directory, session, url_for)
from werkzeug.middleware.proxy_fix import ProxyFix

import config as C
import seo
import store as S
from imaging import ImageRejected, save_image

C.check_public()                                    # mode publik: tolak start jika konfigurasi lemah (F-10)

app = Flask(__name__)
app.config.update(
    SECRET_KEY=C.SECRET,
    SESSION_COOKIE_SECURE=C.SECURE_COOKIE,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    MAX_CONTENT_LENGTH=(C.MAX_UPLOAD_MB + 1) * 1024 * 1024,
)


class SelectiveProxyFix:
    """ProxyFix yang hanya mempercayai header X-Forwarded-* bila koneksi berasal dari IP proxy tepercaya (F-06)."""

    def __init__(self, wsgi, allowed, hops):
        self.wsgi, self.allowed = wsgi, allowed
        self.fixed = ProxyFix(wsgi, x_for=hops, x_proto=hops, x_host=hops)

    def __call__(self, environ, start_response):
        if not self.allowed or C.ip_allowed(environ.get("REMOTE_ADDR", ""), self.allowed):
            return self.fixed(environ, start_response)
        return self.wsgi(environ, start_response)


if C.TRUST_PROXY:
    app.wsgi_app = SelectiveProxyFix(app.wsgi_app, C.PROXY_IPS, C.PROXY_HOPS)


def audit(action, detail=""):
    S.audit(action, detail, (session.get("user") or "-") if has_request_context() else "-")


def client_ip():
    return request.remote_addr or "?"


# ====================================================================== keamanan: CSRF, akses admin, header
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


app.jinja_env.globals.update(csrf_token=csrf_token, ICONS=C.ICONS, TAGS=C.TAGS, STATUS=C.STATUS)
app.jinja_env.filters["rupiah"] = lambda n: S.rp(n)
app.jinja_env.filters["lokal"] = S.to_local


def admin_access_ok():
    """Batasi /admin: ADMIN_LOCAL_ONLY (hanya perangkat ini, bukan lewat tunnel/proxy) atau ADMIN_ALLOW_IPS."""
    if C.ADMIN_LOCAL_ONLY:
        raw = request.environ.get("werkzeug.proxy_fix.orig", {}).get("REMOTE_ADDR", request.remote_addr)
        via_proxy = any(h in request.headers for h in ("X-Forwarded-For", "X-Forwarded-Host", "Forwarded", "X-Real-Ip", "Cf-Connecting-Ip"))
        return C.ip_allowed(raw, ["127.0.0.1", "::1"]) and not via_proxy
    if C.ADMIN_ALLOW_IPS:
        return C.ip_allowed(request.remote_addr, C.ADMIN_ALLOW_IPS)
    return True


@app.before_request
def guard():
    if request.path.startswith(C.ADMIN_PATH_PREFIX) and not admin_access_ok():
        abort(404)                                   # pura-pura tidak ada
    if request.method == "POST" and request.endpoint not in ("api_pesanan", "api_checkout", "api_challenge"):
        sent = request.form.get("csrf", "") or request.headers.get("X-CSRF", "")
        real = session.get("csrf", "")
        if not real or not secrets.compare_digest(sent.encode(), real.encode()):
            abort(400, "Token tidak valid, muat ulang halaman.")


@app.context_processor
def inject_pending():
    if session.get("admin"):
        return {"pending": S.db("SELECT COUNT(*) c FROM orders WHERE status='menunggu'", one=True)["c"]}
    return {"pending": 0}


def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not session.get("admin"):
            return redirect(url_for("login"))
        return f(*a, **kw)
    return wrapper


def csp_store():
    ts = bool(C.TURNSTILE_SITE_KEY)
    return ("default-src 'self'; script-src 'self'" + (" https://challenges.cloudflare.com" if ts else "") +
            "; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
            "img-src 'self' data:; connect-src 'self'; " +
            ("frame-src https://challenges.cloudflare.com; " if ts else "frame-src 'none'; ") +
            "frame-ancestors 'self'; form-action 'self'; base-uri 'self'; object-src 'none'")


@app.after_request
def headers(resp):
    p = request.path
    if p.startswith(("/admin", "/data", "/api")):
        resp.headers["Cache-Control"] = "no-store"
    if p.startswith("/admin"):
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
            "form-action 'self'; base-uri 'self'; object-src 'none'")
    else:
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        resp.headers["Content-Security-Policy"] = csp_store()
    if C.HTTPS and C.PUBLIC:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return resp


# ====================================================================== website (hanya file publik, F-12)
ASSET_EXT = {".css", ".js", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".woff2", ".ico"}
FOTO_NAME = re.compile(r"[A-Za-z0-9._-]+\.(webp|jpe?g|png)")


def seo_data():
    d = S.load()
    return dict(d, produk=S.view_products(d))              # stok terkini dari database (untuk status ketersediaan)


@app.route("/")
def home():
    return Response(seo.render_index((C.ROOT / "index.html").read_text("utf-8"), seo_data()), mimetype="text/html")


@app.route("/produk/<slug>")
def produk_seo(slug):
    """Halaman produk yang bisa dirayapi Google (teks nyata, meta, JSON-LD)."""
    d = seo_data()
    p, exact = seo.find_product(d, slug)
    if not p or not p.get("aktif", True):
        abort(404)
    if not exact:                                          # nama produk berubah: arahkan URL lama ke yang baru
        return redirect(url_for("produk_seo", slug=seo.product_slug(p)), 301)
    return Response(seo.render_product(d, p), mimetype="text/html")


@app.route("/sitemap.xml")
def sitemap():
    d = seo_data()
    d["url"] = d.get("url") or request.url_root.rstrip("/")   # sitemap wajib URL absolut
    return Response(seo.render_sitemap(d), mimetype="application/xml")


@app.route("/robots.txt")
def robots():
    d = seo_data()
    d["url"] = d.get("url") or request.url_root.rstrip("/")
    return Response(seo.render_robots(d), mimetype="text/plain")


@app.route("/assets/<path:p>")
def assets(p):
    if any(seg.startswith(".") for seg in p.split("/")) or os.path.splitext(p)[1].lower() not in ASSET_EXT:
        abort(404)
    return send_from_directory(C.ROOT / "assets", p)


@app.route("/data/products.js")
def data_products():
    """Satu-satunya file data yang dilayani. Tanda BATIKKU_API memberi tahu frontend bahwa backend aktif (F-03)."""
    return Response(C.DATA_FILE.read_text("utf-8") + "window.BATIKKU_API = true;\n", mimetype="text/javascript")


@app.route("/foto/<name>")
def foto(name):
    if not FOTO_NAME.fullmatch(name):
        abort(404)
    return send_from_directory(C.FOTO_DIR, name)


# ====================================================================== API publik (F-01, F-03, F-04, F-05)
def api_fail(msg, code, reason=None, extra=""):
    if reason:
        S.audit_throttled(reason, f"iph={S.ip_hash(client_ip())} {extra}".strip())
    return jsonify(ok=False, error=msg), code


@app.route("/api/stok")
def api_stok():
    return jsonify(ok=True, stok=S.stock_map())


@app.route("/api/challenge", methods=["POST"])
def api_challenge():
    if not S.rl_allow(f"chal:{client_ip()}", 30, 600):
        return api_fail("Terlalu banyak permintaan. Coba lagi nanti.", 429, "rate limit challenge")
    if C.TURNSTILE_SITE_KEY:
        return jsonify(ok=True, mode="turnstile", sitekey=C.TURNSTILE_SITE_KEY)
    if C.POW_BITS > 0:
        return jsonify(ok=True, **S.pow_challenge())
    return jsonify(ok=True, mode="none")


@app.route("/api/checkout", methods=["POST"])
def api_checkout():
    """Terbitkan ID + token checkout HANYA setelah lolos anti-bot. Token terikat ke cookie sesi checkout."""
    ip = client_ip()
    if not S.rl_allow(f"tok:{ip}", 20, 600):
        return api_fail("Terlalu banyak permintaan. Coba lagi nanti.", 429, "rate limit checkout")
    j = request.get_json(silent=True)
    j = j if isinstance(j, dict) else {}
    if C.TURNSTILE_SITE_KEY:
        passed = S.verify_turnstile(j.get("ts"), ip)
    elif C.POW_BITS > 0:
        passed = S.pow_verify(j.get("nonce"), j.get("exp"), j.get("sig"), j.get("n"))
    else:
        passed = True
    if not passed:
        return api_fail("Verifikasi anti-bot gagal. Muat ulang halaman.", 403, "challenge gagal")
    sess = request.cookies.get("bk_cs", "")
    if not re.fullmatch(r"[0-9a-f]{32}", sess):
        sess = secrets.token_hex(16)
    oid = S.create_checkout(sess, S.ip_hash(ip))
    resp = jsonify(ok=True, id=oid, token=S.make_token(oid, sess), min_wait=C.MIN_FILL_SECONDS)
    resp.set_cookie("bk_cs", sess, max_age=7200, httponly=True, samesite="Lax", secure=C.SECURE_COOKIE, path="/")
    return resp


@app.route("/api/pesanan", methods=["POST"])
def api_pesanan():
    ip = client_ip()
    iph = S.ip_hash(ip)
    if (request.content_length or 0) > 20000:
        return api_fail("Data terlalu besar.", 413, "payload besar")
    if not S.rl_allow(f"ord:{ip}", 8, 600):
        return api_fail("Terlalu banyak percobaan. Tunggu beberapa menit.", 429, "rate limit pesanan")
    if S.rl_count(f"day:{iph}", 86400) >= C.MAX_ORDERS_PER_DAY:
        return api_fail("Batas pesanan harian tercapai. Hubungi kami lewat WhatsApp.", 429, "batas harian")
    j = request.get_json(silent=True)
    if not isinstance(j, dict):
        return api_fail("Data pesanan tidak valid.", 400)
    oid, sess = str(j.get("id", "")), request.cookies.get("bk_cs", "")
    if not C.ID_RE.fullmatch(oid) or not S.check_token(oid, j.get("token"), sess):
        return api_fail("Sesi checkout tidak valid. Muat ulang halaman lalu coba lagi.", 403, "token tidak valid")
    if j.get("hp"):                                       # kolom jebakan (honeypot) harus kosong
        return api_fail("Pesanan ditolak.", 400, "honeypot")
    data, err = S.parse_order(j)
    if err:
        return api_fail(err, 400)                         # tolak SELURUH pesanan bila ada satu bagian tidak valid
    try:
        summ, dup = S.place_order(oid, sess, data, iph)
    except S.OrderError as e:
        return api_fail(e.msg, e.code, {403: "sesi checkout", 429: "batas pesanan terbuka"}.get(e.code))
    except Exception:
        app.logger.exception("gagal menyimpan pesanan")  # tidak mencatat isi pesanan (hindari data pribadi di log)
        return api_fail("Gagal menyimpan pesanan. Silakan coba lagi.", 500)
    if not dup:
        S.rl_allow(f"day:{iph}", 10 ** 9, 86400)          # catat untuk batas harian
        S.audit("pesanan baru", f"{summ['id']} {S.rp(summ['total'])}", "web")
        S.notify(f"{summ['id']} · {summ['nama']} · {S.rp(summ['total'])} · {summ['metode']}")
    return jsonify(ok=True, dup=dup, **summ)


# ====================================================================== admin: login
@app.route("/admin/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        ip = client_ip()
        if not S.rl_allow(f"login:{ip}", 5, 300):         # setiap percobaan dihitung atomik (bukan hanya yang gagal)
            audit("login diblokir", f"iph={S.ip_hash(ip)}")
            flash("Terlalu banyak percobaan. Coba lagi 5 menit lagi.", "err")
            return render_template("login.html"), 429
        u, pw = request.form.get("user", ""), request.form.get("password", "")
        if (secrets.compare_digest(u.encode(), C.ADMIN_USER.encode())
                and secrets.compare_digest(pw.encode(), C.ADMIN_PASSWORD.encode())):
            S.rl_clear(f"login:{ip}")
            session.clear()
            session["admin"], session["user"] = True, C.ADMIN_USER
            session.permanent = True
            audit("login", f"iph={S.ip_hash(ip)}")
            return redirect(url_for("dashboard"))
        audit("login gagal", f"iph={S.ip_hash(ip)}")
        flash("Username atau password salah.", "err")
    return render_template("login.html")


@app.route("/admin/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/admin")
@login_required
def dashboard():
    produk = S.view_products(S.load())
    kurang = {p["id"]: S.completeness(p) for p in produk}
    return render_template("dashboard.html", produk=produk, kurang=kurang, lengkap=sum(1 for v in kurang.values() if not v), ops=S.ops_status(),
                           default_pw=(C.ADMIN_PASSWORD == "admin123"))


# ====================================================================== admin: produk
def to_int(v, default=0):
    d = re.sub(r"\D", "", v or "")
    return int(d) if d else default


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:40] or "produk"


def parse_product(form):
    p = {
        "nama": form.get("nama", "").strip(),
        "kategori": form.get("kategori", "").strip(),
        "harga": to_int(form.get("harga")),
        "ikon": form.get("ikon") if form.get("ikon") in C.ICONS else "bag",
        "tag": form.get("tag") if form.get("tag") in C.TAGS else "",
        "terjual": to_int(form.get("terjual")),
        "stok": to_int(form.get("stok")) if form.get("stok", "").strip() != "" else None,
        "harga_coret": to_int(form.get("harga_coret")),
        "label_diskon": form.get("label_diskon", "").strip()[:20],
        "shopee": form.get("shopee", "").strip(),
        "aktif": form.get("aktif") == "on",
        "deskripsi": form.get("deskripsi", "").strip(),
        "spesifikasi": [l.strip() for l in form.get("spesifikasi", "").splitlines() if ":" in l],
    }
    errors = []
    if not p["nama"]:
        errors.append("Nama produk wajib diisi.")
    if not p["kategori"]:
        errors.append("Kategori wajib diisi.")
    if p["harga"] <= 0:
        errors.append("Harga harus lebih dari 0.")
    if p["harga_coret"] and p["harga_coret"] <= p["harga"]:
        errors.append("Harga coret harus lebih besar dari harga sekarang (atau kosongkan).")
    if p["shopee"] and not re.match(r"https://", p["shopee"], re.I):
        errors.append("Link Shopee harus diawali https://")
    return p, errors


def parse_gallery(form):
    """Foto galeri berurutan + teks alternatif per foto (sejajar). Mengembalikan (foto, alt, errors)."""
    g, alts = [], []
    raw_alts = form.getlist("galeri_alt")
    for i, x in enumerate(form.getlist("galeri")):
        if C.PHOTO_RE.fullmatch(x) and (C.ROOT / x).exists() and x not in g:
            g.append(x)
            alts.append(" ".join((raw_alts[i] if i < len(raw_alts) else "").split())[:140])
    errors = []
    if len(g) > C.MAX_FOTO:
        errors.append(f"Maksimal {C.MAX_FOTO} foto per produk.")
    elif 0 < len(g) < C.MIN_FOTO:
        errors.append(f"Foto produk minimal {C.MIN_FOTO} (atau kosongkan semua foto).")
    return g, alts, errors


def pad(alts, n):
    alts = list(alts or [])[:n]
    return alts + [""] * (n - len(alts))


def blank():
    return {"nama": "", "kategori": "", "harga": "", "ikon": "bag", "tag": "", "terjual": 0,
            "aktif": True, "deskripsi": "", "spesifikasi": [], "foto": "",
            "harga_coret": "", "label_diskon": "", "shopee": "", "galeri": [], "galeri_alt": [], "stok": None}


@app.route("/admin/upload", methods=["POST"])
@login_required
def upload():
    """Upload satu foto (dipanggil JavaScript dari form produk)."""
    if not S.rl_allow(f"up:{client_ip()}", 60, 600):
        return jsonify(ok=False, error="Terlalu banyak upload. Tunggu sebentar."), 429
    try:
        warn = []
        path = save_image(request.files.get("file"), report=warn)
    except ImageRejected as e:
        return jsonify(ok=False, error=str(e)), 400
    if not path:
        return jsonify(ok=False, error="Tidak ada file."), 400
    return jsonify(ok=True, path=path, warnings=warn)


@app.route("/admin/produk/baru", methods=["GET", "POST"])
@login_required
def produk_baru():
    cats = S.categories(S.load())
    if request.method == "POST":
        p, errors = parse_product(request.form)
        gal, galt, gerr = parse_gallery(request.form)
        errors += gerr
        if not errors:
            stok = p.pop("stok")
            p["galeri"], p["foto"], p["galeri_alt"] = gal, (gal[0] if gal else ""), galt
            p["id"] = f"{slug(p['nama'])}-{uuid.uuid4().hex[:4]}"
            with S.catalog_edit() as data:
                data["produk"].insert(0, p)
            S.set_stock(p["id"], stok)
            S.sync_snapshot()
            S.cleanup_orphans(S.load())
            audit("produk baru", p["nama"])
            flash("Produk berhasil ditambahkan.", "ok")
            return redirect(url_for("dashboard"))
        for e in errors:
            flash(e, "err")
        p["galeri"] = gal
        return render_template("form.html", p=p, gal=gal, gal_alt=pad(galt, len(gal)), baru=True, kategori=cats)
    return render_template("form.html", p=blank(), gal=[], gal_alt=[], baru=True, kategori=cats)


@app.route("/admin/produk/<pid>/edit", methods=["GET", "POST"])
@login_required
def produk_edit(pid):
    data = S.load()
    cur = S.find(data, pid)
    if not cur:
        abort(404)
    cats = S.categories(data)
    if request.method == "POST":
        p, errors = parse_product(request.form)
        gal, galt, gerr = parse_gallery(request.form)
        errors += gerr
        if not errors:
            new_stok = p.pop("stok")
            stok_changed = request.form.get("stok", "").strip() != request.form.get("stok_orig", "").strip()
            with S.catalog_edit() as d:
                c = S.find(d, pid) or abort(404)
                old = set(c.get("galeri") or []) | {c.get("foto", "")}
                c.update(p)
                c["galeri"], c["foto"], c["galeri_alt"] = gal, (gal[0] if gal else ""), galt
            if stok_changed:                     # stok hanya ditimpa bila admin memang mengubahnya (hindari menimpa reservasi)
                S.set_stock(pid, new_stok)
            S.sync_snapshot()
            d2 = S.load()
            for f in old - set(gal):
                S.remove_photo(f, d2)
            S.cleanup_orphans(d2)
            audit("ubah produk", pid)
            flash("Perubahan disimpan.", "ok")
            return redirect(url_for("dashboard"))
        for e in errors:
            flash(e, "err")
        p["id"] = pid
        return render_template("form.html", p=p, gal=gal, gal_alt=pad(galt, len(gal)), baru=False, kategori=cats)
    view = dict(cur, stok=S.stock_map().get(pid))
    gal = cur.get("galeri") or ([cur["foto"]] if cur.get("foto") else [])
    return render_template("form.html", p=view, gal=gal, gal_alt=pad(cur.get("galeri_alt") if cur.get("galeri") else [], len(gal)), baru=False, kategori=cats)


@app.route("/admin/produk/<pid>/toggle", methods=["POST"])
@login_required
def produk_toggle(pid):
    with S.catalog_edit() as data:
        p = S.find(data, pid) or abort(404)
        p["aktif"] = not p.get("aktif", True)
        aktif = p["aktif"]
    audit("tampil/sembunyi produk", pid)
    flash("Produk ditampilkan." if aktif else "Produk disembunyikan.", "ok")
    return redirect(url_for("dashboard"))


@app.route("/admin/produk/<pid>/hapus", methods=["POST"])
@login_required
def produk_hapus(pid):
    with S.catalog_edit() as data:
        p = S.find(data, pid) or abort(404)
        data["produk"].remove(p)
    S.set_stock(pid, None)
    d2 = S.load()
    for f in set(p.get("galeri") or []) | {p.get("foto", "")}:
        S.remove_photo(f, d2)
    audit("hapus produk", pid)
    flash("Produk dihapus.", "ok")
    return redirect(url_for("dashboard"))


@app.route("/admin/pengaturan", methods=["GET", "POST"])
@login_required
def settings():
    data = S.load()
    if request.method == "POST":
        errors, banners, olds = [], [], []
        nama_toko = request.form.get("nama_toko", "").strip()[:30] or "Batikku"
        url = request.form.get("url", "").strip().rstrip("/")
        if url and not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?", url):
            errors.append("URL situs tidak valid (contoh: https://namatoko.com).")
        elif url.startswith("http://") and not re.match(r"http://(localhost|127\.0\.0\.1)", url):
            errors.append("URL situs publik harus memakai https://")
        deskripsi_toko = " ".join(request.form.get("deskripsi_toko", "").split())[:300]
        gsc = request.form.get("gsc", "").strip()
        m = re.search(r'content="([^"]+)"', gsc)             # boleh menempel seluruh tag <meta> dari Search Console
        gsc = m.group(1) if m else gsc
        gratis_ongkir = request.form.get("gratis_ongkir") == "on"
        ongkir_info = " ".join(request.form.get("ongkir_info", "").split())[:300]
        catatan_motif = " ".join(request.form.get("catatan_motif", "").split())[:300]
        if gsc and not re.fullmatch(r"[A-Za-z0-9_\-]{10,120}", gsc):
            errors.append("Kode verifikasi Google tidak valid (tempel kode atau seluruh tag meta dari Search Console).")
        wa = re.sub(r"\D", "", request.form.get("wa", ""))
        wa = "62" + wa[1:] if wa.startswith("0") else wa
        if len(wa) < 9:
            errors.append("Nomor WhatsApp tidak valid (contoh: 6281234567890).")
        for i in range(C.MAX_BANNER):
            f = request.form
            atas, judul = f.get(f"atas_{i}", "").strip(), f.get(f"judul_{i}", "").strip()
            foto_lama = f.get(f"foto_lama_{i}", "")
            try:
                new = save_image(request.files.get(f"foto_{i}"), max_side=1800)
            except ImageRejected as e:
                errors.append(f"Banner {i + 1}: {e}")
                new = None
            foto_final = new or ("" if f.get(f"hapus_{i}") == "on" else foto_lama)
            if foto_lama and foto_final != foto_lama:
                olds.append(foto_lama)
            if atas or judul or foto_final:
                banners.append({"atas": atas, "judul": judul, "foto": foto_final})
        if not banners:
            errors.append("Minimal harus ada 1 banner.")
        if not errors:
            with S.catalog_edit() as d:
                d["nama_toko"], d["wa"], d["banner"] = nama_toko, wa, banners
                d["url"], d["deskripsi_toko"], d["gsc"] = url, deskripsi_toko, gsc
                d["gratis_ongkir"], d["ongkir_info"], d["catatan_motif"] = gratis_ongkir, ongkir_info, catatan_motif
            d2 = S.load()
            for o in olds:
                S.remove_photo(o, d2)
            audit("ubah pengaturan", "")
            flash("Pengaturan disimpan.", "ok")
            return redirect(url_for("settings"))
        for e in errors:
            flash(e, "err")
    slots = data["banner"] + [{"atas": "", "judul": "", "foto": ""}] * (C.MAX_BANNER - len(data["banner"]))
    return render_template("settings.html", d=data, slots=slots, checks=seo.audit(data))


# ====================================================================== admin: pesanan
@app.route("/admin/pesanan")
@login_required
def pesanan():
    S.expire_old()
    st, q = request.args.get("status", ""), request.args.get("q", "").strip()
    sql, args = "SELECT * FROM orders WHERE 1=1", []
    if st in C.STATUS:
        sql += " AND status=?"
        args.append(st)
    if q:
        sql += " AND (id LIKE ? OR nama LIKE ?)"
        args += [f"%{q}%"] * 2
    rows = S.db(sql + " ORDER BY created DESC, id DESC LIMIT 300", args)
    orders = [dict(r, items=json.loads(r["items"]), dup=False,
                   next=[(k, C.STATUS[k]) for k in [r["status"], *sorted(C.TRANS[r["status"]])]]) for r in rows]
    groups = {}
    for o in orders:                                       # peringatan "mungkin ganda": admin yang memutuskan (F-05)
        if o["nama"] != "[dihapus]" and o["status"] not in C.INACTIVE:
            groups.setdefault((o["nama"], o["alamat"]), []).append(o)
    for g in groups.values():
        ts = sorted(((S.parse_ts(o["created"]), o) for o in g if S.parse_ts(o["created"])), key=lambda x: x[0])
        for (t1, a), (t2, b) in zip(ts, ts[1:]):
            if (t2 - t1).total_seconds() <= 1800:
                a["dup"] = b["dup"] = True
    counts = {r["status"]: r["c"] for r in S.db("SELECT status, COUNT(*) c FROM orders GROUP BY status")}
    omzet = S.db("SELECT COALESCE(SUM(total+ongkir),0) s FROM orders WHERE status='selesai'", one=True)["s"]
    return render_template("orders.html", orders=orders, counts=counts, st=st, q=q, omzet=omzet, gratis=bool(S.load().get("gratis_ongkir")),
                           inactive=C.INACTIVE, hold=C.HOLD_HOURS, expiry=C.EXPIRY_HOURS)


@app.route("/admin/pesanan/baru", methods=["GET", "POST"])
@login_required
def pesanan_baru():
    prods = [p for p in S.load()["produk"] if p.get("aktif", True)]
    if request.method == "POST":
        f = request.form
        raw = [(f.get(f"p_{i}"), to_int(f.get(f"q_{i}"), 1)) for i in range(6) if f.get(f"p_{i}")]
        try:
            oid = S.create_manual(f.get("nama", "").strip(), f.get("alamat", "").strip(), f.get("metode", "").strip(), raw)
        except S.OrderError as e:
            flash(e.msg, "err")
        else:
            audit("pesanan manual", oid)
            flash("Pesanan manual dicatat.", "ok")
            return redirect(url_for("pesanan"))
    return render_template("order_new.html", prods=prods)


@app.route("/admin/pesanan/<oid>/update", methods=["POST"])
@login_required
def pesanan_update(oid):
    f = request.form
    new = f.get("status")
    back = redirect(url_for("pesanan", status=f.get("back", "")))
    if new not in C.STATUS:
        abort(400)
    try:
        cur, ref = S.set_status(oid, new, to_int(f.get("ongkir")), f.get("resi", "").strip()[:40],
                                f.get("catatan", "").strip()[:300], f.get("paid_ref", "").strip()[:60], f.get("cek") == "on")
    except S.OrderError as e:
        if e.code == 404:
            abort(404)
        flash(e.msg, "err")
        return back
    audit("status pesanan" if new != cur else "ubah pesanan", f"{oid}: {cur} → {new}" + (" · referensi pembayaran dicatat" if ref else ""))
    flash(f"Pesanan {oid} diperbarui.", "ok")
    return back


@app.route("/admin/pesanan/<oid>/hapus", methods=["POST"])
@login_required
def pesanan_hapus(oid):
    row = S.db("SELECT status FROM orders WHERE id=?", (oid,), one=True) or abort(404)
    if row["status"] not in C.INACTIVE:
        flash("Hanya pesanan Batal atau Kedaluwarsa yang boleh dihapus (agar catatan keuangan tetap utuh).", "err")
    else:
        S.db("DELETE FROM orders WHERE id=?", (oid,), write=True)
        audit("hapus pesanan", oid)
        flash("Pesanan dihapus.", "ok")
    return redirect(url_for("pesanan", status=request.form.get("back", "")))


@app.route("/admin/pesanan/<oid>/anonim", methods=["POST"])
@login_required
def pesanan_anonim(oid):
    """Permintaan penghapusan data pribadi pembeli: nama dan alamat dihapus, catatan keuangan tetap ada."""
    if S.anonymize_order(oid):
        audit("hapus data pribadi", oid)
        flash("Data pribadi pembeli dihapus; catatan keuangan dipertahankan.", "ok")
    else:
        flash("Hanya pesanan Selesai/Batal/Kedaluwarsa yang bisa dianonimkan.", "err")
    return redirect(url_for("pesanan", status=request.form.get("back", "")))


@app.route("/admin/pesanan/export.csv")
@login_required
def pesanan_csv():
    audit("ekspor CSV pesanan", "")
    safe = lambda v: ("'" + str(v)) if str(v)[:1] in "=+-@" else v   # cegah CSV injection
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["ID", "Waktu", "Nama", "Alamat", "Pembayaran", "Item", "Subtotal", "Ongkir", "Total", "Status",
                "Dibayar pada", "Ref pembayaran", "Resi", "Catatan"])
    for r in S.db("SELECT * FROM orders ORDER BY created DESC"):
        it = "; ".join(f"{i['nama']}{' (' + i['motif'] + ')' if i.get('motif') else ''} x{i['qty']}" for i in json.loads(r["items"]))
        w.writerow([safe(x) for x in [r["id"], S.to_local(r["created"]), r["nama"], r["alamat"], r["metode"], it, r["total"],
                                      r["ongkir"], r["total"] + r["ongkir"], C.STATUS.get(r["status"], r["status"]),
                                      S.to_local(r["paid_at"]), r["paid_ref"], r["resi"], r["catatan"]]])
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=pesanan-batikku.csv"})


@app.route("/admin/log")
@login_required
def log_aktivitas():
    return render_template("log.html", rows=S.db("SELECT * FROM audit ORDER BY id DESC LIMIT 200"))


# ====================================================================== start
S.seed_stock()
S.start_scheduler()

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if cmd == "jobs":
        print(json.dumps(S.run_jobs(), ensure_ascii=False, indent=2))
    elif cmd == "backup":
        print("Backup dibuat:", S.backup_db(force=True))
    elif cmd == "restore" and len(sys.argv) > 2:
        S.restore_db(sys.argv[2])
        print("Database dipulihkan dari", sys.argv[2])
    elif cmd == "serve":
        app.run(host="127.0.0.1", port=C.num("PORT", 5000), debug=C.DEBUG)
    else:
        sys.exit("Perintah: serve | jobs | backup | restore <file>")
