"use strict";
const $ = id => document.getElementById(id);
const el = (etiket, sinif, metin) => {
  const e = document.createElement(etiket);
  if (sinif) e.className = sinif;
  if (metin !== undefined) e.textContent = metin;
  return e;
};
const konusma = $("konusma"), akis = $("akis"), metin = $("metin");
let belirtec = "", durum = {}, dosyaListesi = [], yanit = null, mesgul = false, sonOlay = 0, dusunuyor = null, sonIslem = null;

async function api(ad, veri) {
  const y = await fetch("/api/" + ad, {
    method: "POST", headers: {"Content-Type": "application/json", "X-Boru": belirtec}, body: JSON.stringify(veri || {})
  });
  const v = await y.json();
  if (!y.ok) throw new Error(v.hata || "Bilinmeyen hata");
  return v;
}

function dene(islev) {
  return async (...a) => {
    try { return await islev(...a); }
    catch (h) { ekle(el("div", "hata", h instanceof TypeError ? "Börü Code'a ulaşılamadı." : h.message)); }
  };
}

function ekle(e) {
  const altta = akis.scrollHeight - akis.scrollTop - akis.clientHeight < 90;
  konusma.querySelector(".bos")?.remove();
  konusma.append(e);
  if (dusunuyor) konusma.append(dusunuyor);
  if (altta || e.classList.contains("kullanici") || e.classList.contains("onay")) akis.scrollTop = akis.scrollHeight;
  return e;
}

function satirIci(hedef, m) {
  const d = /(`[^`]+`)|\*\*(.+?)\*\*|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g;
  let son = 0, e;
  while ((e = d.exec(m))) {
    hedef.append(m.slice(son, e.index));
    if (e[1]) hedef.append(el("code", "", e[1].slice(1, -1)));
    else if (e[2]) hedef.append(el("strong", "", e[2]));
    else {
      const a = el("a", "", e[3]);
      a.href = e[4]; a.title = e[4]; a.target = "_blank"; a.rel = "noopener noreferrer";
      hedef.append(a);
    }
    son = d.lastIndex;
  }
  hedef.append(m.slice(son));
}

function bicimle(kutu, m) {
  kutu.replaceChildren();
  let p = null, liste = null, kod = null;
  for (const s of m.replace(/\n$/, "").split("\n")) {
    if (/^\s*```/.test(s)) {
      if (kod) { kod = null; continue; }
      const k = el("div", "kodKutu"), pre = el("pre");
      kod = el("code");
      const hedef = kod, d = el("button", "", "Kopyala");
      d.type = "button";
      d.onclick = async () => {
        try { await navigator.clipboard.writeText(hedef.textContent); d.textContent = "Kopyalandı"; }
        catch { d.textContent = "Kopyalanamadı"; }
        setTimeout(() => { d.textContent = "Kopyala"; }, 1500);
      };
      pre.append(kod); k.append(pre, d); kutu.append(k);
      p = liste = null;
      continue;
    }
    if (kod) { kod.textContent += (kod.textContent ? "\n" : "") + s; continue; }
    const b = s.match(/^#{1,6}\s+(.*)/), l = s.match(/^\s*([-*]|\d+[.)])\s+(.*)/);
    if (!s.trim()) { p = null; continue; }
    if (b) { const h = el("h3"); satirIci(h, b[1]); kutu.append(h); p = liste = null; continue; }
    if (l) {
      const tur = /\d/.test(l[1]) ? "OL" : "UL";
      if (!liste || liste.tagName !== tur) {
        liste = el(tur);
        if (tur === "OL") liste.start = parseInt(l[1], 10);
        kutu.append(liste);
      }
      const li = el("li"); satirIci(li, l[2]); liste.append(li); p = null;
      continue;
    }
    liste = null;
    if (p) p.append(document.createElement("br"));
    else { p = el("p"); kutu.append(p); }
    satirIci(p, s);
  }
}

