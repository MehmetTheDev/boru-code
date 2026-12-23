import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from boru import araclar as A
from boru import saglayici as S
from boru.ajan import Ajan, tahmin
from boru.arayuz import Arayuz, temizle
from boru.ayar import SAGLAYICILAR, Ayar
from boru.yedek import Yedek

from .sahte import Sahte


class Temel(unittest.TestCase):
    def setUp(self):
        self.gecici = tempfile.TemporaryDirectory()
        self.addCleanup(self.gecici.cleanup)
        kok = Path(self.gecici.name).resolve()
        self.kok = kok / "proje"
        self.kok.mkdir()
        ortam = mock.patch.dict(os.environ, {"BORU_EV": str(kok / "ev")})
        ortam.start()
        self.addCleanup(ortam.stop)
        self.cikti = io.StringIO()
        y = contextlib.redirect_stdout(self.cikti)
        y.__enter__()
        self.addCleanup(y.__exit__, None, None, None)

    def ajan(self, adimlar, kimlik="groq", mod="oto", cevaplar=(), **ek):
        self.sahte = Sahte(adimlar)
        self.addCleanup(self.sahte.kapat)
        s = dict(SAGLAYICILAR[kimlik], kimlik=kimlik, model="test", anahtar="gizli-anahtar", **ek)
        s["adres"] = self.sahte.adres + ("" if kimlik == "ollama" else "/v1")
        ui = Arayuz()
        cevaplar = list(cevaplar)
        ui.oku = lambda istem: cevaplar.pop(0)
        return Ajan(self.kok, s, Yedek(self.kok), ui, mod)

    def koy(self, ad, icerik):
        y = self.kok / ad
        y.parent.mkdir(parents=True, exist_ok=True)
        y.write_bytes(icerik.encode() if isinstance(icerik, str) else icerik)
        return y


