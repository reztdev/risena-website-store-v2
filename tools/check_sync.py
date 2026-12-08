"""Pastikan daftar metode pembayaran di frontend (assets/js/app.js) SAMA dengan backend (backend/config.py).
Ketidaksinkronan membuat pesanan sah ditolak server. Dijalankan juga oleh tests/test_security.py."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def check():
    js = (ROOT / "assets" / "js" / "app.js").read_text("utf-8")
    cfg = (ROOT / "backend" / "config.py").read_text("utf-8")
    js_metode = re.findall(r"'([^']+)'", re.search(r"const METODE=\[(.*?)\]", js).group(1))
    py_metode = re.findall(r'"([^"]+)"', re.search(r"METODE = \[(.*?)\]", cfg).group(1))
    errs = []
    if js_metode != py_metode:
        errs.append(f"METODE berbeda: frontend={js_metode} backend={py_metode}")
    return errs


if __name__ == "__main__":
    e = check()
    print("\n".join(e) if e else "OK: metode pembayaran sinkron antara frontend dan backend")
    sys.exit(1 if e else 0)