function bosEkran() {
  const k = el("div", "bos"), g = el("img");
  g.src = "/logo.svg"; g.alt = ""; g.width = g.height = 44;
  const [baslik, yazi, dugme, islev] = !durum.hazir
    ? ["Yapay zekâ seçilmedi", "Groq ve Gemini'nin ücretsiz katmanı var. Anahtarın bu bilgisayarda kalır.", "Yapay zekâ seç", ayarAc]
    : durum.ev ? ["Proje açık değil", "Börü Code sadece açtığın klasördeki dosyaları düzenler.", "Klasör aç…", () => klasorGoster()]
      : [durum.ad, durum.proje];
  k.append(g, el("b", "", baslik), el("p", durum.hazir && !durum.ev ? "kod" : "", yazi));
  if (dugme) { const d = el("button", "", dugme); d.onclick = islev; k.append(d); }
  konusma.replaceChildren(k);
}

function onayKarti(o) {
  const k = el("div", "onay"), s = el("div", "secim"), f = el("form"), g = el("input");
  k.id = "onay-" + o.id;
  k.append(el("b", "", o.soru));
  const yolla = c => dene(async () => {
    k.querySelectorAll("button,input").forEach(x => { x.disabled = true; });
    try { await api("cevap", {id: o.id, cevap: c}); }
    catch (h) { k.querySelectorAll("button,input").forEach(x => { x.disabled = false; }); throw h; }
  })();
  if (o.soru.startsWith("Dikkat")) k.classList.add("riskli");
  [["Evet", "evet"], ...(o.hep ? [["Evet, " + o.hep, "hep"]] : []), ["Hayır", "hayir"]].forEach(([ad, c], i) => {
    const d = el("button");
    d.type = "button"; d.append(el("i", "", i + 1), el("span", "", ad));
    d.onclick = () => yolla(c);
    s.append(d);
  });
  g.placeholder = "Ya da ne yapmasını istediğini yaz"; g.setAttribute("aria-label", g.placeholder);
  f.append(g, el("button", "", "Yolla"));
  f.onsubmit = x => { x.preventDefault(); if (g.value.trim()) yolla(g.value.trim()); };
  k.append(s, f);
  return k;
}

const isle = {
  temizle() { yanit = null; sonOlayTemiz(); },
  kullanici(o) { yanit = null; ekle(el("div", "kullanici", o.metin)); mesgulYap(true); },
  metin(o) {
    if (!yanit) { yanit = {kutu: ekle(el("div", "yanit")), m: ""}; }
    const altta = akis.scrollHeight - akis.scrollTop - akis.clientHeight < 90;
    yanit.m += o.metin;
    bicimle(yanit.kutu, yanit.m);
    if (altta) akis.scrollTop = akis.scrollHeight;
  },
  dusunuyor(o) {
    dusunuyor?.remove(); dusunuyor = null;
    if (o.acik) {
      sonIslem?.classList.remove("bekliyor");
      dusunuyor = el("div"); dusunuyor.id = "calisiyor";
      dusunuyor.append(el("i"), el("span", "", "Düşünüyor"));
      ekle(dusunuyor);
    } else yanit = null;
  },
  islem(o) {
    const k = el("div", "islem bekliyor"), d = el("div");
    sonIslem?.classList.remove("bekliyor");
    d.append(el("b", "", o.ad), el("span", "kod", o.hedef)); k.append(d);
    sonIslem = ekle(k);
  },
  fark(o) {
    const k = el("div", "fark"), s = el("div", "satirlar kod");
    const say = c => o.satirlar.filter(x => x[0] === c).length;
    k.append(el("div", "bas", `${say("+")} satır eklendi, ${say("-")} satır silindi`));
    let eski = 0, yeni = 0, ilk = true;
    for (const x of o.satirlar) {
      const b = x.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)/);
      if (b) {
        eski = +b[1]; yeni = +b[2];
        if (!ilk) s.append(el("div", "ara2", "⋯"));
        ilk = false;
        continue;
      }
      const im = x[0] || " ", d = el("div", {"+": "e", "-": "c"}[im] || "");
      d.append(el("span", "no", im === "-" ? eski++ : yeni++), el("span", "im", im + " "), x.slice(1));
      if (im === " ") eski++;
      s.append(d);
    }
    if (o.kalan) s.append(el("div", "ara2", `${o.kalan} satır daha var`));
    s.tabIndex = 0;
    k.append(s); ekle(k);
  },
  sonuc(o) {
    const k = el("details", "cikti" + (o.hata ? " kotu" : "")), s = o.metin.split("\n");
    const ilk = s[0].replace(/^exit code 0$/, "Başarılı").replace(/^exit code (\S+)$/, "Hata kodu $1");
    k.open = o.hata || s.length <= 8;
    if (sonIslem) { sonIslem.classList.remove("bekliyor"); sonIslem.classList.toggle("kotu", o.hata); }
    k.append(el("summary", "", ilk));
    if (s.length > 1) k.append(el("pre", "", s.slice(1).join("\n")));
    ekle(k);
  },
  onay(o) { ekle(onayKarti(o)); if (document.hidden) document.title = "Onay bekliyor · Börü Code"; },
  cevap(o) {
    const k = $("onay-" + o.id);
    if (!k) return;
    k.className = "onay bitti";
    if (!["evet", "hep"].includes(o.cevap)) sonIslem?.classList.add("yapilmadi");
    k.textContent = {evet: "Onayladın", hep: "Onayladın, bir daha sorulmayacak", hayir: "Reddettin", iptal: "Vazgeçildi"}[o.cevap] || "Reddettin: " + o.cevap;
  },
  bilgi(o) { ekle(el("div", "bilgi", o.metin)); },
  uyari(o) { ekle(el("div", "uyari", o.metin)); },
  hata(o) { ekle(el("div", "hata", o.metin)); },
  bitti() { yanit = null; sonIslem?.classList.remove("bekliyor"); mesgulYap(false); yenile(); }
};

