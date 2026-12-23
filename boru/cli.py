import argparse
import contextlib
import getpass
import os
import re
import sys
from pathlib import Path

from . import SURUM
from . import araclar as A
from .ajan import Ajan, tahmin
from .arayuz import KURT, Arayuz, temizle
from .ayar import GRUPLAR, MODLAR, SAGLAYICILAR, Ayar
from .saglayici import ApiHatasi, modeller
from .yedek import Yedek

YARDIM = """/model [ad]       modeli değiştir, ad yazmazsan listeler
/saglayici        Groq, Gemini, Claude, Ollama... arasında geç
/mod [ad]         plan, sor, duzenle, oto
/geri             son istekte değişen dosyaları eski hâline getir
/fark             son istekte ne değiştiğini göster
/ogret            öğretici modu aç ya da kapat
/devam            bu projedeki son oturumu yükle
/yeni             konuşmayı sıfırla
/durum            model, mod ve harcanan token
/baglam <sayı>    modele gönderilecek en fazla token
/cikti <sayı>     modelin yazabileceği en fazla token
/cik              çıkış

@dosya.py         dosyayı isteğe ekler
!komut            komutu kendin çalıştırırsın, çıktısı modele de gider
satır sonunda \\   alt satıra geçer
Ctrl+C            modeli durdurur"""


