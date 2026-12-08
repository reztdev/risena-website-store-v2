"""SEO dasar (Tahap 1): meta tag, halaman produk yang bisa dirayapi, sitemap.xml, robots.txt, JSON-LD.

Murni fungsi (tanpa Flask/database) agar dipakai bersama oleh server (app.py) dan tools/build_static.py.
Semua teks dari katalog di-escape: HTML lewat esc(), JSON-LD lewat ld() (karakter '<' dijadikan \\u003c).
Catatan: Shop dan Cerita adalah tampilan di halaman utama (#shop, #cerita), bukan URL terpisah, sehingga Google
menganggapnya satu halaman. Halaman yang diindeks: beranda + satu halaman per produk (/produk/<slug>).
"""
import html
import json
import re
from xml.sax.saxutils import escape as xesc

DEFAULT_TITLE = "Tas, Dompet & Souvenir Batik Handmade"
DEFAULT_DESC = "Tas, dompet, dan souvenir handmade dari kain batik pilihan. Pesan mudah lewat WhatsApp, dikirim ke seluruh Indonesia."
FONT_LINK = "https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@500;600&family=Inter:wght@400;500&display=swap"
START, END = "<!--SEO:START-->", "<!--SEO:END-->"
DEFAULT_NOTE = "Motif kain dipilihkan acak sesuai ketersediaan karena dibuat dari kain perca/batik lembaran, jadi bisa berbeda dari foto. Setiap produk unik."
DEFAULT_SHIP = "Harga sudah termasuk ongkir ke seluruh Indonesia. Wilayah tertentu bisa dikenai tambahan; kami infokan lewat WhatsApp sebelum Anda membayar."


def esc(s):
    return html.escape("" if s is None else str(s), quote=True)


def ld(obj):
    """JSON-LD aman di dalam <script>: '<' dan '&' di-escape sehingga tidak bisa menutup tag script."""
    return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def slugify(t):
    s = re.sub(r"[^a-z0-9]+", "-", str(t).lower()).strip("-")
    return s[:50].strip("-") or "produk"


def product_slug(p):
    s = slugify(p["nama"])
    return p["id"] if p["id"].startswith(s) else f"{s}-{p['id']}"


def find_product(data, slug):
    """Cari produk dari slug. Mengembalikan (produk, exact). exact=False bila nama sudah berubah (slug lama) -> arahkan 301."""
    for p in data["produk"]:
        if product_slug(p) == slug:
            return p, True
    best = None
    for p in data["produk"]:
        if (slug == p["id"] or slug.endswith("-" + p["id"])) and (best is None or len(p["id"]) > len(best["id"])):
            best = p
    return (best, False) if best else (None, False)


def truncate(text, n=155):
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(t) <= n:
        return t
    cut = t[:n].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return cut + "…"


def site(data):
    url = str(data.get("url") or "").strip().rstrip("/")
    return {"name": data.get("nama_toko") or "Batikku", "url": url, "gsc": str(data.get("gsc") or "").strip(),
            "desc": (data.get("deskripsi_toko") or "").strip() or DEFAULT_DESC, "wa": re.sub(r"\D", "", str(data.get("wa") or ""))}


def aktif(data):
    return [p for p in data["produk"] if p.get("aktif", True)]


def abs_url(s, path):
    return s["url"] + path if s["url"] else None


def image_url(s, path, rel_prefix=""):
    """URL gambar: absolut bila URL situs diisi, jika tidak relatif."""
    if not path or not re.fullmatch(r"foto/[\w.\-]+\.(webp|jpe?g|png)", path, re.I):
        return None
    return (s["url"] + "/" + path) if s["url"] else rel_prefix + path


def og_image(s, data):
    for b in data.get("banner", []):
        u = image_url(s, b.get("foto"))
        if u:
            return u
    for p in aktif(data):
        u = image_url(s, p.get("foto"))
        if u:
            return u
    return None


def head_tags(s, title, desc, path, image=None, kind="website", ld_blocks=()):
    canon = abs_url(s, path)
    d = truncate(desc)
    out = [f"<title>{esc(title)}</title>", f'<meta name="description" content="{esc(d)}">']
    if canon:
        out.append(f'<link rel="canonical" href="{esc(canon)}">')
    if s["gsc"]:
        out.append(f'<meta name="google-site-verification" content="{esc(s["gsc"])}">')
    og = [("og:type", kind), ("og:site_name", s["name"]), ("og:title", title), ("og:description", d), ("og:locale", "id_ID")]
    if canon:
        og.append(("og:url", canon))
    if image:
        og.append(("og:image", image))
    out += [f'<meta property="{k}" content="{esc(v)}">' for k, v in og]
    out.append(f'<meta name="twitter:card" content="{"summary_large_image" if image else "summary"}">')
    out += [f'<script type="application/ld+json">{ld(b)}</script>' for b in ld_blocks]
    return "\n".join(out)