function sonOlayTemiz() { dusunuyor = null; konusma.replaceChildren(); mesgulYap(false); yenile(); }

function mesgulYap(m) {
  mesgul = m;
  $("dur").hidden = !m; $("gonder").hidden = m;
  for (const id of ["yeni", "devam", "geriAl", "farkGor", "ogret", "klasorAc", "ayarAc", "model"]) $(id).disabled = m;
  document.querySelectorAll("#projeler button").forEach(x => { x.disabled = m; });
}

async function yenile() {
  try { durum = await api("durum"); } catch { return; }
  document.title = durum.ad + " · Börü Code";
  $("projeAdi").textContent = durum.ad; $("projeAdi").title = durum.proje;
  $("model").textContent = durum.hazir ? `${durum.saglayici} · ${durum.model}` : "Yapay zekâ seç";
  $("model").title = durum.model;
  $("sayac").textContent = durum.istek ? `${durum.istek} istek · ${durum.token.toLocaleString("tr")} token` : "";
  $("ogret").checked = durum.ogret;
  $("devam").hidden = !durum.kayitli;
  $("geriAl").hidden = $("farkGor").hidden = !durum.degisiklik;
  $("mod").replaceChildren(...Object.entries({
    plan: "Plan: sadece oku", sor: "Her şeyi sor", duzenle: "Düzenle, komutları sor", oto: "Otomatik"
  }).map(([k, ad]) => { const o = el("option", "", ad); o.value = k; o.title = durum.modlar[k]; return o; }));
  $("mod").value = durum.mod;
  $("projeler").replaceChildren(...durum.projeler.map(p => {
    const d = el("button", p === durum.proje ? "secili" : "", p.split(/[\\/]/).filter(Boolean).pop() || p);
    d.title = p; d.disabled = mesgul;
    d.onclick = dene(() => projeAc(p));
    return d;
  }));
  if (!konusma.children.length || konusma.querySelector(".bos")) bosEkran();
  try { dosyaListesi = (await api("dosyalar")).dosyalar; } catch { dosyaListesi = []; }
  dosyaCiz();
}

