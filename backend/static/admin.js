// Pratinjau foto sebelum upload
document.querySelectorAll('input[type=file][data-preview]').forEach(inp => {
  inp.addEventListener('change', () => {
    const box = document.getElementById(inp.dataset.preview), f = inp.files[0];
    if (!box || !f) return;
    box.style.backgroundImage = `url(${URL.createObjectURL(f)})`;
    box.textContent = '';
  });
});
// Konfirmasi sebelum menghapus
document.querySelectorAll('form[data-confirm]').forEach(f =>
  f.addEventListener('submit', e => { if (!confirm(f.dataset.confirm)) e.preventDefault(); }));
// Pencarian produk di dashboard
// Pencarian + filter "belum lengkap" di dashboard
(function () {
  const cari = document.getElementById('cari'); let only = false;
  const apply = () => { const q = cari ? cari.value.toLowerCase() : '';
    document.querySelectorAll('#list .row').forEach(r => r.style.display = (r.dataset.nama.includes(q) && (!only || r.dataset.lengkap === '0')) ? '' : 'none'); };
  if (cari) cari.addEventListener('input', apply);
  document.querySelectorAll('[data-flt]').forEach(b => b.addEventListener('click', () => { only = b.dataset.flt === 'kurang'; document.querySelectorAll('[data-flt]').forEach(x => x.classList.toggle('on', x === b)); apply(); }));
})();

// Pengelola galeri foto produk (upload banyak foto, atur urutan, hapus)
(function () {
  const box = document.getElementById('galed'); if (!box) return;
  const gl = document.getElementById('gl'), count = document.getElementById('gcount'), file = document.getElementById('gfile'), add = document.getElementById('addph');
  const MAX = +box.dataset.max, MIN = +box.dataset.min;
  const refresh = () => {
    const n = gl.children.length;
    count.textContent = n ? `${n} foto${n < MIN ? ` (minimal ${MIN})` : ''}` : 'Belum ada foto';
    add.classList.toggle('off', n >= MAX);
    count.style.color = n && n < MIN ? 'var(--red)' : '';
  };
  const item = (path) => {
    const d = document.createElement('div'); d.className = 'gi'; d.dataset.path = path;
    d.innerHTML = '<span class="gimg"></span><span class="gtag">Sampul</span><div class="gb"><button type="button" data-gm="-1" aria-label="Geser ke kiri">◀</button><button type="button" data-gm="1" aria-label="Geser ke kanan">▶</button><button type="button" data-gx aria-label="Hapus foto">✕</button></div><input type="hidden" name="galeri"><input class="galt" name="galeri_alt" maxlength="140" placeholder="Deskripsi foto (untuk Google)"><div class="gw"></div>';
    d.querySelector('.gimg').style.backgroundImage = `url('/${path}')`;
    d.querySelector('input').value = path; return d;
  };
  gl.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return; const it = b.closest('.gi');
    if ('gx' in b.dataset) it.remove();
    else if (b.dataset.gm == '-1' && it.previousElementSibling) gl.insertBefore(it, it.previousElementSibling);
    else if (b.dataset.gm == '1' && it.nextElementSibling) gl.insertBefore(it.nextElementSibling, it);
    refresh();
  });
  file.addEventListener('change', async () => {
    for (const f of [...file.files]) {
      if (gl.children.length >= MAX) { alert(`Maksimal ${MAX} foto per produk.`); break; }
      const fd = new FormData(); fd.append('file', f);
      try {
        const r = await fetch(box.dataset.url, { method: 'POST', body: fd, headers: { 'X-CSRF': box.dataset.csrf } });
        const j = await r.json();
        if (j.ok) { const it = item(j.path); (j.warnings || []).forEach(w => { const s = document.createElement("div"); s.textContent = "⚠ " + w; it.querySelector(".gw").appendChild(s); }); gl.appendChild(it); } else alert(j.error || 'Upload gagal.');
      } catch (x) { alert('Upload gagal. Periksa koneksi atau login ulang.'); }
      refresh();
    }
    file.value = '';
  });
  refresh();
})();

// Kalkulator harga jual: harga barang + ongkir yang dimasukkan ke harga
(function () {
  const hb = document.getElementById('hb'), og = document.getElementById('og'), hj = document.getElementById('hj'), btn = document.getElementById('hjbtn');
  if (!hb) return;
  const n = el => parseInt((el.value || '').replace(/\D/g, '') || '0', 10);
  const upd = () => { hj.textContent = 'Rp ' + (n(hb) + n(og)).toLocaleString('id-ID'); };
  hb.addEventListener('input', upd); og.addEventListener('input', upd);
  btn.addEventListener('click', () => { const t = n(hb) + n(og); if (t > 0) document.querySelector('[name=harga]').value = t; });
})();

// Kerangka deskripsi/spesifikasi + penghitung huruf deskripsi
(function () {
  const T = {
    deskripsi: "[Kalimat pembuka: produk apa dan cocok untuk siapa/kapan dipakai.]\nDibuat dari kain batik pilihan (perca/batik lembaran) dan dijahit rapi dengan tangan.\nCocok untuk: ...\nPerawatan: cuci tangan dengan air dingin, jangan diperas, jemur di tempat teduh.\nCatatan: motif kain acak sesuai ketersediaan, setiap produk unik.",
    spesifikasi: "Ukuran: ± ... x ... cm\nBerat: ± ... g\nBahan: ...\nPenutup: ...\nLapisan dalam: ..."
  };
  const d = document.querySelector('[name=deskripsi]'), c = document.getElementById('dcount');
  const upd = () => { if (!d || !c) return; const n = d.value.trim().length; c.textContent = `${n} huruf${n < 60 ? ' (minimal 60 agar dinilai lengkap)' : ''}`; c.style.color = n < 60 ? 'var(--red)' : ''; };
  document.querySelectorAll('[data-fill]').forEach(b => b.addEventListener('click', () => {
    const ta = document.querySelector(`[name=${b.dataset.fill}]`);
    if (ta.value.trim() && !confirm('Timpa isi saat ini dengan kerangka?')) return;
    ta.value = T[b.dataset.fill]; ta.focus(); upd();
  }));
  if (d) d.addEventListener('input', upd);
  upd();
})();