class Uygulama:
    def __init__(self, ui, ayar, kok):
        self.ui, self.ayar, self.kok = ui, ayar, kok
        self.yedek = Yedek(kok)
        self.ajan = None
        self.bekleyen = ""

    def sec(self, baslik, secenekler):
        self.ui.yaz(self.ui.r(baslik, "kalin"))
        for i, s in enumerate(secenekler, 1):
            self.ui.yaz(f"  {i:>2}. {temizle(s)}")
        while True:
            c = self.ui.oku("Numara (boş bırakırsan vazgeçer): ").strip()
            if not c:
                return None
            if c.isdigit() and 1 <= int(c) <= len(secenekler):
                return int(c) - 1
            self.ui.uyar(f"1 ile {len(secenekler)} arasında bir sayı yaz.")

    def saglayici_kur(self):
        sira = []
        self.ui.yaz(self.ui.r("Hangi yapay zekâyı kullanacaksın?", "kalin"))
        for tur, ad in GRUPLAR:
            self.ui.yaz(self.ui.r(f"\n  {ad}", "mavi"))
            for k, s in SAGLAYICILAR.items():
                if s["tur"] == tur:
                    sira.append(k)
                    hazir = " (anahtar kayıtlı)" if self.ayar.saglayici(k).get("anahtar") else ""
                    self.ui.yaz(f"  {len(sira):>2}. {s['ad']}{hazir}")
        while True:
            c = self.ui.oku("\nNumara (boş bırakırsan vazgeçer): ").strip()
            if not c:
                return False
            if c.isdigit() and 1 <= int(c) <= len(sira):
                break
            self.ui.uyar(f"1 ile {len(sira)} arasında bir sayı yaz.")
        k = sira[int(c) - 1]
        s = self.ayar.saglayici(k)
        alan = {}
        if k == "ozel" or s["tur"] == "yerel":
            adres = self.ui.oku(f"Adres [{s['adres'] or 'https://.../v1'}]: ").strip()
            if adres:
                if not adres.startswith(("http://", "https://")):
                    self.ui.uyar("Adres http:// ya da https:// ile başlamalı.")
                    return False
                if s["tur"] != "yerel" and re.match(r"http://(?!localhost|127\.)", adres):
                    self.ui.uyar("http şifresizdir, anahtarın ağda okunabilir.")
                alan["adres"] = adres
            elif not s["adres"]:
                return False
        if s.get("env"):
            if s.get("anahtar_adresi"):
                self.ui.bilgi(f"Anahtar almak için: {s['anahtar_adresi']}")
            soru = "API anahtarı (yazarken görünmez" + (", boş bırakırsan kayıtlı olan kalır): " if s.get("anahtar") else "): ")
            anahtar = getpass.getpass(soru).strip()
            if anahtar:
                alan["anahtar"] = anahtar
            elif not s.get("anahtar") and k != "ozel":
                return False
        s.update(alan)
        model = self.model_sec(s, zorunlu=True)
        if not model:
            return False
        self.ayar.degistir(k, model=model, **alan)
        self.ayar.veri["saglayici"] = k
        self.ayar.kaydet()
        self.ui.bilgi(f"Kaydedildi: {s['ad']}, {model}")
        return True

    def model_sec(self, s, zorunlu=False):
        try:
            liste = modeller(s)
        except ApiHatasi as h:
            self.ui.hata(str(h))
            if h.kod in (401, 403) or s["tur"] == "yerel":
                return None
            liste = []
        except (OSError, ValueError, AttributeError) as h:
            self.ui.uyar(f"Model listesi alınamadı: {h}")
            liste = []
        if not liste:
            if s["tur"] == "yerel":
                self.ui.uyar("Yüklü model bulunamadı. Önce bir model indir.")
                return None
            return self.ui.oku(f"Model adı [{s['model']}]: ").strip() or s["model"] or None
        if s["kimlik"] == "openrouter":
            ucretsiz = [m for m in liste if m.endswith(":free") or m == "openrouter/free"]
            liste = ucretsiz + [m for m in liste if m not in ucretsiz]
        while True:
            goster = liste
            if len(liste) > 30:
                ara = self.ui.oku(f"{len(liste)} model var. Aramak için bir kelime yaz (boş = ilk 30): ").strip().lower()
                goster = [m for m in liste if ara in m.lower()][:30]
                if not goster:
                    self.ui.uyar("Eşleşen model yok.")
                    continue
            varsayilan = s["model"] if s["model"] in liste else None
            i = self.sec("Model seç" + (f" (boş = {varsayilan})" if varsayilan and zorunlu else ""), goster)
            if i is None:
                return varsayilan if zorunlu else None
            return goster[i]

    def ajan_kur(self, kimlik=None, model=None, mod=None):
        k = kimlik or self.ayar.veri["saglayici"]
        s = self.ayar.saglayici(k)
        if model:
            s["model"] = model
        if self.ajan:
            self.ajan.saglayici_sec(s)
        else:
            self.ajan = Ajan(self.kok, s, self.yedek, self.ui, mod or self.ayar.veri["mod"], self.ayar.veri["ogret"])

    def geri(self):
        tur, kayit = self.yedek.son()
        if not tur:
            self.ui.bilgi("Geri alınacak bir değişiklik yok.")
            return
        self.ui.yaz(f"İstek: {temizle(kayit['istek'])}")
        for ad, d in kayit["dosyalar"].items():
            self.ui.yaz(f"  {'eski hâline döner' if d['kopya'] else 'silinir (bu istekte oluşturulmuştu)'}: {temizle(ad)}")
        elle = self.yedek.elle_degisen(kayit)
        if elle:
            self.ui.uyar("Bu dosyalar sonradan değişmiş, o değişiklikler de gider: " + ", ".join(elle))
        if self.ui.evet_mi("Geri alayım mı?"):
            self.yedek.geri_al(tur, kayit)
            self.bekleyen += "[The user undid your last file changes. Read files again before editing.]\n"
            self.ui.bilgi("Geri alındı. Komutların yaptığı değişiklikler buna dahil değildir.")

    def fark(self):
        tur, kayit = self.yedek.son()
        if not tur:
            self.ui.bilgi("Henüz bir değişiklik yok.")
            return
        for ad, d in kayit["dosyalar"].items():
            eski = A.coz((tur / d["kopya"]).read_bytes())[0] if d["kopya"] else ""
            y = self.kok / ad
            self.ui.islem("Fark", ad)
            self.ui.fark(eski, A.coz(y.read_bytes())[0] if y.is_file() else "", ad, azami=10 ** 6)

    def durum(self):
        a = self.ajan
        self.ui.yaz(f"Sağlayıcı : {a.s['ad']}\nModel     : {temizle(a.s['model'])}\nMod       : {a.mod} ({MODLAR[a.mod]})\n"
                    f"Öğretici  : {'açık' if a.ogret else 'kapalı'}\nSınırlar  : {a.s['baglam']} token girdi, {a.s['cikti']} token çıktı\n"
                    f"Harcanan  : {a.istek_sayisi} istek, {a.giren} girdi + {a.cikan} çıktı token\n"
                    f"Konuşma   : yaklaşık {tahmin(a.mesajlar)} token")

    def sinir(self, alan, deger):
        if not deger.isdigit() or not 500 <= int(deger) <= 2_000_000:
            self.ui.uyar(f"Örnek: /{alan} 8000")
            return
        self.ayar.degistir(self.ajan.s["kimlik"], **{alan: int(deger)})
        self.ayar.kaydet()
        self.ajan.s[alan] = int(deger)
        self.ajan.saglayici_sec(self.ajan.s)
        self.ui.bilgi(f"{alan} = {deger}")

    def komut(self, satir):
        ad, _, arg = satir[1:].partition(" ")
        ad, arg, a = ad.lower(), arg.strip(), self.ajan
        if ad in ("cik", "çık", "q", "exit", "quit"):
            return False
        if ad in ("yardim", "yardım", "help", "?"):
            self.ui.yaz(YARDIM)
        elif ad == "model":
            model = arg or self.model_sec(a.s)
            if model:
                self.ayar.degistir(a.s["kimlik"], model=model)
                self.ayar.kaydet()
                self.ajan_kur(a.s["kimlik"], model)
                self.ui.bilgi(f"Model: {model}")
        elif ad in ("saglayici", "sağlayıcı"):
            if self.saglayici_kur():
                self.ajan_kur()
        elif ad == "mod":
            if arg not in MODLAR:
                for m, aciklama in MODLAR.items():
                    self.ui.yaz(f"  {'→' if m == a.mod else ' '} {m:<8} {aciklama}")
                return True
            a.mod = self.ayar.veri["mod"] = arg
            self.ayar.kaydet()
            self.ui.bilgi(f"Mod: {arg} ({MODLAR[arg]})")
            if arg == "oto":
                self.ui.uyar("Risk listesi her şeyi yakalayamaz. Oto modu sadece güvendiğin projelerde kullan.")
        elif ad == "geri":
            self.geri()
        elif ad == "fark":
            self.fark()
        elif ad in ("ogret", "öğret"):
            a.ogret = self.ayar.veri["ogret"] = not a.ogret
            self.ayar.kaydet()
            self.ui.bilgi("Öğretici mod " + ("açık." if a.ogret else "kapalı."))
        elif ad == "devam":
            self.ui.bilgi(f"{sum(m['role'] == 'user' for m in a.mesajlar)} istek yüklendi." if a.yukle() else "Kayıtlı oturum yok.")
        elif ad == "yeni":
            a.mesajlar = []
            self.ui.bilgi("Konuşma sıfırlandı.")
        elif ad == "durum":
            self.durum()
        elif ad in ("baglam", "bağlam"):
            self.sinir("baglam", arg)
        elif ad in ("cikti", "çıktı"):
            self.sinir("cikti", arg)
        else:
            self.ui.uyar("Böyle bir komut yok. /yardim yaz.")
        return True

    def gorev(self, metin):
        metin, self.bekleyen = self.bekleyen + metin, ""
        try:
            return self.ajan.calistir(metin)
        except KeyboardInterrupt:
            self.ui.yaz()
            self.ui.uyar("Durduruldu.")
        except ApiHatasi as h:
            self.ui.hata(str(h))
        return False

    def dongu(self):
        while True:
            try:
                satir = self.ui.istek_al()
            except EOFError:
                break
            except KeyboardInterrupt:
                self.ui.bilgi("\nÇıkmak için /cik yaz.")
                continue
            if not satir:
                continue
            try:
                if satir.startswith("/") and "\n" not in satir and " /" not in satir and not Path(satir.split()[0]).exists():
                    if not self.komut(satir):
                        break
                elif satir.startswith("!"):
                    cikti = self.ajan.araclar.run(satir[1:].strip(), 600)
                    self.ui.yaz(temizle(cikti))
                    self.bekleyen += f"[The user ran: {satir[1:].strip()}]\n{cikti}\n\n"
                else:
                    self.gorev(satir)
            except (KeyboardInterrupt, EOFError):
                self.ui.yaz()
                self.ui.uyar("Vazgeçildi.")
            except (OSError, ValueError) as h:
                self.ui.hata(str(h))