function dosyaCiz() {
  const a = $("dosyaAra").value.toLocaleLowerCase("tr"), b = dosyaListesi.filter(d => d.toLocaleLowerCase("tr").includes(a));
  $("dosyalar").replaceChildren(...b.slice(0, 300).map(d => {
    const x = el("button", "", d);
    x.title = d + " dosyasını isteğe ekle";
    x.onclick = () => { metin.value = metin.value.replace(/\s*$/, m => m || (metin.value ? " " : "")) + "@" + d + " "; boyutla(); metin.focus(); };
    return x;
  }));
  if (!b.length) $("dosyalar").append(el("p", "", dosyaListesi.length ? "Eşleşen dosya yok." : "Bu klasörde dosya yok."));
}

async function projeAc(yol) { await api("proje", {yol}); $("yan").classList.remove("acik"); }

function boyutla() { metin.style.height = "auto"; metin.style.height = metin.scrollHeight + "px"; }

let oneriler = [], oneriNo = 0;
function oneriGuncelle() {
  const once = metin.value.slice(0, metin.selectionStart), e = once.match(/(?:^|\s)@([^\s@]*)$/);
  oneriler = e ? dosyaListesi.filter(d => d.toLowerCase().includes(e[1].toLowerCase()) && d !== e[1]).slice(0, 8) : [];
  oneriNo = 0; oneriCiz();
}
function oneriCiz() {
  $("oneri").hidden = !oneriler.length;
  $("oneri").replaceChildren(...oneriler.map((d, i) => {
    const b = el("button", i === oneriNo ? "secili" : "", d);
    b.type = "button"; b.onmousedown = x => { x.preventDefault(); oneriSec(i); };
    return b;
  }));
}
function oneriSec(i) {
  const n = metin.selectionStart, once = metin.value.slice(0, n).replace(/@[^\s@]*$/, () => "@" + oneriler[i] + " ");
  metin.value = once + metin.value.slice(n);
  metin.setSelectionRange(once.length, once.length);
  oneriler = []; oneriCiz(); boyutla();
}

const gonder = dene(async () => {
  const m = metin.value.trim();
  if (!m || mesgul) return;
  if (!durum.hazir) return ayarAc();
  metin.value = ""; boyutla(); oneriler = []; oneriCiz(); mesgulYap(true);
  try { await api("istek", {metin: m}); }
  catch (h) { metin.value = m; boyutla(); mesgulYap(false); throw h; }
});

metin.oninput = () => { boyutla(); oneriGuncelle(); };
metin.onblur = () => { oneriler = []; oneriCiz(); };
metin.onkeydown = e => {
  if (e.isComposing) return;
  if (oneriler.length) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault(); oneriNo = (oneriNo + (e.key === "ArrowDown" ? 1 : oneriler.length - 1)) % oneriler.length; return oneriCiz();
    }
    if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); return oneriSec(oneriNo); }
    if (e.key === "Escape") { oneriler = []; return oneriCiz(); }
  }
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); gonder(); }
};
$("yazma").onsubmit = e => { e.preventDefault(); gonder(); };
$("dur").onclick = dene(() => api("dur"));
$("yeni").onclick = dene(() => api("yeni"));
$("devam").onclick = dene(() => api("devam"));
$("farkGor").onclick = dene(async () => { await api("fark"); akis.scrollTop = akis.scrollHeight; });
$("mod").onchange = dene(async () => { await api("mod", {mod: $("mod").value}); });
$("ogret").onchange = dene(() => api("ogret", {acik: $("ogret").checked}));
$("tema").value = document.documentElement.dataset.tema;
$("tema").onchange = dene(async () => {
  document.documentElement.dataset.tema = $("tema").value;
  await api("tema", {tema: $("tema").value});
});
$("dosyaAra").oninput = dosyaCiz;
$("menu").onclick = e => { e.stopPropagation(); $("yan").classList.toggle("acik"); };
document.querySelector("main").addEventListener("click", () => $("yan").classList.remove("acik"));
document.querySelectorAll("dialog .kapat").forEach(d => { d.onclick = () => d.closest("dialog").close(); });
document.addEventListener("visibilitychange", () => { if (!document.hidden && durum.ad) document.title = durum.ad + " · Börü Code"; });

