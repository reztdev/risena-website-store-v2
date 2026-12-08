/* Terapkan tema sebelum halaman digambar (mencegah kedipan). File eksternal agar CSP bisa melarang inline script. */
try{var t=localStorage.getItem("bk-theme");if(!t)t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";document.documentElement.dataset.theme=t}catch(e){}
