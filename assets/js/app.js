/* Batikku – logika tampilan. Data produk ada di data/products.js (jangan edit produk di sini). */
const {wa:WA,banner:BANNER,produk:_PRODUK}=window.BATIKKU;
const PRODUK=_PRODUK.filter(p=>p.aktif!==false);
const API=!!window.BATIKKU_API;
/* Produk dibuat dari kain perca/batik lembaran: motif tidak bisa dipilih atau dijamin. Teks bisa diubah di admin -> Pengaturan. */
const CATATAN=window.BATIKKU.catatan_motif||'Motif kain dipilihkan acak sesuai ketersediaan karena dibuat dari kain perca/batik lembaran, jadi bisa berbeda dari foto. Setiap produk unik.';
const GRATIS=!!window.BATIKKU.gratis_ongkir;
const ONGKIR_INFO=window.BATIKKU.ongkir_info||'Harga sudah termasuk ongkir ke seluruh Indonesia. Wilayah tertentu bisa dikenai tambahan; kami infokan lewat WhatsApp sebelum Anda membayar.';
const infoBox=()=>`<div class="nbox">${h(CATATAN)}</div>${GRATIS?`<div class="nbox"><b>✓ Gratis ongkir.</b> ${h(ONGKIR_INFO)}</div>`:''}`;   /* true hanya bila dilayani backend Flask (penanda disisipkan server) */
const NAMA=window.BATIKKU.nama_toko||'Batikku';
const DESC0=(document.querySelector('meta[name=description]')||{}).content||'';
const setMeta=(t,d)=>{document.title=t;const m=document.querySelector('meta[name=description]');if(m)m.content=(d||DESC0).replace(/\s+/g,' ').slice(0,155)};
setMeta(NAMA+' – Tas, Dompet & Souvenir Batik Handmade');document.querySelectorAll('[data-brand]').forEach(e=>e.textContent=NAMA);
/* METODE HARUS sama dengan backend/config.py (dicek tools/check_sync.py). POLA hanya dekorasi latar placeholder, BUKAN pilihan motif untuk pembeli. */
const METODE=['Transfer Bank','QRIS','Belum tahu, tanya admin'];
const POLA={kawung:['Kawung Sogan','#cdb594','#eadfcb'],parang:['Parang Indigo','#9fb0c6','#dde4ec'],mega:['Mega Mendung','#c9a39a','#efe0db'],truntum:['Truntum Sage','#a3b5a0','#e2e9df']};
const IC={bag:'<path d="M5 8h14l-1 12H6z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/>',wallet:'<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10h18"/><circle cx="16.5" cy="14.5" r=".6"/>',pouch:'<path d="M4 10h16v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="M4 10l2-4h12l2 4"/>',key:'<circle cx="8" cy="12" r="3.5"/><path d="M11.5 12H21M17 12v3M20 12v2"/>'};
const icon=(k,c='ic')=>`<svg class="${c}" viewBox="0 0 24 24">${IC[k]||IC.bag}</svg>`;
const P=PRODUK.map(x=>[x.id,x.nama,x.kategori,x.harga,x.ikon||'bag',x.deskripsi,x.tag||'',x.terjual||0,x.spesifikasi.join('\n'),x.foto||'',x.shopee||'',x.harga_coret||0,x.label_diskon||'',x.galeri||[],x.stok??null,x.galeri_alt||[]]);
const TAGN={best:'Best Seller',hot:'Hot',trendy:'Trendy'};
/* harga coret & label diskon: p[11]=harga coret, p[12]=label manual (kosong = otomatis -%) */
const pct=p=>Math.round((p[11]-p[3])/p[11]*100),ada=p=>p[11]>p[3],h=s=>String(s??'').replace(/[&<>"'`]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;','`':'&#96;'}[c])),badge=p=>p[12]?h(p[12]):(ada(p)?'-'+pct(p)+'%':'');
const rp=n=>'Rp '+n.toLocaleString('id-ID');
/* tanda petik tunggal dipakai di url() agar aman di dalam atribut style="..." */
const encSvg=t=>encodeURIComponent(t).replace(/'/g,'%27').replace(/\(/g,'%28').replace(/\)/g,'%29');
const pat=m=>{const [,a,b]=POLA[m];let s;
 if(m=='kawung')s=`<circle cx="10" cy="20" r="8" fill="${a}"/><circle cx="30" cy="20" r="8" fill="${a}"/><circle cx="20" cy="10" r="8" fill="${a}" opacity=".6"/><circle cx="20" cy="30" r="8" fill="${a}" opacity=".6"/>`;
 else if(m=='parang')s=`<path d="M-5 25L25 -5M5 45L45 5M-5 45L5 35" stroke="${a}" stroke-width="5" fill="none"/>`;
 else if(m=='mega')s=`<path d="M0 30Q10 10 20 30T40 30M0 14Q10 -6 20 14T40 14" stroke="${a}" stroke-width="3.5" fill="none"/>`;
 else s=`<path d="M20 6L23 17L34 20L23 23L20 34L17 23L6 20L17 17Z" fill="${a}"/>`;
 return `url('data:image/svg+xml,${encSvg(`<svg xmlns='http://www.w3.org/2000/svg' width='100%' height='100%'><defs><pattern id='p' width='64' height='64' patternUnits='userSpaceOnUse' viewBox='0 0 40 40'><rect width='40' height='40' fill='${b}'/>${s}</pattern></defs><rect width='100%' height='100%' fill='url(#p)'/></svg>`)}')`};
/* URL gambar hanya boleh foto/... atau https://... tanpa karakter berbahaya */
const safeImg=u=>{u=String(u||'');return /^foto\/[\w.\-]+\.(webp|jpe?g|png)$/i.test(u)||/^https:\/\/[^\s"'<>()\\`]+$/i.test(u)?u:''};
const bg=(u,m)=>{const s=safeImg(u);return s?`url('${s}')`:pat(m)};
const $=s=>document.querySelector(s),MK=Object.keys(POLA),mo=p=>MK[P.indexOf(p)%4];
let cat='Semua',cart=[],sel=null,si=0,timer;
const newOid=()=>{const d=new Date();return 'BTK-'+String(d.getDate()).padStart(2,'0')+String(d.getMonth()+1).padStart(2,'0')+'-'+Math.floor(1000+Math.random()*9000)};
let oid=API?'':newOid();   /* mode backend: ID diterbitkan server setelah lolos anti-bot */
/* Stok: batasi jumlah di keranjang (server tetap memeriksa ulang) */
const qtyIn=id=>cart.filter(c=>c.id==id).reduce((a,c)=>a+c.q,0),stokMax=id=>{const v=(P.find(p=>p[0]==id)||[])[14];return v==null?Infinity:v};
function toast(m){let t=document.getElementById('toast');if(!t){t=document.createElement('div');t.id='toast';t.className='toast';document.body.appendChild(t)}t.textContent=m;t.style.opacity=1;clearTimeout(toast.t);toast.t=setTimeout(()=>t.style.opacity=0,2200)}
try{const m={};JSON.parse(localStorage.getItem('bk')||'[]').forEach(c=>{if(P.some(p=>p[0]==c.id)&&Number.isInteger(c.q)&&c.q>0)m[c.id]=Math.min(99,(m[c.id]||0)+c.q)});cart=Object.entries(m).map(([id,q])=>({id,q}))}catch(e){}
const save=()=>{try{localStorage.setItem('bk',JSON.stringify(cart))}catch(e){}};
const card=p=>`<button class="card" data-p="${h(p[0])}">${badge(p)?`<em class="dsc">${badge(p)}</em>`:''}${p[14]===0?'<span class="tag">Stok Habis</span>':TAGN[p[6]]?`<span class="tag">${TAGN[p[6]]}</span>`:''}<div class="img" style="background-image:${bg(p[9],mo(p))}">${safeImg(p[9])?'':icon(p[4])}</div><small>${h(p[2])}</small><b>${h(p[1])}</b><span>${rp(p[3])}</span>${ada(p)?` <s class="cr">${rp(p[11])}</s>`:''}${GRATIS?'<em class="fo">Gratis ongkir</em>':''}</button>`;
/* slider */
const SL=BANNER.map((b,i)=>[b.atas,b.judul,['kawung','mega','truntum'][i%3],['bag','wallet','pouch'][i%3],b.foto||'']);
$('#sl').innerHTML=SL.map(s=>`<div class="sd" style="background-image:${bg(s[4],s[2])}">${safeImg(s[4])?'':icon(s[3],'big')}<div class="sc"><div class="eb">${h(s[0])}</div><h1>${h(s[1])}</h1><button class="btn w" data-g="shop">Shop</button></div></div>`).join('');
$('#dots').innerHTML=SL.map(()=>'<i></i>').join('');
const sl=$('#sl'),dots=[...document.querySelectorAll('#dots i')];
const setDot=()=>{si=Math.round(sl.scrollLeft/sl.clientWidth);dots.forEach((d,i)=>d.classList.toggle('on',i==si))};
sl.addEventListener('scroll',setDot);setDot();
const auto=()=>{clearInterval(timer);timer=setInterval(()=>{if(!$('#v-home').classList.contains('on'))return;sl.scrollTo({left:((si+1)%SL.length)*sl.clientWidth,behavior:'smooth'})},5000)};
sl.addEventListener('pointerdown',()=>clearInterval(timer));sl.addEventListener('pointerup',auto);auto();
/* home sections */
function homeSecs(){$('#hsecs').innerHTML=[['best','Best Seller'],['hot','Hot'],['trendy','Trendy']].map(([t,n])=>`<section class="hs"><div class="row"><h2>${n}</h2><button class="more" data-g="shop">Lihat semua</button></div><div class="grid">${P.filter(p=>p[6]==t).slice(0,4).map(card).join('')}</div></section>`).join('')}
homeSecs();
/* shop */
function tabs(){$('#tabs').innerHTML=['Semua',...new Set(P.map(p=>p[2]))].map(c=>`<button class="tab ${c==cat?'on':''}" data-c="${h(c)}">${h(c)}</button>`).join('')}
function list(){const q=$('#q').value.toLowerCase(),s=$('#so').value;let r=P.filter(p=>(cat=='Semua'||p[2]==cat)&&p[1].toLowerCase().includes(q));
 if(s=='lo')r.sort((a,b)=>a[3]-b[3]);if(s=='hi')r.sort((a,b)=>b[3]-a[3]);if(s=='best')r.sort((a,b)=>b[7]-a[7]);
 $('#grid').innerHTML=r.length?r.map(card).join(''):'<div class="empty">Produk tidak ditemukan</div>'}
/* detail */
/* Galeri foto produk: 3-6 foto (p[13]). Tanpa galeri: foto sampul tunggal atau pola batik. */
const galeri=p=>{const g=(Array.isArray(p[13])?p[13]:[]).slice(0,6);return g.length?g.map((u,i)=>({u,a:(Array.isArray(p[15])?p[15]:[])[i]||''})):[{u:p[9]||'',m:mo(p)}]};
const gallery=p=>{const g=galeri(p),n=g.length,B=x=>bg(x.u,x.m||mo(p)),al=(x,i)=>x.a||`${p[1]} – foto ${i+1}`;
 return `<div class="gal"><div class="gm"><div class="gt" id="gt">${g.map((x,i)=>`<div class="gs" role="img" aria-label="${h(al(x,i))}" style="background-image:${B(x)}">${safeImg(x.u)?'':icon(p[4])}</div>`).join('')}</div>${n>1?`<button class="ga prev" data-gs="-1" aria-label="Sebelumnya">‹</button><button class="ga next" data-gs="1" aria-label="Berikutnya">›</button>`:''}<span class="gc" id="gc">1 / ${n}</span></div>${n>1?`<div class="ths">${g.map((x,i)=>`<button class="th2 ${i?'':'on'}" data-gi="${i}" style="background-image:${B(x)}" aria-label="${h(al(x,i))}"></button>`).join('')}</div>`:''}</div>`};
function initGal(){const t=$('#gt');if(!t)return;const n=t.children.length,th=[...document.querySelectorAll('.th2')],c=$('#gc');
 t.onscroll=()=>{const i=Math.round(t.scrollLeft/t.clientWidth);c.textContent=(i+1)+' / '+n;th.forEach((x,k)=>x.classList.toggle('on',k==i))}}
const gNow=()=>{const t=$('#gt');return t?Math.round(t.scrollLeft/t.clientWidth):0};
const gGo=i=>{const t=$('#gt');if(!t)return;t.scrollTo({left:Math.max(0,Math.min(t.children.length-1,i))*t.clientWidth,behavior:'smooth'})};
document.addEventListener('click',e=>{const b=e.target.closest('[data-gi],[data-gs]');if(b)gGo(b.dataset.gi!==undefined?+b.dataset.gi:gNow()+ +b.dataset.gs)});
document.addEventListener('keydown',e=>{if($('#v-item').classList.contains('on')&&(e.key=='ArrowRight'||e.key=='ArrowLeft'))gGo(gNow()+(e.key=='ArrowRight'?1:-1))});
function drawItem(){const p=sel;$('#dt').innerHTML=`${gallery(p)}
<div><small style="color:var(--mut);letter-spacing:.14em;text-transform:uppercase;font-size:11px">${h(p[2])}${TAGN[p[6]]?' · '+TAGN[p[6]]:''}</small><h1>${h(p[1])}</h1><div class="pr">${rp(p[3])}${ada(p)?` <s class="cr big">${rp(p[11])}</s>`:''}${badge(p)?` <em class="dsc in">${badge(p)}</em>`:''}</div>${GRATIS?'<div class="fo big">✓ Gratis ongkir</div>':''}<div class="sold">Terjual ${h(p[7])}+ pcs${p[14]>0&&p[14]<=5?` · <b>Sisa ${p[14]}</b>`:''}</div>
<div class="lbl">Deskripsi</div><p style="margin:0">${h(p[5])}</p>
<div class="lbl">Spesifikasi</div><table class="spec">${p[8].split('\n').filter(Boolean).map(r=>{const i=r.indexOf(':'),a=r.slice(0,i),b=r.slice(i+1).trim();return `<tr><td>${h(a)}</td><td>${h(b)}</td></tr>`}).join('')}</table>
${infoBox()}
<div class="acts">${p[14]===0?'<button class="btn full" disabled style="opacity:.5;cursor:not-allowed">Stok Habis</button>':'<button class="btn full" id="add">Tambah ke Keranjang</button>'}${/^https:\/\//.test(p[10])?`<a class="btn o full" target="_blank" rel="noopener noreferrer" href="${h(p[10])}">Beli di Shopee</a><p class="note" style="margin:2px 0 0;text-align:center">Pilih Shopee jika ingin COD, voucher, atau garansi platform.</p>`:''}</div></div>`}
/* routing */
function show(v){document.querySelectorAll('.v').forEach(e=>e.classList.toggle('on',e.id=='v-'+v));$('#n-home').classList.toggle('on',v=='home');$('#n-shop').classList.toggle('on',v=='shop');$('#n-cerita').classList.toggle('on',v=='cerita');$('#b-cerita').classList.toggle('on',v=='cerita');$('#b-home').classList.toggle('on',v=='home');$('#b-shop').classList.toggle('on',v=='shop');window.scrollTo(0,0)}
function route(){const h=location.hash.slice(1);
 const sm=p=>setMeta(p?`${p[1]} – ${p[2]} Batik Handmade | ${NAMA}`:NAMA+' – Tas, Dompet & Souvenir Batik Handmade',p?p[5]:'');
 if(h.startsWith('item-')){const p=P.find(x=>x[0]==h.slice(5));if(p){if(sel!=p){sel=p}drawItem();initGal();sm(p);return show('item')}}
 if(h=='cerita'){setMeta('Cerita Kami – '+NAMA,'Kisah di balik '+NAMA+': kain batik pilihan, dijahit dengan tangan oleh perajin lokal.');return show('cerita')}
 if(h=='shop'){tabs();list();setMeta('Shop – Tas, Dompet & Souvenir Batik | '+NAMA,'Lihat seluruh koleksi tas, dompet, dan souvenir batik handmade '+NAMA+'. Pilih motif, pesan lewat WhatsApp.');return show('shop')}
 sm(null);show('home');setDot()}
const go=h=>{location.hash=h;if(!h)history.replaceState(null,'',location.pathname);route()};
addEventListener('hashchange',route);

/* ===================== Checkout aman (F-01, F-03, F-04) ===================== */
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
/* SHA-256 sinkron (untuk proof-of-work anti-bot; hasilnya dicocokkan dengan hashlib di tests/test_browser.py) */
const sha256=(()=>{const K=new Uint32Array([0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]);
 const R=(x,n)=>(x>>>n)|(x<<(32-n));
 return m=>{const l=m.length,p=new Uint8Array(((l+9+63)>>6)<<6);p.set(m);p[l]=128;const dv=new DataView(p.buffer);dv.setUint32(p.length-4,(l*8)>>>0);dv.setUint32(p.length-8,Math.floor(l*8/4294967296));
  let H=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];const w=new Uint32Array(64);
  for(let o=0;o<p.length;o+=64){for(let i=0;i<16;i++)w[i]=dv.getUint32(o+i*4);
   for(let i=16;i<64;i++){const a=w[i-15],b=w[i-2];w[i]=(w[i-16]+(R(a,7)^R(a,18)^(a>>>3))+w[i-7]+(R(b,17)^R(b,19)^(b>>>10)))|0}
   let [a,b,c,d,e,f,g,hh]=H;
   for(let i=0;i<64;i++){const t1=(hh+(R(e,6)^R(e,11)^R(e,25))+((e&f)^(~e&g))+K[i]+w[i])|0,t2=((R(a,2)^R(a,13)^R(a,22))+((a&b)^(a&c)^(b&c)))|0;hh=g;g=f;f=e;e=(d+t1)|0;d=c;c=b;b=a;a=(t1+t2)|0}
   H=H.map((x,i)=>(x+[a,b,c,d,e,f,g,hh][i])|0)}
  const out=new Uint8Array(32),ov=new DataView(out.buffer);H.forEach((x,i)=>ov.setUint32(i*4,x));return out}})();
const zbits=d=>{let n=0;for(const b of d){if(b===0){n+=8;continue}n+=Math.clz32(b)-24;break}return n};
async function solvePow(nonce,bits){const enc=new TextEncoder();let n=0;for(;;){const end=n+3000;for(;n<end;n++){if(zbits(sha256(enc.encode(nonce+':'+n)))>=bits)return n}await sleep(0)}}
function turnstileToken(sitekey){return new Promise((res,rej)=>{const go=()=>{let box=$('#tsbox');if(!box){box=document.createElement('div');box.id='tsbox';document.body.appendChild(box)}window.turnstile.render(box,{sitekey,callback:t=>res(t),'error-callback':()=>rej(new Error('Verifikasi gagal.')),'expired-callback':()=>rej(new Error('Verifikasi kedaluwarsa. Coba lagi.'))})};if(window.turnstile)return go();const s=document.createElement('script');s.src='https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';s.async=true;s.onload=go;s.onerror=()=>rej(new Error('Gagal memuat verifikasi.'));document.head.appendChild(s)})}
let ck=null,ckP=null;
const post=(u,b)=>fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});
/* Siapkan sesi checkout: lolos anti-bot -> server menerbitkan ID + token (terikat cookie sesi). */
function siapkan(){
 if(!API)return Promise.resolve(null);
 if(ck&&Date.now()-ck.at<6000000)return Promise.resolve(ck);
 if(ckP)return ckP;
 const p=(async()=>{
  let r=await post('api/challenge'),c=await r.json();
  if(!r.ok||!c.ok)throw Object.assign(new Error(c.error||'Tidak dapat menyiapkan checkout. Coba lagi sebentar.'),{status:r.status});
  const b=c.mode=='pow'?{nonce:c.nonce,exp:c.exp,sig:c.sig,n:await solvePow(c.nonce,c.bits)}:c.mode=='turnstile'?{ts:await turnstileToken(c.sitekey)}:{};
  r=await post('api/checkout',b);const j=await r.json();
  if(!r.ok||!j.ok)throw Object.assign(new Error(j.error||'Verifikasi gagal.'),{status:r.status});
  ck={id:j.id,token:j.token,at:Date.now(),minAt:Date.now()+(j.min_wait||0)*1000};oid=j.id;tampilOid();return ck})();
 ckP=p.finally(()=>{ckP=null});return ckP}
function tampilOid(){const e=document.getElementById('oidv');if(e)e.textContent=oid||'menyiapkan…'}
/* Stok terkini dari server (sumber kebenaran = database) */
function muatStok(){if(!API)return;fetch('api/stok').then(r=>r.json()).then(j=>{if(!j||!j.ok)return;P.forEach(p=>{p[14]=Object.prototype.hasOwnProperty.call(j.stok,p[0])?j.stok[p[0]]:null});homeSecs();if($('#v-shop').classList.contains('on'))list();if(sel&&$('#v-item').classList.contains('on')){drawItem();initGal()}}).catch(()=>{})}
/* Pesan WhatsApp dibuat dari RINGKASAN RESMI server (atau ringkasan lokal di mode statis) */
const waUrl=t=>`https://wa.me/${WA}?text=${encodeURIComponent(t)}`;
const waText=s=>`Halo ${NAMA}, saya ingin memesan.\nID Pesanan: ${s.id}\n\n`+s.items.map((i,k)=>`${k+1}. ${i.nama} x${i.qty} = ${rp(i.harga*i.qty)}`).join('\n')+`\n\nTotal: ${rp(s.total)} (${GRATIS?'sudah termasuk ongkir':'belum ongkir'})\nNama: ${s.nama}\nAlamat: ${s.alamat}\nPembayaran: ${s.metode}\n\nMohon konfirmasi stok, ongkir, dan instruksi pembayaran.`;
const lokalSummary=d=>({id:oid,total:cart.reduce((a,c)=>a+c.q*P.find(x=>x[0]==c.id)[3],0),nama:d.nama,alamat:d.alamat,metode:d.metode,items:cart.map(c=>{const p=P.find(x=>x[0]==c.id);return{nama:p[1],qty:c.q,harga:p[3]}})});
const err=m=>{const e=$('#werr');if(e)e.textContent=m||''};
const setBusy=(b,t)=>{const w=$('#wa');if(!w)return;w.disabled=b;w.textContent=t};
function salah(){return{bn:($('#nm')||{value:''}).value.trim().length<2,ba:($('#al')||{value:''}).value.trim().length<8}}
let busy=false;
async function checkout(){
 if(busy)return;const v=salah(),n=$('#nm'),a=$('#al');
 if(v.bn||v.ba){n.classList.toggle('bad',v.bn);a.classList.toggle('bad',v.ba);err(v.bn?'Nama penerima wajib diisi.':'Alamat lengkap wajib diisi (nama jalan dan kota).');(v.bn?n:a).focus();return}
 const d={nama:n.value.trim(),alamat:a.value.trim(),metode:$('#pm').value,hp:($('#hp')||{}).value||'',items:cart.map(c=>({id:c.id,qty:c.q}))};
 if(!API){const w=window.open(waUrl(waText(lokalSummary(d))),'_blank','noopener');if(!w)err('Pop-up diblokir. Izinkan pop-up lalu tekan lagi.');else oid=newOid();return}   /* mode statis: tanpa pencatatan */
 busy=true;err('');setBusy(true,'Menyimpan pesanan…');
 const w=window.open('about:blank','_blank');if(w)w.opener=null;   /* dibuka langsung saat klik agar tidak diblokir; diarahkan ke WhatsApp HANYA setelah server menyimpan */
 try{
  const c=await siapkan();const tunggu=c.minAt-Date.now();if(tunggu>0)await sleep(tunggu);
  const r=await post('api/pesanan',{id:c.id,token:c.token,...d});let j={};try{j=await r.json()}catch(e){}
  if(!r.ok||!j.ok)throw Object.assign(new Error(j.error||`Pesanan belum tersimpan (kode ${r.status}).`),{status:r.status});
  sukses(j,w)
 }catch(e){
  if(w&&!w.closed)w.close();
  if(e.status===403){ck=null}                       /* sesi/token tidak valid: minta yang baru saat coba lagi (ID lama TIDAK dibuang bila hanya jaringan putus) */
  if(e.status===409)muatStok();
  err(e.status?e.message:'Koneksi bermasalah. Pesanan BELUM tersimpan. Periksa internet lalu tekan Coba lagi.');
  setBusy(false,'Coba lagi')
 }finally{busy=false}}
function sukses(j,w){
 const url=waUrl(waText(j));cart=[];save();ck=null;
 $('#cn').textContent=0;$('#cn2').textContent=0;$('#cn2').style.display='none';$('#ci').innerHTML='';
 $('#cf').innerHTML=`<div class="okbox"><b>✓ Pesanan tersimpan</b><p>ID pesanan: <b>${h(j.id)}</b></p><p class="note">Lanjutkan di WhatsApp agar kami mengonfirmasi stok, ongkir, dan pembayaran.</p><a class="btn full" id="wa2" target="_blank" rel="noopener" href="${h(url)}">Buka WhatsApp</a></div>`;
 if(w&&!w.closed){try{w.location.href=url}catch(e){}}}

/* ===================== Keranjang ===================== */
function renderCart(){const n=cart.reduce((a,c)=>a+c.q,0);$('#cn').textContent=n;$('#cn2').textContent=n;$('#cn2').style.display=n?'grid':'none';
 if(!cart.length){$('#ci').innerHTML='<p style="color:var(--mut);padding:40px 0;text-align:center">Keranjang masih kosong</p>';$('#cf').innerHTML='';return}
 $('#ci').innerHTML=cart.map((c,i)=>{const p=P.find(x=>x[0]==c.id);return `<div class="item row"><div class="row" style="justify-content:flex-start;align-items:flex-start"><div class="th" style="background-image:${bg(p[9],mo(p))}"></div><div><div>${h(p[1])}</div><small style="color:var(--mut)">${rp(p[3])}</small><div class="qty"><button data-d="${i}" data-v="-1">−</button>${c.q}<button data-d="${i}" data-v="1">+</button></div></div></div><div>${rp(p[3]*c.q)}</div></div>`}).join('');
 const tot=cart.reduce((a,c)=>a+c.q*P.find(x=>x[0]==c.id)[3],0);
 $('#cf').innerHTML=`<div class="row" style="margin:20px 0 8px"><span class="lbl" style="margin:0">Total</span><h3 style="font-size:26px">${rp(tot)}</h3></div>${GRATIS?'<div class="mut" style="margin:-4px 0 10px">✓ Sudah termasuk ongkir</div>':''}<div class="nbox" style="margin:0 0 12px">${h(CATATAN)}</div><input id="nm" placeholder="Nama penerima *" autocomplete="name" maxlength="80"><textarea id="al" rows="2" placeholder="Alamat lengkap dan kota *" autocomplete="street-address" maxlength="400"></textarea><input id="hp" name="website" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-9999px;width:1px;height:1px;opacity:0"><div class="lbl" style="margin:18px 0 0">Metode pembayaran</div><select id="pm">${METODE.map(m=>`<option>${h(m)}</option>`).join('')}</select><div class="flow"><div class="lbl" style="margin:14px 0 8px">Alur pembayaran · <span id="oidv">${h(oid)||'menyiapkan…'}</span></div><ol><li>Pesanan disimpan, lalu WhatsApp terbuka dengan ID di atas.</li><li>Admin konfirmasi stok dan ongkir, lalu kirim instruksi bayar lewat chat.</li><li>Bayar dengan kode unik, maksimal 24 jam.</li><li>Setelah dana terverifikasi, pesanan diproses dan resi dikirim via WhatsApp.</li></ol><p class="note">Nomor rekening dan QRIS hanya dikirim lewat chat resmi, tidak dipajang di website.</p></div><div id="tsbox"></div><p class="err" id="werr" role="alert"></p><button class="btn full" id="wa" type="button">Pesan via WhatsApp</button><p class="note" style="margin:10px 0 0;text-align:center">Nama dan alamat hanya dipakai untuk memproses pesanan ini.</p>`;
 $('#nm').oninput=$('#al').oninput=()=>{err('');$('#nm').classList.remove('bad');$('#al').classList.remove('bad')}}
document.addEventListener('click',e=>{const t=e.target.closest('[data-g],[data-c],[data-p],[data-x],[data-d],#add,#cb,[data-cart],#bk,#wa');if(!t)return;
 if('g' in t.dataset)go(t.dataset.g=='home'?'':t.dataset.g);
 else if(t.dataset.c){cat=t.dataset.c;tabs();list()}
 else if(t.dataset.p)go('item-'+t.dataset.p);

 else if('x' in t.dataset)$('#cart').classList.remove('show');
 else if(t.dataset.d){const c=cart[t.dataset.d];c.q+=+t.dataset.v;const mx=stokMax(c.id),ex=qtyIn(c.id)-mx;if(ex>0){c.q-=ex;toast('Stok tersisa '+mx)}if(c.q>99){c.q=99;toast('Maksimal 99 per item')}if(c.q<1)cart.splice(t.dataset.d,1);save();renderCart()}
 else if(t.id=='add'){if(qtyIn(sel[0])>=stokMax(sel[0]))return toast('Stok tersisa '+stokMax(sel[0]));const f=cart.find(c=>c.id==sel[0]);if(f&&f.q>=99)return toast('Maksimal 99 per item');if(!f&&cart.length>=30)return toast('Maksimal 30 jenis produk di keranjang');f?f.q++:cart.push({id:sel[0],q:1});save();renderCart();$('#cart').classList.add('show');siapkan().catch(()=>{})}
 else if(t.id=='cb'||'cart' in t.dataset){renderCart();$('#cart').classList.add('show');siapkan().catch(()=>{})}
 else if(t.id=='wa')checkout()
 else if(t.id=='bk')history.length>1?history.back():go('shop')});
$('#cart').addEventListener('click',e=>{if(e.target.id=='cart')e.target.classList.remove('show')});
$('#q').oninput=list;$('#so').onchange=list;renderCart();route();muatStok();
/* Halaman cerita: gambar pola + avatar pendiri (ganti dengan foto nanti) */
$('#sti').style.backgroundImage=pat('parang');$('#av').style.backgroundImage=pat('kawung');
/* Ganti tema terang/gelap (tersimpan di browser) */
$('#tg').addEventListener('click',()=>{const r=document.documentElement,n=r.dataset.theme=='dark'?'light':'dark';r.dataset.theme=n;try{localStorage.setItem('bk-theme',n)}catch(e){}});