def home_ld(s):
    org = {"@context": "https://schema.org", "@type": "Organization", "name": s["name"], "description": s["desc"]}
    if s["url"]:
        org["url"] = s["url"] + "/"
    if s["wa"]:
        org["contactPoint"] = {"@type": "ContactPoint", "telephone": "+" + s["wa"], "contactType": "customer service", "availableLanguage": "Indonesian"}
    site_ld = {"@context": "https://schema.org", "@type": "WebSite", "name": s["name"]}
    if s["url"]:
        site_ld["url"] = s["url"] + "/"
    return [org, site_ld]


def links_html(data, prefix=""):
    items = "".join(f'<li><a href="{esc(prefix)}produk/{esc(product_slug(p))}">{esc(p["nama"])}</a></li>' for p in aktif(data))
    return f'<nav class="seo-links" aria-label="Katalog produk"><b>Katalog</b><ul>{items}</ul></nav>' if items else ""


def render_index(text, data):
    """Sisipkan meta SEO, JSON-LD, dan daftar tautan produk ke index.html (penanda <!--SEO:START--> ... <!--SEO:END-->)."""
    s = site(data)
    head = head_tags(s, f"{s['name']} – {DEFAULT_TITLE}", s["desc"], "/", og_image(s, data), ld_blocks=home_ld(s))
    if START in text and END in text:
        text = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda m: START + "\n" + head + "\n" + END, text, flags=re.S)
    return text.replace("<!--SEO:LINKS-->", links_html(data))


def _price(n):
    return "Rp " + f"{int(n):,}".replace(",", ".")


def render_product(data, p):
    """Halaman produk lengkap dan bisa dirayapi (teks nyata, bukan hasil JavaScript)."""
    s = site(data)
    slug, kat = product_slug(p), p.get("kategori", "")
    path = f"/produk/{slug}"
    allg = p.get("galeri") or ([p["foto"]] if p.get("foto") else [])
    alts_all = (p.get("galeri_alt") or []) if p.get("galeri") else []
    pairs = [(u, (alts_all[i] if i < len(alts_all) else "")) for i, u in enumerate(allg) if image_url(s, u)]
    gal = [u for u, _ in pairs]
    desc = (p.get("deskripsi") or "").strip() or f"{p['nama']} handmade dari kain batik pilihan."
    title = f"{p['nama']} – {kat} Batik Handmade | {s['name']}" if kat else f"{p['nama']} | {s['name']}"
    out_of_stock = p.get("stok") == 0
    prod_ld = {"@context": "https://schema.org", "@type": "Product", "name": p["nama"], "description": truncate(desc, 500), "sku": p["id"],
               "category": kat, "brand": {"@type": "Brand", "name": s["name"]},
               "offers": {"@type": "Offer", "priceCurrency": "IDR", "price": str(int(p["harga"])), "itemCondition": "https://schema.org/NewCondition",
                          "availability": "https://schema.org/OutOfStock" if out_of_stock else "https://schema.org/InStock"}}
    if gal:
        prod_ld["image"] = [image_url(s, u) for u in gal]
    if abs_url(s, path):
        prod_ld["offers"]["url"] = abs_url(s, path)
    if data.get("gratis_ongkir"):                          # ongkir termasuk harga -> tarif pengiriman 0
        prod_ld["offers"]["shippingDetails"] = {"@type": "OfferShippingDetails", "shippingRate": {"@type": "MonetaryAmount", "value": "0", "currency": "IDR"},
                                                "shippingDestination": {"@type": "DefinedRegion", "addressCountry": "ID"}}
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Beranda", **({"item": s["url"] + "/"} if s["url"] else {})},
        {"@type": "ListItem", "position": 2, "name": p["nama"]}]}
    head = head_tags(s, title, desc, path, image_url(s, gal[0]) if gal else og_image(s, data), kind="product", ld_blocks=[prod_ld, crumbs])
    specs = "".join(f"<tr><td>{esc(a.strip())}</td><td>{esc(b.strip())}</td></tr>" for a, _, b in (x.partition(":") for x in p.get("spesifikasi", []) if ":" in x))
    imgs = "".join(f'<img class="pimg" src="../{esc(u)}" alt="{esc(a or (p["nama"] + (" – foto " + str(i + 1) if i else "")))}" width="800" height="800" loading="{"eager" if i == 0 else "lazy"}">'
                   for i, (u, a) in enumerate(pairs))
    harga = _price(p["harga"]) + (f' <s class="cr big">{_price(p["harga_coret"])}</s>' if int(p.get("harga_coret") or 0) > int(p["harga"]) else "")
    shopee = f'<a class="btn o full" rel="noopener noreferrer" target="_blank" href="{esc(p["shopee"])}">Beli di Shopee</a>' if str(p.get("shopee", "")).startswith("https://") else ""
    paras = "".join(f"<p>{esc(x)}</p>" for x in desc.split("\n") if x.strip())
    paras += f'<div class="nbox">{esc((data.get("catatan_motif") or "").strip() or DEFAULT_NOTE)}</div>'
    if data.get("gratis_ongkir"):
        paras += f'<div class="nbox"><b>✓ Gratis ongkir.</b> {esc((data.get("ongkir_info") or "").strip() or DEFAULT_SHIP)}</div>'
    return f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8">
