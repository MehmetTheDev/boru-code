import json
import os
import tempfile
from pathlib import Path

SAGLAYICILAR = {
    "groq": {
        "ad": "Groq", "tur": "ucretsiz", "bicim": "openai",
        "adres": "https://api.groq.com/openai/v1", "env": "GROQ_API_KEY",
        "model": "openai/gpt-oss-120b", "baglam": 5500, "cikti": 2000,
        "cikti_alani": "max_completion_tokens", "kullanim": True,
        "anahtar_adresi": "https://console.groq.com/keys",
    },
    "gemini": {
        "ad": "Google Gemini", "tur": "ucretsiz", "bicim": "openai",
        "adres": "https://generativelanguage.googleapis.com/v1beta/openai", "env": "GEMINI_API_KEY",
        "model": "gemini-3.8-flash", "baglam": 100000, "cikti": 16000, "kullanim": True,
        "anahtar_adresi": "https://aistudio.google.com/apikey",
    },
    "openrouter": {
        "ad": "OpenRouter", "tur": "ucretsiz", "bicim": "openai",
        "adres": "https://openrouter.ai/api/v1", "env": "OPENROUTER_API_KEY",
        "model": "", "baglam": 30000, "cikti": 8000, "kullanim": True,
        "anahtar_adresi": "https://openrouter.ai/keys",
    },
    "anthropic": {
        "ad": "Anthropic Claude", "tur": "ucretli", "bicim": "anthropic",
        "adres": "https://api.anthropic.com/v1", "env": "ANTHROPIC_API_KEY",
        "model": "claude-sonnet-5-6", "baglam": 100000, "cikti": 16000,
        "anahtar_adresi": "https://console.anthropic.com",
    },
    "openai": {
        "ad": "OpenAI", "tur": "ucretli", "bicim": "openai",
        "adres": "https://api.openai.com/v1", "env": "OPENAI_API_KEY",
        "model": "", "baglam": 100000, "cikti": 16000,
        "cikti_alani": "max_completion_tokens", "kullanim": True,
        "anahtar_adresi": "https://platform.openai.com/api-keys",
    },
    "xai": {
        "ad": "xAI Grok", "tur": "ucretli", "bicim": "openai",
        "adres": "https://api.x.ai/v1", "env": "XAI_API_KEY",
        "model": "", "baglam": 100000, "cikti": 16000, "kullanim": True,
        "anahtar_adresi": "https://console.x.ai",
    },
    "deepseek": {
        "ad": "DeepSeek", "tur": "ucretli", "bicim": "openai",
        "adres": "https://api.deepseek.com", "env": "DEEPSEEK_API_KEY",
        "model": "", "baglam": 60000, "cikti": 8000, "kullanim": True,
        "anahtar_adresi": "https://platform.deepseek.com/api_keys",
    },
    "ollama": {
        "ad": "Ollama", "tur": "yerel", "bicim": "ollama",
        "adres": "http://localhost:11434", "model": "", "baglam": 6000, "cikti": 2000,
    },
    "lmstudio": {
        "ad": "LM Studio", "tur": "yerel", "bicim": "openai",
        "adres": "http://localhost:1234/v1", "model": "", "baglam": 6000, "cikti": 2000,
    },
    "llamacpp": {
        "ad": "llama.cpp", "tur": "yerel", "bicim": "openai",
        "adres": "http://localhost:8080/v1", "model": "", "baglam": 6000, "cikti": 2000,
    },
    "ozel": {
        "ad": "Diğer (OpenAI uyumlu)", "tur": "ucretli", "bicim": "openai",
        "adres": "", "env": "BORU_API_KEY", "model": "", "baglam": 30000, "cikti": 8000,
    },
}

GRUPLAR = [("ucretsiz", "Ücretsiz katmanı olanlar"), ("ucretli", "Ücretli API'ler"), ("yerel", "Yerel modeller")]
TEMALAR = ("sistem", "acik", "koyu", "gece")
MODLAR = {
    "plan": "sadece okur ve plan yapar",
    "sor": "her değişiklikten ve komuttan önce sorar",
    "duzenle": "dosyaları sormadan düzenler, komutları sorar",
    "oto": "riskli komutlar dışında sormaz",
}


def ev():
    return Path(os.environ.get("BORU_EV") or Path.home() / ".boru")


def guvenli_yaz(yol, metin):
    yol.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, gecici = tempfile.mkstemp(dir=yol.parent, prefix=".yaz-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(metin)
        os.replace(gecici, yol)
    except BaseException:
        if os.path.exists(gecici):
            os.unlink(gecici)
        raise


class Ayar:
    def __init__(self):
        self.yol = ev() / "ayar.json"
        self.veri = {"saglayici": "", "mod": "sor", "ogret": False, "projeler": [], "tema": "sistem", "saglayicilar": {}}
        self.uyari = ""
        try:
            okunan = json.loads(self.yol.read_text(encoding="utf-8"))
            if not isinstance(okunan, dict) or not isinstance(okunan.get("saglayicilar", {}), dict):
                raise ValueError
            self.veri.update(okunan)
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            self.uyari = f"{self.yol} okunamadı, varsayılan ayarlar kullanılıyor."
        if self.veri["mod"] not in MODLAR:
            self.veri["mod"] = "sor"
        if self.veri["tema"] not in TEMALAR:
            self.veri["tema"] = "sistem"

    def kaydet(self):
        guvenli_yaz(self.yol, json.dumps(self.veri, ensure_ascii=False, indent=2))

    def saglayici(self, kimlik):
        bilgi = dict(SAGLAYICILAR[kimlik])
        bilgi.update(self.veri["saglayicilar"].get(kimlik, {}))
        bilgi["kimlik"] = kimlik
        if bilgi.get("env") and os.environ.get(bilgi["env"]):
            bilgi["anahtar"] = os.environ[bilgi["env"]]
        return bilgi

    def hazir_mi(self, kimlik):
        if kimlik not in SAGLAYICILAR:
            return False
        s = self.saglayici(kimlik)
        return bool(s["model"] and s["adres"] and (not s.get("env") or s.get("anahtar") or kimlik == "ozel"))

    def ilk_saglayici(self):
        if self.veri["saglayici"] not in SAGLAYICILAR:
            self.veri["saglayici"] = next((k for k, s in SAGLAYICILAR.items()
                                           if s["model"] and os.environ.get(s.get("env") or "")), "")
        return self.veri["saglayici"]

    def degistir(self, kimlik, **alanlar):
        self.veri["saglayicilar"].setdefault(kimlik, {}).update(alanlar)
