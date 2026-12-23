import contextlib
import os
import re
import sys
import threading
import time

RENK = {"mavi": "36", "yesil": "32", "kirmizi": "31", "sari": "33", "soluk": "2", "kalin": "1"}
KACIS = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)?|.)|[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
KURT = r"""
   /\_____/\
  /  o   o  \     BÖRÜ CODE  {surum}
 ( ==  ^  == )    yerli, hafif kod ajanı
  \   '-'   /
   '-------'
"""


def temizle(m):
    return KACIS.sub("", m.replace("\r\n", "\n"))


class Arayuz:
    def __init__(self, etkilesimli=True):
        self.etkilesimli = etkilesimli
        for akis in (sys.stdout, sys.stderr):
            with contextlib.suppress(AttributeError, ValueError):
                akis.reconfigure(encoding="utf-8", errors="replace")
        self.renkli = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
        if os.name == "nt" and self.renkli:
            os.system("")
        self.kilit = threading.Lock()

    def r(self, metin, *renkler):
        if not self.renkli:
            return metin
        return "".join(f"\x1b[{RENK[x]}m" for x in renkler) + metin + "\x1b[0m"

    def yaz(self, metin=""):
        print(metin, flush=True)

    def bilgi(self, m):
        self.yaz(self.r(temizle(m), "soluk"))

    def uyar(self, m):
        self.yaz(self.r("! " + temizle(m), "sari"))

    def hata(self, m):
        self.yaz(self.r("Hata: " + temizle(m), "kirmizi"))

    def islem(self, ad, hedef):
        satirlar = temizle(str(hedef)).split("\n")
        self.yaz(self.r("● ", "mavi") + self.r(ad, "kalin") + " " + ("\n    ".join(satirlar)))

    def sonuc(self, m, hata=False, satir=8):
        s = temizle(m).split("\n")
        if len(s) > satir:
            s = s[:2] + [f"… {len(s) - satir + 1} satır …"] + s[-(satir - 3):]
        for x in s:
            self.yaz(self.r("  │ " + x[:200], "kirmizi" if hata else "soluk"))

    def fark(self, eski, yeni, ad, azami=60):
        import difflib
        satirlar = list(difflib.unified_diff(eski.splitlines(), yeni.splitlines(), lineterm="", n=2))[2:]
        for s in satirlar[:azami]:
            s = temizle(s)
            renk = {"+": "yesil", "-": "kirmizi", "@": "mavi"}.get(s[:1], "soluk")
            self.yaz(self.r("  " + s, renk))
        if len(satirlar) > azami:
            self.tum_fark = satirlar
            self.yaz(self.r(f"  … {len(satirlar) - azami} satır daha var, tamamı için t yaz", "sari"))
        else:
            self.tum_fark = None

    def oku(self, istem):
        return input(istem)

    def onay(self, soru, hep):
        if not self.etkilesimli:
            self.uyar("Onay gerekiyor ama etkileşimli değil, reddedildi. (--mod oto ile izin verebilirsin)")
            return "hayir"
        tum = getattr(self, "tum_fark", None)
        self.tum_fark = None
        secenek = "[e]vet  [h]ayır" + (f"  [s] {hep}" if hep else "") + "  ya da ne istediğini yaz"
        self.yaz(self.r(soru, "sari", "kalin"))
        self.bilgi("  " + secenek)
        while True:
            try:
                c = self.oku("  > ").strip()
            except EOFError:
                return "hayir"
            k = c.lower()
            if k in ("e", "evet", "y", "yes"):
                return "evet"
            if k in ("h", "hayır", "hayir", "n", "no"):
                return "hayir"
            if k == "s" and hep:
                return "hep"
            if k == "t" and tum:
                for s in tum:
                    self.yaz("  " + temizle(s))
                continue
            if len(c) > 2:
                return c

    def evet_mi(self, soru):
        if not self.etkilesimli:
            return False
        try:
            self.yaz(self.r(soru, "sari", "kalin"))
            return self.oku("  [e/h] > ").strip().lower() in ("e", "evet", "y")
        except EOFError:
            return False

    def bekle(self, neden, saniye):
        if not neden:
            return
        self.bilgi(f"  {neden}, {max(1, round(saniye))} sn bekleyip tekrar deneyeceğim")

    def surdur(self, islev):
        return islev()

    def istek_al(self):
        istem = "börü> "
        if self.renkli:
            istem = "\x1b[1;36mbörü> \x1b[0m" if os.name == "nt" else "\x01\x1b[1;36m\x02börü> \x01\x1b[0m\x02"
        self.yaz()
        satirlar = [self.oku(istem)]
        while satirlar[-1].endswith("\\") or self._yapistirma_suruyor():
            if satirlar[-1].endswith("\\"):
                satirlar[-1] = satirlar[-1][:-1]
            satirlar.append(self.oku("  ... "))
        return "\n".join(satirlar).strip()

    @staticmethod
    def _yapistirma_suruyor():
        if not sys.stdin.isatty():
            return False
        if os.name == "nt":
            import msvcrt
            time.sleep(0.03)
            return bool(msvcrt.kbhit())
        import select
        return bool(select.select([sys.stdin], [], [], 0.03)[0])

    @contextlib.contextmanager
    def akis(self):
        a = _Akis(self)
        a.basla()
        try:
            yield a
        finally:
            a.bitir()


class _Akis:
    def __init__(self, ui):
        self.ui = ui
        self.tampon = ""
        self.kod = self.dusunuyor = self.gizle = self.basladi = False
        self.dur = threading.Event()
        self.is_parcacigi = None

    def basla(self):
        if self.ui.renkli:
            self.is_parcacigi = threading.Thread(target=self._don, daemon=True)
            self.is_parcacigi.start()

    def _don(self):
        t0, i = time.monotonic(), 0
        while not self.dur.wait(0.15):
            sys.stdout.write(f"\r\x1b[2m{'⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'[i % 10]} düşünüyor {int(time.monotonic() - t0)} sn\x1b[0m")
            sys.stdout.flush()
            i += 1
        sys.stdout.write("\r\x1b[K")
        sys.stdout.flush()

    def _durdur(self):
        if self.is_parcacigi:
            self.dur.set()
            self.is_parcacigi.join()
            self.is_parcacigi = None

    def __call__(self, parca, dusunce):
        if dusunce or not parca:
            return
        self.tampon += parca
        while "\n" in self.tampon:
            satir, self.tampon = self.tampon.split("\n", 1)
            self._satir(satir)

    def _suz(self, s):
        s = temizle(s)
        if self.dusunuyor or "<think>" in s:
            self.dusunuyor = "</think>" not in s
            s = s.split("</think>", 1)[1] if not self.dusunuyor else ""
            if not s.strip():
                return None
        if not self.basladi:
            if not s.strip():
                return None
            self.basladi = True
            self.gizle = s.lstrip().startswith(("<tool_call>", '{"name"', '[{"name"'))
        return None if self.gizle else s

    def _satir(self, s):
        s = self._suz(s)
        if s is None:
            return
        self._durdur()
        if s.lstrip().startswith("```"):
            self.kod = not self.kod
            self.ui.yaz(self.ui.r(s, "soluk"))
            return
        if self.kod:
            self.ui.yaz(self.ui.r(s, "mavi"))
            return
        if self.ui.renkli:
            if re.match(r"#{1,6} ", s):
                s = "\x1b[1m" + s.lstrip("# ") + "\x1b[0m"
            s = re.sub(r"\*\*(.+?)\*\*", "\x1b[1m\\1\x1b[0m", s)
            s = re.sub(r"`([^`]+)`", "\x1b[36m\\1\x1b[0m", s)
        self.ui.yaz(s)

    def bitir(self):
        if self.tampon:
            self._satir(self.tampon)
            self.tampon = ""
        self._durdur()