def pencere_acilabilir():
    if not sys.stdin.isatty():
        return False
    return os.name == "nt" or sys.platform == "darwin" or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def son_proje(ayar):
    for p in ayar.veri["projeler"]:
        if isinstance(p, str) and Path(p).is_dir():
            return Path(p)
    kok = Path.home() / "Boru Projeleri"
    kok.mkdir(exist_ok=True)
    return kok


def ana(argv=None):
    p = argparse.ArgumentParser(prog="boru", description="Börü Code: yerli, hafif kod ajanı")
    p.add_argument("klasor", nargs="?", help="proje klasörü (varsayılan: bulunduğun klasör)")
    p.add_argument("-t", "--terminal", action="store_true", help="pencere açmadan terminalde çalış")
    p.add_argument("--pencere", action="store_true", help="son projeyi pencerede aç (çift tıkla açılış bunu kullanır)")
    p.add_argument("-p", "--istek", help="tek bir isteği yapıp çık")
    p.add_argument("-s", "--saglayici", choices=list(SAGLAYICILAR))
    p.add_argument("-m", "--model")
    p.add_argument("--mod", choices=list(MODLAR))
    p.add_argument("--devam", action="store_true", help="bu projedeki son oturumdan devam et")
    p.add_argument("--surum", action="version", version=f"Börü Code {SURUM}")
    a = p.parse_args(argv)
    ayar = Ayar()
    kok = son_proje(ayar) if a.pencere and not a.klasor else Path(a.klasor or ".").expanduser().resolve()
    ui = Arayuz(etkilesimli=sys.stdin.isatty() and not a.istek)
    if not kok.is_dir():
        ui.hata(f"Klasör bulunamadı: {kok}")
        sys.exit(2)
    if ayar.uyari:
        ui.uyar(ayar.uyari)
    if a.saglayici:
        ayar.veri["saglayici"] = a.saglayici
    ayar.ilk_saglayici()
    if not a.istek and not a.terminal and (a.pencere or pencere_acilabilir()):
        from .sunucu import baslat
        return baslat(ui, ayar, kok, a.model, a.mod, a.devam)
    u = Uygulama(ui, ayar, kok)
    if not a.istek:
        ui.yaz(ui.r(KURT.format(surum=SURUM), "mavi"))
        with contextlib.suppress(ImportError):
            import readline
            readline.set_history_length(200)
    s = ayar.saglayici(ayar.veri["saglayici"]) if ayar.veri["saglayici"] else None
    eksik = not s or not (a.model or s["model"]) or (s.get("env") and not s.get("anahtar") and s["kimlik"] != "ozel")
    if eksik:
        if not ui.etkilesimli:
            ui.hata("Önce ayar gerekli. Terminalde sadece 'boru' yazıp sağlayıcı seç.")
            sys.exit(2)
        try:
            if not u.saglayici_kur():
                ui.bilgi("Ayar tamamlanmadı. Hazır olunca tekrar 'boru' yaz.")
                return
        except (KeyboardInterrupt, EOFError):
            ui.yaz()
            return
    u.ajan_kur(model=a.model if not eksik else None, mod=a.mod)
    if a.devam and not u.ajan.yukle():
        ui.bilgi("Kayıtlı oturum yok, yeni başlıyorum.")
    if a.istek:
        sys.exit(0 if u.gorev(a.istek) else 1)
    ui.bilgi(f"{u.ajan.s['ad']} · {temizle(u.ajan.s['model'])} · mod: {u.ajan.mod} · {kok}\nNe yapmak istediğini yaz. Komutlar için /yardim")
    if kok in (Path.home(), Path(kok.anchor)):
        ui.uyar("Bir proje klasöründe değilsin. Önce projenin klasörüne geçmen daha güvenli.")
    u.dongu()