$("geriAl").onclick = dene(async () => {
  const g = await api("geri");
  if (g.yok) return yenile();
  $("soruBaslik").textContent = "Son istekteki değişiklikler geri alınsın mı?";
  const l = el("ul");
  for (const d of g.dosyalar) l.append(el("li", "", d.ad + (d.silinir ? " (silinecek, bu istekte oluşturulmuştu)" : " (eski hâline dönecek)")));
  $("soruIcerik").replaceChildren(el("p", "bilgi", "İstek: " + g.istek), l);
  if (g.elle.length) $("soruIcerik").append(el("p", "uyari", "Bu dosyalar sonradan değişmiş, o değişiklikler de gider: " + g.elle.join(", ")));
  $("soruEvet").onclick = dene(async () => { $("soru").close(); await api("geri", {onay: true}); await yenile(); });
  $("soru").showModal();
});

let secenekler = null, secili = null;
const ayarAc = dene(async () => {
  secenekler = await api("saglayicilar");
  $("ayarHata").textContent = "";
  $("saglayicilar").replaceChildren(...secenekler.gruplar.map(([tur, ad]) => {
    const g = el("div", "grup"), k = el("div");
    for (const s of secenekler.liste.filter(x => x.tur === tur)) {
      const d = el("button", "", s.ad);
      d.type = "button"; d.dataset.id = s.id; d.onclick = () => saglayiciSec(s.id);
      k.append(d);
    }
    g.append(el("h2", "", ad), k);
    return g;
  }));
  saglayiciSec(secenekler.secili || "groq");
  $("ayar").showModal();
});
function saglayiciSec(id) {
  secili = secenekler.liste.find(s => s.id === id);
  document.querySelectorAll("#saglayicilar button").forEach(b => {
    b.classList.toggle("secili", b.dataset.id === id); b.setAttribute("aria-pressed", b.dataset.id === id);
  });
  $("adresAlan").hidden = !secili.adres_degisir; $("adres").value = secili.adres;
  $("anahtarAlan").hidden = !secili.anahtarli; $("anahtar").value = "";
  $("anahtar").placeholder = secili.kayitli ? "Kayıtlı. Değiştirmek için yenisini yapıştır" : "Anahtarını buraya yapıştır";
  $("anahtarAl").hidden = !secili.al; if (secili.al) $("anahtarAl").href = secili.al;
  $("modelAdi").value = secili.model; $("baglam").value = secili.baglam; $("cikti").value = secili.cikti;
  $("modelListe").replaceChildren(); $("modelSecenek").replaceChildren(); $("ayarHata").textContent = "";
}
const ayarVeri = () => ({saglayici: secili.id, adres: $("adres").value, anahtar: $("anahtar").value});
$("modelGetir").onclick = async () => {
  const d = $("modelGetir"), id = secili.id;
  d.disabled = true; d.textContent = "Getiriliyor…"; $("ayarHata").textContent = "";
  try {
    const m = (await api("modeller", ayarVeri())).modeller;
    if (secili.id !== id) return;
    if (!m.length) throw new Error("Model bulunamadı. Yerel programlarda önce bir model indirmen gerekir.");
    $("modelListe").replaceChildren(...m.map(x => { const o = el("option"); o.value = x; return o; }));
    $("modelSecenek").replaceChildren(...m.slice(0, 60).map(x => {
      const b = el("button", x === $("modelAdi").value ? "secili" : "", x);
      b.type = "button";
      b.onclick = () => { $("modelAdi").value = x; $("modelSecenek").querySelectorAll("button").forEach(y => y.classList.toggle("secili", y === b)); };
      return b;
    }));
  } catch (h) { if (secili.id === id) $("ayarHata").textContent = h.message; }
  finally { d.disabled = false; d.textContent = "Modelleri getir"; }
};
const ayarKaydet = async () => {
  try {
    await api("ayar", {...ayarVeri(), model: $("modelAdi").value, baglam: $("baglam").value, cikti: $("cikti").value});
    $("anahtar").value = ""; $("ayar").close(); await yenile(); metin.focus();
  } catch (h) { $("ayarHata").textContent = h.message; }
};
$("ayarKaydet").onclick = ayarKaydet;
$("ayarForm").onkeydown = e => { if (e.key === "Enter" && e.target.tagName === "INPUT") { e.preventDefault(); ayarKaydet(); } };
$("ayarAc").onclick = $("model").onclick = ayarAc;

