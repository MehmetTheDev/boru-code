import contextlib
import hmac
import json
import os
import queue
import secrets
import shutil
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import SURUM
from . import araclar as A
from .ajan import Ajan
from .arayuz import _Akis, temizle
from .ayar import GRUPLAR, MODLAR, SAGLAYICILAR, TEMALAR
from .saglayici import ApiHatasi, modeller
from .yedek import Yedek

WEB = Path(__file__).parent / "web"
TURLER = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
SAKLA = 4000


class Mesgul(Exception):
    pass


class _WebAkis(_Akis):
    def __init__(self, ui, dur):
        super().__init__(ui)
        self.durduran = dur

    def basla(self):
        self.ui.olay("dusunuyor", acik=True)

    def __call__(self, parca, dusunce):
        if self.durduran.is_set():
            raise KeyboardInterrupt
        super().__call__(parca, dusunce)

    def _satir(self, s):
        s = self._suz(s)
        if s is not None:
            self.ui.olay("metin", metin=s + "\n")

    def bitir(self):
        if not self.durduran.is_set():
            super().bitir()
        self.ui.olay("dusunuyor", acik=False)


class WebArayuz:
    etkilesimli = True

    def __init__(self):
        self.kosul = threading.Condition()
        self.olaylar = []
        self.ilk = 0
        self.dur = threading.Event()
        self.soru = None
        self.yerel = threading.local()

    def olay(self, tur, **veri):
        with self.kosul:
            self.olaylar.append(dict(veri, tur=tur))
            if len(self.olaylar) > SAKLA:
                self.ilk += SAKLA // 4
                del self.olaylar[:SAKLA // 4]
            self.kosul.notify_all()

    def al(self, son, sure):
        with self.kosul:
            if son >= self.ilk + len(self.olaylar):
                self.kosul.wait(sure)
            son = max(son, self.ilk)
            yeni = self.olaylar[son - self.ilk:]
            return son + len(yeni), yeni

    def temizle(self):
        self.olay("temizle")
        with self.kosul:
            self.ilk += len(self.olaylar) - 1
            del self.olaylar[:-1]

    def bilgi(self, m):
        self.olay("bilgi", metin=temizle(m))

    def uyar(self, m):
        self.olay("uyari", metin=temizle(m))

    def hata(self, m):
        self.olay("hata", metin=temizle(m))

    def islem(self, ad, hedef):
        self.olay("islem", ad=ad, hedef=temizle(str(hedef)))

    def sonuc(self, m, hata=False):
        self.olay("sonuc", metin=A.kisalt(temizle(m), 20000), hata=hata)

    def fark(self, eski, yeni, ad):
        import difflib
        s = [temizle(x)[:500] for x in list(difflib.unified_diff(eski.splitlines(), yeni.splitlines(), lineterm="", n=3))[2:]]
        self.olay("fark", dosya=temizle(ad), satirlar=s[:1500], kalan=max(0, len(s) - 1500))

    def bekle(self, neden, saniye):
        if getattr(self.yerel, "dur", self.dur).is_set():
            raise KeyboardInterrupt
        if neden:
            self.bilgi(f"{neden}, {max(1, round(saniye))} sn bekleyip tekrar deneyeceğim")

    def akis(self):
        @contextlib.contextmanager
        def yonet():
            a = _WebAkis(self, self.dur)
            a.basla()
            try:
                yield a
            finally:
                a.bitir()
        return yonet()

    def surdur(self, islev):
        kutu, dur = queue.Queue(), self.dur

        def is_yap():
            self.yerel.dur = dur
            try:
                kutu.put((True, islev()))
            except BaseException as h:
                kutu.put((False, h))
        threading.Thread(target=is_yap, daemon=True).start()
        while True:
            if self.dur.is_set():
                raise KeyboardInterrupt
            try:
                tamam, deger = kutu.get(timeout=0.2)
            except queue.Empty:
                continue
            if tamam:
                return deger
            raise deger

    def _sor(self, soru, hep):
        kimlik = secrets.token_hex(8)
        kutu = queue.Queue()
        self.soru = (kimlik, kutu)
        self.olay("onay", id=kimlik, soru=soru, hep=hep)
        try:
            while True:
                if self.dur.is_set():
                    raise KeyboardInterrupt
                try:
                    cevap = kutu.get(timeout=0.2)
                    break
                except queue.Empty:
                    continue
        except BaseException:
            self.olay("cevap", id=kimlik, cevap="iptal")
            raise
        finally:
            self.soru = None
        if cevap == "hep" and not hep:
            cevap = "evet"
        self.olay("cevap", id=kimlik, cevap=cevap)
        return cevap

    def onay(self, soru, hep):
        return self._sor(soru, hep)

    def evet_mi(self, soru):
        return self._sor(soru, "") == "evet"

    def cevapla(self, kimlik, cevap):
        s = self.soru
        if s and s[0] == kimlik and isinstance(cevap, str) and cevap.strip():
            s[1].put(cevap.strip()[:4000])
            return True
        return False


class Oturum:
    def __init__(self, ayar, kok, model=None, mod=None):
        self.ayar = ayar
        self.ui = WebArayuz()
        self.kilit = threading.Lock()
        self.model = model
        self.mod = mod or ayar.veri["mod"]
        self.bekleyen = ""
        self.proje_ac(kok)

    def proje_ac(self, kok):
        self.kok = Path(kok).resolve()
        self.yedek = Yedek(self.kok)
        self.ajan = None
        self.bekleyen = ""
        self.ajan_kur()
        if self.kok not in (Path.home(), Path(self.kok.anchor)):
            eski = [p for p in self.ayar.veri["projeler"] if isinstance(p, str) and p != str(self.kok)]
            self.ayar.veri["projeler"] = [str(self.kok)] + eski[:7]
            self.ayar.kaydet()

    def ajan_kur(self):
        k = self.ayar.veri["saglayici"]
        if not k or not (self.model or self.ayar.hazir_mi(k)):
            return
        s = self.ayar.saglayici(k)
        if s.get("env") and not s.get("anahtar") and k != "ozel":
            return
        if self.model:
            s["model"] = self.model
        if self.ajan:
            self.ajan.saglayici_sec(s)
        else:
            self.ajan = Ajan(self.kok, s, self.yedek, self.ui, self.mod, self.ayar.veri["ogret"])
            self.ajan.araclar.dur = self.ui.dur

    @contextlib.contextmanager
    def tek(self):
        if not self.kilit.acquire(blocking=False):
            raise Mesgul
        try:
            yield
        finally:
            self.kilit.release()

    def durum(self):
        a = self.ajan
        ev = self.kok == Path.home() or self.kok == Path(self.kok.anchor)
        return {
            "surum": SURUM, "proje": str(self.kok), "ad": self.kok.name or str(self.kok), "ev": ev,
            "projeler": [p for p in self.ayar.veri["projeler"] if isinstance(p, str)],
            "hazir": bool(a), "saglayici": a.s["ad"] if a else "", "model": a.s["model"] if a else "",
            "mod": a.mod if a else self.mod, "modlar": MODLAR, "ogret": self.ayar.veri["ogret"],
            "mesgul": self.kilit.locked(), "kayitli": bool(a and not a.mesajlar and a.oturum_yolu().is_file()),
            "istek": a.istek_sayisi if a else 0, "token": a.giren + a.cikan if a else 0,
            "degisiklik": bool(self.yedek.turlar()),
        }

    def basla(self, metin):
        if not self.ajan:
            raise ValueError("Önce ayarlardan bir yapay zekâ seç.")
        if not self.kilit.acquire(blocking=False):
            raise Mesgul
        self.ui.dur = self.ajan.araclar.dur = threading.Event()
        self.ui.olay("kullanici", metin=metin)
        threading.Thread(target=self._calis, args=(metin,), daemon=True).start()

    def _calis(self, metin):
        metin, self.bekleyen = self.bekleyen + metin, ""
        try:
            self.ajan.calistir(metin)
        except KeyboardInterrupt:
            self.ui.uyar("Durduruldu.")
        except ApiHatasi as h:
            self.ui.hata(str(h))
        except Exception as h:
            self.ui.hata(f"Beklenmeyen hata: {type(h).__name__}: {h}")
        finally:
            self.mod = self.ajan.mod
            self.kilit.release()
            self.ui.olay("bitti")

    def gecmisi_goster(self):
        etiket = {"read_file": "Oku", "search": "Ara", "list_files": "Listele", "edit_file": "Düzenle",
                  "write_file": "Yaz", "run": "Çalıştır"}
        for m in self.ajan.mesajlar:
            if m["role"] == "user":
                self.ui.olay("kullanici", metin=A.kisalt(m["content"], 2000))
            elif m["role"] == "assistant":
                if m.get("content", "").strip():
                    self.ui.olay("metin", metin=temizle(m["content"]) + "\n")
                    self.ui.olay("dusunuyor", acik=False)
                for c in m.get("tool_calls") or []:
                    try:
                        arg = json.loads(c["function"]["arguments"] or "{}")
                    except ValueError:
                        arg = {}
                    hedef = next((arg[k] for k in ("path", "command", "pattern", "glob") if arg.get(k)), "")
                    self.ui.islem(etiket.get(c["function"]["name"], c["function"]["name"]), str(hedef)[:300])
        self.ui.olay("bitti")

    def saglayicilar(self):
        liste = []
        for k, s in SAGLAYICILAR.items():
            b = self.ayar.saglayici(k)
            liste.append({"id": k, "ad": s["ad"], "tur": s["tur"], "adres": b["adres"], "model": b["model"],
                          "anahtarli": bool(s.get("env")), "kayitli": bool(b.get("anahtar")),
                          "adres_degisir": k == "ozel" or s["tur"] == "yerel", "al": s.get("anahtar_adresi", ""),
                          "baglam": b["baglam"], "cikti": b["cikti"]})
        return {"gruplar": GRUPLAR, "liste": liste, "secili": self.ayar.veri["saglayici"]}

    def _taslak(self, v):
        k = v.get("saglayici")
        if k not in SAGLAYICILAR:
            raise ValueError("Bilinmeyen sağlayıcı.")
        alan = {}
        anahtar, adres = str(v.get("anahtar") or "").strip(), str(v.get("adres") or "").strip()
        if anahtar:
            if not anahtar.isascii() or any(c.isspace() for c in anahtar):
                raise ValueError("Anahtarda boşluk ya da Türkçe harf var, yeniden kopyala.")
            alan["anahtar"] = anahtar
        if adres and (k == "ozel" or SAGLAYICILAR[k]["tur"] == "yerel"):
            if not adres.startswith(("http://", "https://")):
                raise ValueError("Adres http:// ya da https:// ile başlamalı.")
            alan["adres"] = adres
        s = self.ayar.saglayici(k)
        s.update(alan)
        if not s["adres"]:
            raise ValueError("Adres gerekli.")
        if s.get("env") and not s.get("anahtar") and k != "ozel":
            raise ValueError("API anahtarı gerekli.")
        return k, s, alan

    def modelleri_al(self, v):
        _, s, _ = self._taslak(v)
        liste = modeller(s)
        if s["kimlik"] == "openrouter":
            liste.sort(key=lambda m: not (m.endswith(":free") or m == "openrouter/free"))
        return {"modeller": liste, "secili": s["model"]}

    def ayar_kaydet(self, v):
        k, _, alan = self._taslak(v)
        model = str(v.get("model") or "").strip()
        if not model:
            raise ValueError("Bir model seç.")
        for ad in ("baglam", "cikti"):
            if v.get(ad):
                n = int(v[ad])
                if not 500 <= n <= 2_000_000:
                    raise ValueError("Token sınırı 500 ile 2.000.000 arasında olmalı.")
                alan[ad] = n
        self.model = None
        self.ayar.degistir(k, model=model, **alan)
        self.ayar.veri["saglayici"] = k
        self.ayar.kaydet()
        self.ajan_kur()

    def klasorler(self, yol):
        y = Path(yol).expanduser().resolve() if yol else self.kok
        if not y.is_dir():
            raise ValueError("Klasör bulunamadı.")
        alt = []
        with os.scandir(y) as liste:
            for g in liste:
                with contextlib.suppress(OSError):
                    if g.is_dir() and not g.name.startswith((".", "$")):
                        alt.append(g.name)
        suruculer = [f"{h}:\\" for h in "CDEFGHIJ" if os.path.exists(f"{h}:\\")] if os.name == "nt" else []
        return {"yol": str(y), "ust": str(y.parent) if y.parent != y else "", "alt": sorted(alt, key=str.lower)[:500],
                "ayrac": os.sep, "suruculer": suruculer, "ev": str(Path.home())}

    def dosyalar(self):
        liste = []
        if self.kok not in (Path.home(), Path(self.kok.anchor)):
            for y in A.Araclar(self.kok, None).gez():
                if not A.gizli_mi(y):
                    liste.append(y.relative_to(self.kok).as_posix())
                if len(liste) >= 1500:
                    break
        return {"dosyalar": liste}

    def geri(self, onay):
        tur, kayit = self.yedek.son()
        if not tur:
            return {"yok": True}
        if not onay:
            return {"istek": kayit["istek"], "elle": self.yedek.elle_degisen(kayit),
                    "dosyalar": [{"ad": ad, "silinir": not d["kopya"]} for ad, d in kayit["dosyalar"].items()]}
        self.yedek.geri_al(tur, kayit)
        self.bekleyen += "[The user undid your last file changes. Read files again before editing.]\n"
        self.ui.bilgi("Son istekteki dosya değişiklikleri geri alındı.")
        return {}

    def fark(self):
        tur, kayit = self.yedek.son()
        if not tur:
            self.ui.bilgi("Henüz bir değişiklik yok.")
            return
        for ad, d in kayit["dosyalar"].items():
            eski = A.coz((tur / d["kopya"]).read_bytes())[0] if d["kopya"] else ""
            y = self.kok / ad
            self.ui.islem("Son değişiklik", ad)
            self.ui.fark(eski, A.coz(y.read_bytes())[0] if y.is_file() else "", ad)

    def yap(self, ad, v):
        if ad == "durum":
            return self.durum()
        if ad == "istek":
            metin = v.get("metin")
            if not isinstance(metin, str) or not metin.strip():
                raise ValueError("Boş istek.")
            self.basla(metin.strip())
            return {}
        if ad == "cevap":
            return {"tamam": self.ui.cevapla(v.get("id"), v.get("cevap"))}
        if ad == "dur":
            if self.kilit.locked():
                self.ui.dur.set()
            return {}
        if ad == "saglayicilar":
            return self.saglayicilar()
        if ad == "modeller":
            return self.modelleri_al(v)
        if ad == "klasorler":
            return self.klasorler(v.get("yol"))
        if ad == "dosyalar":
            return self.dosyalar()
        if ad == "tema":
            if v.get("tema") not in TEMALAR:
                raise ValueError("Bilinmeyen tema.")
            self.ayar.veri["tema"] = v["tema"]
            self.ayar.kaydet()
            return {}
        if ad == "mod":
            if v.get("mod") not in MODLAR:
                raise ValueError("Bilinmeyen mod.")
            self.mod = self.ayar.veri["mod"] = v["mod"]
            self.ayar.kaydet()
            if self.ajan:
                self.ajan.mod = self.mod
            return self.durum()
        with self.tek():
            if ad == "ayar":
                self.ayar_kaydet(v)
            elif ad == "ogret":
                self.ayar.veri["ogret"] = bool(v.get("acik"))
                self.ayar.kaydet()
                if self.ajan:
                    self.ajan.ogret = self.ayar.veri["ogret"]
            elif ad == "yeni":
                if self.ajan:
                    self.ajan.mesajlar = []
                self.ui.temizle()
            elif ad == "devam":
                if self.ajan and self.ajan.yukle():
                    self.ui.temizle()
                    self.gecmisi_goster()
            elif ad == "proje":
                y = Path(str(v.get("yol") or "")).expanduser()
                if not v.get("yol") or not y.is_dir():
                    raise ValueError("Klasör bulunamadı.")
                self.proje_ac(y)
                self.ui.temizle()
            elif ad == "geri":
                return self.geri(v.get("onay") is True)
            elif ad == "fark":
                self.fark()
            else:
                raise KeyError(ad)
        return self.durum()


class Sunucu(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, oturum):
        self.oturum = oturum
        self.kod = secrets.token_urlsafe(24)
        self.belirtec = secrets.token_urlsafe(32)
        self.kod_kilidi = threading.Lock()
        self.bagli = 0
        self.son_gorulen = None
        super().__init__(("127.0.0.1", 0), Isleyici)
        self.adres = f"http://127.0.0.1:{self.server_port}"

    def handle_error(self, request, client_address):
        pass

    def giris(self, kod):
        with self.kod_kilidi:
            if self.kod and isinstance(kod, str) and hmac.compare_digest(kod.encode(), self.kod.encode()):
                self.kod = ""
                return self.belirtec
        return None

    def bos_mu(self, sure):
        return (self.son_gorulen is not None and not self.bagli and not self.oturum.kilit.locked()
                and time.monotonic() - self.son_gorulen > sure)


class Isleyici(BaseHTTPRequestHandler):
    server_version = "Boru"
    sys_version = ""

    def log_message(self, *a):
        pass

    def _basla(self, kod, tur):
        self.send_response(kod)
        for k, v in (("Content-Type", tur + "; charset=utf-8"), ("Cache-Control", "no-store"),
                     ("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer")):
            self.send_header(k, v)

    def _yolla(self, kod, veri, tur="application/json"):
        govde = veri if isinstance(veri, bytes) else json.dumps(veri, ensure_ascii=False).encode()
        self._basla(kod, tur)
        self.send_header("Content-Length", str(len(govde)))
        self.end_headers()
        self.wfile.write(govde)

    def _guvenli(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return False
        return self.headers.get("Origin") in (None, self.server.adres)

    def _yetkili(self):
        return hmac.compare_digest((self.headers.get("X-Boru") or "").encode("latin-1"), self.server.belirtec.encode())

    def do_GET(self):
        if not self._guvenli():
            return self._yolla(403, {"hata": "Reddedildi."})
        u = urlsplit(self.path)
        if u.path == "/api/olay":
            if not self._yetkili():
                return self._yolla(401, {"hata": "Oturum geçersiz."})
            return self._olaylar(parse_qs(u.query))
        ad = u.path.lstrip("/") or "index.html"
        if ad not in ("index.html", "uygulama.js", "stil.css", "logo.svg"):
            return self._yolla(404, {"hata": "Yok."})
        y = WEB / ad
        govde = y.read_bytes()
        if ad == "index.html":
            tema = self.server.oturum.ayar.veri["tema"]
            govde = govde.replace(b'data-tema="sistem"', f'data-tema="{tema}"'.encode(), 1)
        self._yolla(200, govde, TURLER[y.suffix])

    def _olaylar(self, sorgu):
        try:
            son = max(0, int(sorgu.get("son", ["0"])[0]))
        except ValueError:
            son = 0
        self._basla(200, "application/x-ndjson")
        self.end_headers()
        with self.server.kod_kilidi:
            self.server.bagli += 1
        try:
            while True:
                son, yeni = self.server.oturum.ui.al(son, 5)
                self.wfile.write(json.dumps({"son": son, "olaylar": yeni}, ensure_ascii=False).encode() + b"\n")
                self.wfile.flush()
        except OSError:
            pass
        finally:
            with self.server.kod_kilidi:
                self.server.bagli -= 1
                self.server.son_gorulen = time.monotonic()

    def do_POST(self):
        if not self._guvenli():
            return self._yolla(403, {"hata": "Reddedildi."})
        try:
            boy = int(self.headers.get("Content-Length") or 0)
            if not 0 <= boy <= 2_000_000:
                return self._yolla(413, {"hata": "İstek çok büyük."})
            v = json.loads(self.rfile.read(boy) or b"{}")
            if not isinstance(v, dict):
                raise ValueError
        except ValueError:
            return self._yolla(400, {"hata": "Geçersiz istek."})
        if self.path == "/api/giris":
            b = self.server.giris(v.get("kod"))
            return self._yolla(200, {"belirtec": b}) if b else self._yolla(401, {"hata": "Kod geçersiz."})
        if not self._yetkili():
            return self._yolla(401, {"hata": "Oturum geçersiz."})
        try:
            self._yolla(200, self.server.oturum.yap(self.path.removeprefix("/api/"), v))
        except Mesgul:
            self._yolla(409, {"hata": "Şu an bir iş sürüyor. Bitmesini bekle ya da durdur."})
        except KeyError:
            self._yolla(404, {"hata": "Yok."})
        except (ApiHatasi, ValueError, TypeError, AttributeError, OSError) as h:
            self._yolla(400, {"hata": str(h)})


def tarayici_bul():
    if os.name == "nt":
        for kok in filter(None, map(os.environ.get, ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"))):
            for alt in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                y = os.path.join(kok, alt)
                if os.path.isfile(y):
                    return y
        return None
    for y in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"):
        if os.path.isfile(y):
            return y
    return next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"))), None)


def pencere_ac(adres):
    tarayici = tarayici_bul()
    if tarayici:
        try:
            subprocess.Popen([tarayici, f"--app={adres}", "--window-size=1180,800"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=os.name != "nt")
            return True
        except OSError:
            pass
    return webbrowser.open(adres)


def baslat(ui, ayar, kok, model=None, mod=None, devam=False, ac=pencere_ac):
    oturum = Oturum(ayar, kok, model, mod)
    if devam and oturum.ajan and oturum.ajan.yukle():
        oturum.gecmisi_goster()
    sunucu = Sunucu(oturum)
    adres = f"{sunucu.adres}/#{sunucu.kod}"
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    ui.yaz(ui.r(f"Börü Code {SURUM}", "mavi", "kalin") + f"  {oturum.kok}")
    if not ac(adres):
        ui.uyar(f"Pencere açılamadı. Bu adresi tarayıcında aç: {adres}")
    ui.bilgi("Pencere açılıyor. Pencereyi kapatınca Börü Code da kapanır.\nSadece terminalde çalışmak için: boru --terminal")
    try:
        while not sunucu.bos_mu(20):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    oturum.ui.dur.set()
    son = time.monotonic() + 3
    while oturum.kilit.locked() and time.monotonic() < son:
        time.sleep(0.1)
    sunucu.shutdown()
    ui.bilgi("Börü Code kapandı.")
