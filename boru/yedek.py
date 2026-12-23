import hashlib
import json
import os
import shutil
import time

from .ayar import ev, guvenli_yaz

SAKLA = 20


def ozet(yol):
    try:
        return hashlib.sha256(yol.read_bytes()).hexdigest()
    except OSError:
        return ""


def proje_kimligi(kok):
    return hashlib.sha256(str(kok).encode()).hexdigest()[:16]


class Yedek:
    def __init__(self, kok):
        self.kok = kok
        self.yer = ev() / "yedek" / proje_kimligi(kok)
        self.tur = None
        self.kayit = {}

    def turlar(self):
        if not self.yer.is_dir():
            return []
        return sorted(t for t in self.yer.iterdir() if (t / "kayit.json").is_file())

    def yeni_tur(self, istek):
        self.tur = self.yer / f"{time.time_ns():020d}"
        self.kayit = {"istek": istek[:200], "dosyalar": {}}

    def _yaz(self):
        guvenli_yaz(self.tur / "kayit.json", json.dumps(self.kayit, ensure_ascii=False))

    def once(self, yol):
        ad = yol.relative_to(self.kok).as_posix()
        if ad in self.kayit["dosyalar"]:
            return
        ilk = not self.kayit["dosyalar"]
        self.tur.mkdir(parents=True, exist_ok=True, mode=0o700)
        kopya = ""
        if yol.exists():
            kopya = f"{len(self.kayit['dosyalar'])}.bak"
            shutil.copy2(yol, self.tur / kopya)
        self.kayit["dosyalar"][ad] = {"kopya": kopya, "sonra": ""}
        self._yaz()
        if ilk:
            for eski in self.turlar()[:-SAKLA]:
                shutil.rmtree(eski, ignore_errors=True)

    def sonra(self, yol):
        self.kayit["dosyalar"][yol.relative_to(self.kok).as_posix()]["sonra"] = ozet(yol)
        self._yaz()

    def son(self):
        t = self.turlar()
        if not t:
            return None, None
        return t[-1], json.loads((t[-1] / "kayit.json").read_text(encoding="utf-8"))

    def elle_degisen(self, kayit):
        return [ad for ad, d in kayit["dosyalar"].items() if ozet(self.kok / ad) != d["sonra"]]

    def geri_al(self, tur, kayit):
        for ad, d in kayit["dosyalar"].items():
            yol = self.kok / ad
            if d["kopya"]:
                yol.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(tur / d["kopya"], yol)
            elif yol.exists():
                os.unlink(yol)
        shutil.rmtree(tur, ignore_errors=True)