class AjanTesti(Temel):
    GOREV = [
        {"arac": [("read_file", {"path": "a.py"}), ("list_files", {})]},
        {"arac": [("edit_file", {"path": "a.py", "old": "x = 1", "new": "x = 2  # ğüş"})]},
        {"arac": [("run", {"command": f'"{sys.executable}" a.py' if " " in sys.executable else "python3 a.py"})]},
        {"metin": "Bitti.\n"},
    ]

    def test_butun_saglayicilarla_tam_gorev(self):
        for kimlik in ("groq", "gemini", "anthropic", "ollama", "lmstudio", "openai", "deepseek", "ozel"):
            with self.subTest(kimlik):
                self.koy("a.py", "x = 1\nprint(x)\n")
                a = self.ajan(self.GOREV, kimlik)
                self.assertTrue(a.calistir("x'i 2 yap"))
                self.assertEqual((self.kok / "a.py").read_text("utf-8"), "x = 2  # ğüş\nprint(x)\n")
                cikti = [m["content"] for m in a.mesajlar if m["role"] == "tool"]
                self.assertEqual(cikti[-1], "exit code 0\n2")
                self.assertEqual(len(self.sahte.istekler), 4)
                self.assertNotIn("_kaynak", json.dumps(self.sahte.istekler[-1][2]))

    def test_gemini_imzasi_geri_gonderilir(self):
        self.koy("a.py", "x")
        a = self.ajan([{"arac": [("list_files", {})], "imza": "abc"}, {"metin": "tamam"}], "gemini")
        a.calistir("bak")
        c = self.sahte.istekler[1][2]["messages"][2]["tool_calls"][0]
        self.assertEqual(c["extra_content"]["google"]["thought_signature"], "abc")
        a.s = dict(a.s, kimlik="groq")
        self.assertNotIn("extra_content", json.dumps(S._openai_mesajlari(a.s, a.mesajlar)))

    def test_anthropic_dusunce_ve_baslik(self):
        self.koy("a.py", "x")
        a = self.ajan([{"dusunce": "hm", "metin": "Bakıyorum", "arac": [("list_files", {})]}, {"metin": "tamam"}], "anthropic")
        a.calistir("bak")
        _, basliklar, govde = self.sahte.istekler[1]
        self.assertEqual([b["type"] for b in govde["messages"][1]["content"]], ["thinking", "text", "tool_use"])
        self.assertEqual({k.lower(): v for k, v in basliklar.items()}["x-api-key"], "gizli-anahtar")

    def test_plan_modu_yazamaz(self):
        a = self.ajan([{"arac": [("write_file", {"path": "b.py", "content": "1"})]}, {"metin": "plan"}], mod="plan")
        a.calistir("yaz")
        self.assertFalse((self.kok / "b.py").exists())
        self.assertNotIn("write_file", json.dumps(self.sahte.istekler[0][2]["tools"]))

    def test_ret_ve_geri_bildirim(self):
        a = self.ajan([{"arac": [("write_file", {"path": "b.py", "content": "1"})]}, {"metin": "peki"}], mod="sor",
                      cevaplar=["adı c.py olsun"])
        a.calistir("yaz")
        self.assertFalse((self.kok / "b.py").exists())
        self.assertIn("adı c.py olsun", a.mesajlar[2]["content"])

    def test_oto_modda_riskli_komut_sorulur(self):
        self.koy("a.py", "x")
        a = self.ajan([{"arac": [("run", {"command": "rm a.py"})]}, {"metin": "peki"}], cevaplar=["h"])
        a.calistir("sil")
        self.assertTrue((self.kok / "a.py").exists())

    def test_etkilesimsiz_onay_reddeder(self):
        a = self.ajan([{"arac": [("write_file", {"path": "b.py", "content": "1"})]}, {"metin": "peki"}], mod="sor")
        a.ui.etkilesimli = False
        a.calistir("yaz")
        self.assertFalse((self.kok / "b.py").exists())

    def test_kullanim_siniri_bekler_ve_devam_eder(self):
        a = self.ajan([(429, "rate limit", [("retry-after", "3")]), {"metin": "tamam"}])
        with mock.patch("boru.saglayici.time.sleep") as uyku:
            self.assertTrue(a.calistir("selam"))
        uyku.assert_called_once_with(3.0)

    def test_uzun_bekleme_hata_verir(self):
        a = self.ajan([(429, "daily limit", [("retry-after", "4000")])])
        with self.assertRaises(S.ApiHatasi):
            a.calistir("selam")

    def test_buyuk_istek_kuculur(self):
        a = self.ajan([(413, "Request too large", []), {"metin": "tamam"}])
        self.assertTrue(a.calistir("selam"))

    def test_groq_json_hatasi(self):
        ileti = "Failed to parse tool call arguments as JSON"
        akista = {"hata": {"message": ileti, "code": "tool_use_failed"}}
        for hata in ((400, ileti, []), akista, {"hata": {"message": "yeni bir ileti", "code": "tool_use_failed"}}):
            a = self.ajan([hata, {"metin": "tamam"}])
            self.assertTrue(a.calistir("merhaba"))
            ilk, ikinci = (i[2]["messages"][0]["content"] for i in self.sahte.istekler)
            self.assertNotIn("append=true", ilk)
            self.assertIn("append=true", ikinci)
        a = self.ajan([akista] * 4)
        with self.assertRaisesRegex(S.ApiHatasi, "küçük parçalara"):
            a.calistir("merhaba")

    def test_bozuk_arac_cagrisi_tekrarlanir(self):
        a = self.ajan([(400, "Failed to call a function. tool_use_failed", []), {"metin": "tamam"}])
        self.assertTrue(a.calistir("selam"))

    def test_kesik_yazma_uyarisi(self):
        a = self.ajan([{"arac": [("write_file", '{"path": "b.py", "content": "abc')], "bitis": "length"}, {"metin": "tamam"}])
        a.calistir("yaz")
        self.assertIn("append=true", a.mesajlar[2]["content"])
        self.assertFalse((self.kok / "b.py").exists())

    def test_donguye_giren_model_durur(self):
        a = self.ajan([{"arac": [("list_files", {})]}] * 10)
        self.assertFalse(a.calistir("bak"))
        self.assertEqual(len(self.sahte.istekler), 5)

    def test_groq_butcesi_hic_asilmaz(self):
        for i in range(30):
            self.koy(f"d{i}.py", f"# {i}\n" + "deger = 'uzun bir satır şöyle böyle'\n" * 400)

        def sinirli(adim):
            def f(govde):
                boy = tahmin(govde["messages"]) + tahmin(govde["tools"])
                self.boylar.append(boy)
                return adim
            return f
        self.boylar = []
        adimlar = []
        for i in range(24):
            adimlar.append(sinirli({"arac": [("read_file", {"path": f"d{i}.py"}), ("read_file", {"path": f"d{i + 1}.py"})]}))
            if i % 8 == 7:
                adimlar.append(sinirli({"metin": "tamam"}))
        a = self.ajan(adimlar)
        for i in range(3):
            self.assertTrue(a.calistir(f"görev {i}"))
        self.assertLessEqual(max(self.boylar), 5500 * 1.05)
        for _, _, govde in self.sahte.istekler:
            acik = []
            for m in govde["messages"]:
                if m["role"] == "tool":
                    self.assertIn(m["tool_call_id"], acik)
                    acik.remove(m["tool_call_id"])
                else:
                    self.assertEqual(acik, [])
                    acik = [c["id"] for c in m.get("tool_calls", [])]
            self.assertEqual(acik, [])
            self.assertIn("görev", json.dumps(govde["messages"], ensure_ascii=False))

    def test_metin_icindeki_arac_cagrisi(self):
        self.koy("a.py", "x")
        a = self.ajan([{"metin": '<think>hm</think><tool_call>{"name": "list_files", "arguments": {}}</tool_call>'}, {"metin": "tamam"}], "lmstudio")
        self.assertTrue(a.calistir("bak"))
        self.assertEqual(a.mesajlar[2]["content"], "a.py")
        self.assertEqual(S.metinden_cagri('Örnek: {"name": "run", "arguments": {}}', A.ADLAR), [])

    def test_durdurma_gecmisi_bozmaz(self):
        a = self.ajan([{"arac": [("list_files", {}), ("search", {"pattern": "x"})]}, {"metin": "tamam"}])
        with mock.patch.object(a.araclar, "list_files", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                a.calistir("bak")
        self.assertEqual(sum(m["role"] == "tool" for m in a.mesajlar), 2)
        b = self.ajan([])
        self.assertTrue(b.yukle())
        self.assertEqual(len(b.mesajlar), len(a.mesajlar))

    def test_dosya_ekleme_ve_gizli_dosya(self):
        self.koy("a.py", "ozel_icerik")
        self.koy(".env", "SIFRE=1")
        a = self.ajan([{"metin": "tamam"}])
        a.calistir("@a.py ve @.env bak, me@x.com")
        self.assertIn("ozel_icerik", a.mesajlar[0]["content"])
        self.assertNotIn("SIFRE", a.mesajlar[0]["content"])


class AracTesti(Temel):
    def setUp(self):
        super().setUp()
        self.y = Yedek(self.kok)
        self.y.yeni_tur("deneme")
        self.a = A.Araclar(self.kok, self.y)

    def yap(self, ad, **arg):
        y, _, yeni, kod = self.a.hazirla(ad, arg)
        return self.a.uygula(y, yeni, kod)

    def test_proje_disina_cikamaz(self):
        self.koy("a", "x")
        for ad in ("../x", "/etc/passwd", "a/../../x", ""):
            with self.assertRaises(A.AracHatasi):
                self.a.yol(ad)
        for ad in (".git/hooks/x", ".GIT/config", "."):
            with self.assertRaises(A.AracHatasi):
                self.a.yol(ad, yazma=True)
        if os.name != "nt":
            os.symlink("/etc", self.kok / "bag")
            with self.assertRaises(A.AracHatasi):
                self.a.yol("bag/passwd")

    def test_kodlama_ve_satir_sonu_korunur(self):
        y = self.koy("t.txt", "başlık\r\nğüşiöç\r\n".encode("cp1254"))
        self.yap("edit_file", path="t.txt", old="başlık\nğüş", new="Başlık\nĞÜŞ")
        self.assertEqual(y.read_bytes(), "Başlık\r\nĞÜŞiöç\r\n".encode("cp1254"))

    def test_belirsiz_ve_bulunmayan_metin(self):
        self.koy("a.py", "x\nx\n")
        for old in ("x", "yok"):
            with self.assertRaises(A.AracHatasi):
                self.yap("edit_file", path="a.py", old=old, new="z")
        self.yap("edit_file", path="a.py", old="x", new="z", all=True)
        self.assertEqual((self.kok / "a.py").read_text(), "z\nz\n")

    def test_satir_sonu_bosluk_farki(self):
        self.koy("a.py", "def f():   \n    return 1\n\nb = 2\n")
        self.yap("edit_file", path="a.py", old="def f():\n    return 1", new="def f():\n    return 3")
        self.assertEqual((self.kok / "a.py").read_text(), "def f():\n    return 3\n\nb = 2\n")

    def test_soz_dizimi_hatasi_bildirilir(self):
        self.assertIn("SYNTAX ERROR line 1", self.yap("write_file", path="a.py", content="def f(:\n"))
        self.assertIn("INVALID", self.yap("write_file", path="a.json", content="{"))

    def test_geri_alma(self):
        self.koy("a.py", "bir")
        self.yap("write_file", path="a.py", content="iki")
        self.yap("write_file", path="a.py", content="uc")
        self.yap("write_file", path="yeni/b.py", content="1")
        tur, kayit = Yedek(self.kok).son()
        self.assertEqual(self.y.elle_degisen(kayit), [])
        self.koy("a.py", "elle")
        self.assertEqual(self.y.elle_degisen(kayit), ["a.py"])
        self.y.geri_al(tur, kayit)
        self.assertEqual((self.kok / "a.py").read_text(), "bir")
        self.assertFalse((self.kok / "yeni/b.py").exists())
        self.assertEqual(self.y.son(), (None, None))

    def test_arama_gizliyi_atlar(self):
        self.koy(".env", "ANAHTAR=1")
        self.koy("src/a.py", "ANAHTAR = 2")
        self.koy("node_modules/x.js", "ANAHTAR")
        self.assertEqual(self.a.search("ANAHTAR"), "src/a.py:1: ANAHTAR = 2")
        self.assertEqual(self.a.list_files("**/*.py"), "src/a.py")

    def test_komut_anahtar_goremez_ve_zaman_asimi(self):
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "cokgizli"}):
            kod = "import os;print(os.environ.get('GROQ_API_KEY'))"
            self.assertNotIn("cokgizli", self.a.run(f'"{sys.executable}" -c "{kod}"'))
        self.assertIn("timeout", self.a.run(f'"{sys.executable}" -c "import time;time.sleep(20)"', 1))

    def test_buyuk_cikti_kisalir(self):
        c = self.a.run(f'"{sys.executable}" -c "print(\'a\'*3000000);print(\'SON\')"')
        self.assertLess(len(c), 13000)
        self.assertTrue(c.endswith("SON"))

    def test_risk_listesi(self):
        for k in ("rm -rf x", "git push", "sudo ls", "del a.txt", "curl x.com", "cat ../a", "cat /etc/passwd",
                  "type C:\\x", "git reset --hard", "Remove-Item a", "ls ~", "cat .env"):
            self.assertTrue(A.risk(k), k)
        for k in ("python3 a.py", "npm test", "pytest -q", "git status", "node src/a.js", "pytest 2>/dev/null"):
            self.assertFalse(A.risk(k), k)
        self.assertFalse(A.serbest_mi("git status && rm x"))

    def test_gizli_dosyalar(self):
        for ad in (".env", ".env.local", "x.pem", "id_rsa"):
            self.assertTrue(A.gizli_mi(Path(ad)))
        self.assertFalse(A.gizli_mi(Path(".env.example")))