<script src="../assets/js/theme.js"></script>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
{head}
<link href="{FONT_LINK}" rel="stylesheet">
<link rel="stylesheet" href="../assets/css/style.css">
</head>
<body>
<header><div class="hd"><a class="logo" href="../" style="text-decoration:none">{esc(s['name'])}</a><div class="seo-nav"><a class="lk" href="../">Beranda</a><a class="lk" href="../#shop">Shop</a><a class="lk" href="../#cerita">Cerita</a></div></div></header>
<main>
<nav class="back" aria-label="Breadcrumb" style="display:block"><a href="../">Beranda</a> / <a href="../#shop">{esc(kat or 'Produk')}</a> / {esc(p['nama'])}</nav>
<article class="dt">
<div class="pgal">{imgs or '<div class="pph"></div>'}</div>
<div><small style="color:var(--mut);letter-spacing:.14em;text-transform:uppercase;font-size:11px">{esc(kat)}</small><h1>{esc(p['nama'])}</h1>
<div class="pr">{harga}</div>{'<div class="sold">Stok habis</div>' if out_of_stock else ''}
<div class="lbl">Deskripsi</div>{paras}
{'<div class="lbl">Spesifikasi</div><table class="spec">' + specs + '</table>' if specs else ''}
<div class="acts"><a class="btn full" href="../#item-{esc(p['id'])}">Lihat &amp; Pesan di Toko</a>{shopee}</div></div>
</article>
</main>
<footer>{esc(s['name'])} · HANDMADE DI INDONESIA</footer>
</body>
</html>
"""


def render_sitemap(data):
    s = site(data)
    urls = [(s["url"] + "/", "1.0")] + [(f"{s['url']}/produk/{product_slug(p)}", "0.8") for p in aktif(data)]
    body = "".join(f"<url><loc>{xesc(u)}</loc><priority>{pr}</priority></url>" for u, pr in urls)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>\n'


def render_robots(data, backend=True):
    s = site(data)
    lines = ["User-agent: *", "Allow: /"]
    if backend:
        lines += ["Disallow: /admin", "Disallow: /api/"]           # bukan pengaman, hanya agar tidak muncul di Google
    if s["url"]:
        lines.append(f"Sitemap: {s['url']}/sitemap.xml")
    return "\n".join(lines) + "\n"


def audit(data):
    """Checklist SEO untuk admin: daftar (ok, judul, saran)."""
    s = site(data)
    pr = aktif(data)
    n_desc = sum(1 for p in pr if len((p.get("deskripsi") or "").strip()) >= 60)
    n_foto = sum(1 for p in pr if p.get("galeri") or p.get("foto"))
    n_spec = sum(1 for p in pr if p.get("spesifikasi"))
    n_alt_t = sum(1 for p in pr if p.get("galeri"))
    n_alt = sum(1 for p in pr if p.get("galeri") and len(p.get("galeri_alt") or []) == len(p["galeri"]) and all((a or "").strip() for a in p["galeri_alt"]))
    dl = len((data.get("deskripsi_toko") or "").strip())
    return [
        (bool(s["url"]), "URL situs diisi", "Isi alamat situs (https://domainmu.com) agar canonical, pratinjau WhatsApp, dan sitemap memakai domain yang benar."),
        (70 <= dl <= 160, f"Deskripsi toko 70–160 huruf (sekarang {dl})", "Tulis ringkasan toko yang menarik, muncul di hasil Google."),
        (bool(s["gsc"]), "Kode verifikasi Google Search Console", "Tempel kode dari Search Console agar situs bisa didaftarkan."),
        (bool(og_image(s, data)), "Gambar pratinjau (foto banner/produk)", "Unggah foto agar link yang dibagikan tampil dengan gambar."),
        (bool(pr) and n_desc == len(pr), f"Deskripsi produk ≥ 60 huruf ({n_desc}/{len(pr)})", "Deskripsi yang lengkap membantu produk ditemukan."),
        (bool(pr) and n_foto == len(pr), f"Produk memiliki foto ({n_foto}/{len(pr)})", "Google dan pembeli lebih menyukai produk berfoto."),
        (bool(pr) and n_spec == len(pr), f"Produk memiliki spesifikasi ({n_spec}/{len(pr)})", "Isi bahan, ukuran, berat."),
        (n_alt_t > 0 and n_alt == n_alt_t, f"Foto punya teks alternatif ({n_alt}/{n_alt_t} produk berfoto)", "Isi kolom 'Deskripsi foto' di form produk; membantu Google Gambar dan pembaca layar."),
    ]
