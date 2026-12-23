import http.client
import json
import threading
import time
from pathlib import Path

from boru.ayar import Ayar
from boru.sunucu import Oturum, Sunucu

from .sahte import Sahte
from .test_boru import Temel


class SunucuTesti(Temel):
    def ac(self, adimlar=(), mod="sor"):
        self.sahte = Sahte(adimlar)
        self.addCleanup(self.sahte.kapat)
        a = Ayar()
        a.veri["saglayici"] = "ozel"
        a.degistir("ozel", adres=self.sahte.adres + "/v1", model="test", anahtar="cok-gizli")
        self.o = Oturum(a, self.kok, mod=mod)
        self.s = Sunucu(self.o)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)

    def iste(self, yol, veri=None, belirtec=True, yontem="POST", **baslik):
        b = http.client.HTTPConnection("127.0.0.1", self.s.server_port, timeout=10)
        h = dict(baslik)
        if belirtec:
            h["X-Boru"] = self.s.belirtec
        b.request(yontem, yol, json.dumps(veri or {}), h)
        y = b.getresponse()
        govde = y.read()
        b.close()
        return y.status, govde

    def bekle(self, tur, sure=8):
        son = time.monotonic() + sure
        while time.monotonic() < son:
            for o in reversed(self.o.ui.olaylar):
                if o["tur"] == tur:
                    return o
            time.sleep(0.02)
        self.fail(f"{tur} gelmedi: {self.o.ui.olaylar}")

    def test_guvenlik(self):
        self.ac()
        self.assertEqual(self.iste("/api/durum", belirtec=False)[0], 401)
        self.assertEqual(self.iste("/api/olay", belirtec=False, yontem="GET")[0], 401)
        self.assertEqual(self.iste("/api/durum", Host="kotu.site")[0], 403)
        self.assertEqual(self.iste("/api/durum", Origin="https://kotu.site")[0], 403)
        self.assertEqual(self.iste("/", yontem="GET", belirtec=False, Host="kotu.site")[0], 403)
        self.assertEqual(self.iste("/../ayar.py", yontem="GET")[0], 404)
        self.assertEqual(self.iste("/api/giris", {"kod": "yanlis"}, belirtec=False)[0], 401)
        kod = self.s.kod
        self.assertEqual(self.iste("/api/giris", {"kod": kod}, belirtec=False)[0], 200)
        self.assertEqual(self.iste("/api/giris", {"kod": kod}, belirtec=False)[0], 401)
        self.assertNotIn(b"cok-gizli", self.iste("/api/saglayicilar")[1])

    def test_onayli_gorev_ve_geri_alma(self):
        self.ac([{"arac": [("write_file", {"path": "a.py", "content": "print(1)\n"})]}, {"metin": "Bitti"}])
        self.assertEqual(self.iste("/api/istek", {"metin": "yaz"})[0], 200)
        o = self.bekle("onay")
        self.assertFalse((self.kok / "a.py").exists())
        self.assertEqual(self.iste("/api/istek", {"metin": "ikinci"})[0], 409)
        self.iste("/api/cevap", {"id": "yanlis", "cevap": "evet"})
        self.iste("/api/cevap", {"id": o["id"], "cevap": "evet"})
        self.bekle("bitti")
        self.assertTrue((self.kok / "a.py").exists())
        self.assertIn(b"a.py", self.iste("/api/geri")[1])
        self.assertTrue((self.kok / "a.py").exists())
        self.iste("/api/geri", {"onay": True})
        self.assertFalse((self.kok / "a.py").exists())

    def test_durdurma(self):
        self.ac([{"arac": [("run", {"command": "python3 -c \"import time;time.sleep(30)\""})]}], mod="oto")
        t = time.monotonic()
        self.iste("/api/istek", {"metin": "bekle"})
        self.bekle("islem")
        time.sleep(0.4)
        self.iste("/api/dur")
        self.bekle("bitti")
        self.assertLess(time.monotonic() - t, 6)
        self.assertEqual(self.o.ajan.mesajlar[-1]["role"], "tool")

    def test_cevap_gelmeden_durdurma(self):
        birak = threading.Event()
        self.addCleanup(birak.set)

        def yavas(govde):
            birak.wait(10)
            return {"metin": "geç kaldım"}
        self.ac([yavas, {"metin": "yeni"}])
        self.iste("/api/istek", {"metin": "a"})
        self.bekle("dusunuyor")
        self.iste("/api/dur")
        self.bekle("bitti")
        self.iste("/api/yeni")
        self.iste("/api/istek", {"metin": "b"})
        self.bekle("bitti")
        birak.set()
        time.sleep(0.3)
        self.assertEqual([o["metin"] for o in self.o.ui.olaylar if o["tur"] == "metin"], ["yeni\n"])

    def test_proje_degistirme(self):
        self.ac()
        yeni = Path(self.gecici.name).resolve() / "ikinci"
        yeni.mkdir()
        self.assertEqual(self.iste("/api/proje", {"yol": str(yeni)})[0], 200)
        self.assertEqual(self.o.ajan.kok, yeni)
        self.assertEqual(self.iste("/api/proje", {"yol": "/yok/boyle"})[0], 400)
        self.assertEqual(Ayar().veri["projeler"], [str(yeni), str(self.kok)])

    def test_tema_saklanir(self):
        self.ac()
        self.assertEqual(self.iste("/api/tema", {"tema": "koyu"})[0], 200)
        self.assertEqual(self.iste("/api/tema", {"tema": '"><script>'})[0], 400)
        self.assertEqual(Ayar().veri["tema"], "koyu")
        self.assertIn(b'data-tema="koyu"', self.iste("/", yontem="GET")[1])