class DigerTesti(Temel):
    def test_cift_tikla_acilis(self):
        from boru import cli
        ev = self.kok.parent
        with mock.patch.object(Path, "home", return_value=ev), mock.patch("boru.sunucu.baslat") as baslat:
            cli.ana(["--pencere"])
            self.assertEqual(baslat.call_args[0][2], ev / "Boru Projeleri")
            a = Ayar()
            a.veri["projeler"] = [str(ev / "silinmis"), str(self.kok)]
            a.kaydet()
            cli.ana(["--pencere"])
            self.assertEqual(baslat.call_args[0][2], self.kok)

    def test_ayar_kaydi(self):
        a = Ayar()
        a.degistir("groq", anahtar="k")
        a.kaydet()
        if os.name != "nt":
            self.assertEqual(a.yol.stat().st_mode & 0o077, 0)
        self.assertEqual(Ayar().saglayici("groq")["anahtar"], "k")
        a.yol.write_text("{bozuk")
        self.assertTrue(Ayar().uyari)

    def test_terminal_kacislari_temizlenir(self):
        self.assertEqual(temizle("a\x1b[2J\x1b]0;x\x07b\rc\u202e"), "abc")

    def test_model_listesi(self):
        a = self.ajan([], "groq")
        self.assertEqual(S.modeller(a.s), ["test-1"])
        a = self.ajan([], "ollama")
        self.assertEqual(S.modeller(a.s), ["qwen-test:7b"])


if __name__ == "__main__":
    unittest.main()