let klasor = null;
async function klasorGoster(yol) {
  try {
    klasor = await api("klasorler", {yol});
    $("klasorHata").textContent = "";
    $("yol").value = klasor.yol;
    const satir = (ad, hedef) => { const b = el("button", "", ad); b.onclick = () => klasorGoster(hedef); return b; };
    const birlestir = a => klasor.yol.endsWith(klasor.ayrac) ? klasor.yol + a : klasor.yol + klasor.ayrac + a;
    $("suruculer").replaceChildren(satir("Ana klasörüm", klasor.ev), ...klasor.suruculer.map(s => satir(s, s)));
    $("altKlasorler").replaceChildren(...(klasor.ust ? [satir("↑ Üst klasör", klasor.ust)] : []), ...klasor.alt.map(a => satir(a, birlestir(a))));
    $("altKlasorler").scrollTop = 0;
  } catch (h) { $("klasorHata").textContent = h.message; }
  if (!$("klasor").open) $("klasor").showModal();
}
$("klasorAc").onclick = () => klasorGoster();
$("yolGit").onclick = () => klasorGoster($("yol").value);
$("yol").onkeydown = e => { if (e.key === "Enter") klasorGoster($("yol").value); };
$("klasorSec").onclick = async () => {
  try { await projeAc($("yol").value); $("klasor").close(); }
  catch (h) { $("klasorHata").textContent = h.message; }
};

document.addEventListener("keydown", e => {
  if (document.querySelector("dialog[open]")) return;
  if (e.key === "Escape" && mesgul && !oneriler.length) { $("dur").click(); return; }
  const k = konusma.querySelector(".onay:not(.bitti)"), yazi = document.activeElement;
  if (!k || e.repeat || e.ctrlKey || e.altKey || e.metaKey || (/^(INPUT|TEXTAREA)$/.test(yazi.tagName) && yazi.value)) return;
  const d = /^[123]$/.test(e.key) && k.querySelectorAll(".secim button")[e.key - 1];
  if (d && !d.disabled) { e.preventDefault(); d.click(); }
});

async function dinle() {
  let kopma = 0;
  while (true) {
    try {
      const y = await fetch("/api/olay?son=" + sonOlay, {headers: {"X-Boru": belirtec}});
      if (!y.ok) throw new Error();
      const oku = y.body.getReader(), coz = new TextDecoder();
      let t = "";
      while (true) {
        const {done, value} = await oku.read();
        if (done) break;
        kopma = 0; $("koptu").hidden = true;
        t += coz.decode(value, {stream: true});
        const s = t.split("\n"); t = s.pop();
        for (const x of s) {
          const p = JSON.parse(x);
          for (const o of p.olaylar) isle[o.tur]?.(o);
          sonOlay = p.son;
        }
      }
    } catch { /* yeniden denenir */ }
    if (++kopma > 2) $("koptu").hidden = false;
    await new Promise(r => setTimeout(r, 1000));
  }
}

(async () => {
  const kod = location.hash.slice(1);
  if (kod) {
    history.replaceState(null, "", "/");
    try { belirtec = (await api("giris", {kod})).belirtec; sessionStorage.setItem("boru", belirtec); } catch { /* eski oturum denenir */ }
  }
  belirtec = belirtec || sessionStorage.getItem("boru") || "";
  mesgulYap(false);
  await yenile();
  if (durum.mesgul) mesgulYap(true);
  dinle();
  if (durum.surum && !durum.hazir) ayarAc();
  metin.focus();
})();
