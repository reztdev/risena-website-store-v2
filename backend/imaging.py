"""Pemrosesan gambar upload yang aman (F-11).

Urutan pemeriksaan: ekstensi -> baca HEADER saja (format asli & dimensi, belum decode penuh) ->
tolak jika terlalu besar/animasi -> baru decode, perkecil, simpan sebagai WEBP bernama acak.
"""
import uuid
import warnings

from PIL import Image, ImageFile, ImageFilter, ImageOps, ImageStat, UnidentifiedImageError

import config as C

ImageFile.LOAD_TRUNCATED_IMAGES = False
Image.MAX_IMAGE_PIXELS = C.MAX_PIXELS            # Pillow juga menolak jauh di atas batas ini
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


class ImageRejected(ValueError):
    """Gambar ditolak dengan pesan yang aman ditampilkan ke admin."""


def quality_warnings(img):
    """Peringatan kualitas foto produk (TIDAK memblokir upload): resolusi, rasio, buram, terlalu gelap/terang."""
    w, h = img.size
    out = []
    if min(w, h) < C.MIN_SIDE_WARN:
        out.append(f"Resolusi kecil ({w}×{h}). Disarankan minimal {C.MIN_SIDE_WARN}px di sisi terpendek agar tajam di HP.")
    if max(w, h) / max(1, min(w, h)) > 1.6:
        out.append("Foto terlalu memanjang; akan terpotong di tampilan persegi. Gunakan rasio 1:1 atau 4:5.")
    g = img.convert("L")
    g.thumbnail((512, 512))
    lap = g.filter(ImageFilter.Kernel((3, 3), (0, -1, 0, -1, 4, -1, 0, -1, 0), 1, 128))
    if ImageStat.Stat(lap).var[0] < C.BLUR_VAR:
        out.append("Foto tampak buram atau terlalu polos. Pastikan fokus tajam dan produk terlihat jelas.")
    mean = ImageStat.Stat(g).mean[0]
    if mean < 45:
        out.append("Foto terlalu gelap. Coba foto dekat jendela dengan cahaya alami.")
    elif mean > 225:
        out.append("Foto terlalu terang (overexposed). Kurangi cahaya langsung atau blitz.")
    return out


def save_image(file, max_side=1200, report=None):
    """Validasi, perkecil, dan simpan sebagai WEBP. Mengembalikan 'foto/xxxx.webp' (atau None jika tidak ada file)."""
    if not file or not file.filename:
        return None
    if file.filename.rsplit(".", 1)[-1].lower() not in C.ALLOWED_EXT:
        raise ImageRejected("Format foto harus JPG, PNG, atau WEBP.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)   # peringatan bom dekompresi dijadikan penolakan
        try:
            img = Image.open(file.stream)                                # hanya membaca header
            if img.format not in ALLOWED_FORMATS:
                raise ImageRejected("Isi file bukan JPG/PNG/WEBP yang valid.")
            w, h = img.size
            if w <= 0 or h <= 0 or max(w, h) > C.MAX_DIM or w * h > C.MAX_PIXELS:
                raise ImageRejected(
                    f"Dimensi foto terlalu besar ({w}x{h}). Maksimal {C.MAX_DIM}px per sisi dan {C.MAX_PIXELS // 1_000_000} megapiksel.")
            if getattr(img, "n_frames", 1) > 1:
                raise ImageRejected("Foto animasi tidak didukung. Gunakan gambar diam.")
            if img.format == "JPEG":
                img.draft("RGB", (max_side * 2, max_side * 2))           # decode JPEG langsung diperkecil (hemat memori)
            img.load()
        except ImageRejected:
            raise
        except (Image.DecompressionBombError, Image.DecompressionBombWarning):
            raise ImageRejected("Dimensi foto terlalu besar.")
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
            raise ImageRejected("File bukan gambar yang valid.")
    img = ImageOps.exif_transpose(img)
    if report is not None:
        report.extend(quality_warnings(img))
    img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
    img.thumbnail((max_side, max_side))
    name = f"{uuid.uuid4().hex[:12]}.webp"
    path = C.FOTO_DIR / name
    img.save(path, "WEBP", quality=82)
    try:
        path.chmod(0o644)
    except OSError:
        pass
    return f"foto/{name}"
