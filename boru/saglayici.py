import json
import re
import time
import urllib.error
import urllib.request

from . import SURUM


class ApiHatasi(Exception):
    def __init__(self, mesaj, kod=0, ayrinti=""):
        super().__init__(mesaj)
        self.kod = kod
        self.ayrinti = ayrinti


class _Yonlendirme(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_acicilar = {}


def _ac(istek, sure, yerel):
    if yerel not in _acicilar:
        vekil = [urllib.request.ProxyHandler({})] if yerel else []
        _acicilar[yerel] = urllib.request.build_opener(_Yonlendirme, *vekil)
    return _acicilar[yerel].open(istek, timeout=sure)


def _basliklar(s):
    b = {"Content-Type": "application/json", "User-Agent": f"boru-code/{SURUM}"}
    anahtar = s.get("anahtar")
    if s["bicim"] == "anthropic":
        b["anthropic-version"] = "2023-06-01"
        if anahtar:
            b["x-api-key"] = anahtar
    elif anahtar:
        b["Authorization"] = f"Bearer {anahtar}"
    return b


def _bekleme(hata):
    deger = hata.headers.get("retry-after") if hata.headers else None
    try:
        return max(0.0, float(deger))
    except (TypeError, ValueError):
        return None


def _hata_metni(govde):
    try:
        v = json.loads(govde)
        if isinstance(v, list) and v:
            v = v[0]
        h = v.get("error", v)
        if isinstance(h, dict):
            return str(h.get("message") or h)
        return str(h)
    except (ValueError, AttributeError):
        return govde[:300]


def _hata_kodu(h):
    return str(h.get("code") or "") if isinstance(h, dict) else ""


def _aciklama(kod, metin, s):
    if kod in (401, 403):
        return f"{s['ad']} anahtarı kabul etmedi. /saglayici ile yeniden gir. ({metin[:200]})"
    if kod == 404:
        return f"Model ya da adres bulunamadı: {s.get('model')}. /model ile başka model seç. ({metin[:200]})"
    if kod == 413:
        return f"İstek bu model için çok büyük. ({metin[:200]})"
    if kod == 429:
        return f"{s['ad']} kullanım sınırına takıldın. ({metin[:300]})"
    return f"{s['ad']} hatası {kod}: {metin[:400]}"


def istek(s, yol, govde=None, bildir=None, sure=180, tekrar=True):
    veri = json.dumps(govde).encode() if govde is not None else None
    adres = s["adres"].rstrip("/") + yol
    if not adres.startswith(("http://", "https://")):
        raise ApiHatasi(f"Adres http:// ya da https:// ile başlamalı: {adres}")
    deneme = 0
    while True:
        try:
            return _ac(urllib.request.Request(adres, data=veri, headers=_basliklar(s)), sure, s["tur"] == "yerel")
        except urllib.error.HTTPError as h:
            ham = h.read(20000).decode("utf-8", "replace")
            metin = _hata_metni(ham)
            try:
                hata_kodu = _hata_kodu(json.loads(ham).get("error"))
            except (ValueError, AttributeError):
                hata_kodu = ""
            sn = _bekleme(h)
            h.close()
            gecici = h.code in (408, 429, 500, 502, 503, 504, 529)
            if not gecici or not tekrar or deneme >= 4 or (sn or 0) > 90:
                raise ApiHatasi(_aciklama(h.code, metin, s), h.code, f"{metin} {hata_kodu}".strip()) from None
            sn = sn if sn is not None else min(30, 2 ** (deneme + 1))
            neden = "kullanım sınırı" if h.code == 429 else f"sunucu hatası {h.code}"
        except (urllib.error.URLError, OSError) as h:
            if s["tur"] == "yerel":
                raise ApiHatasi(f"{s['ad']} çalışmıyor gibi görünüyor: {s['adres']}. Programı aç ve tekrar dene.") from None
            if not tekrar or deneme >= 2:
                raise ApiHatasi(f"{s['ad']} sunucusuna ulaşılamadı: {getattr(h, 'reason', h)}") from None
            sn, neden = 2 ** (deneme + 1), "bağlantı koptu"
        deneme += 1
        if bildir:
            bildir(neden, sn)
        time.sleep(sn)
        if bildir:
            bildir("", 0)


def modeller(s):
    if s["bicim"] == "ollama":
        with istek(s, "/api/tags", sure=10, tekrar=False) as y:
            return sorted(m["name"] for m in json.load(y).get("models", []))
    yol = "/models?limit=1000" if s["bicim"] == "anthropic" else "/models"
    with istek(s, yol, sure=20, tekrar=False) as y:
        liste = json.load(y).get("data", [])
    adlar = [str(m.get("id", "")).removeprefix("models/") for m in liste]
    disla = re.compile(r"whisper|tts|embed|image|audio|guard|orpheus|moderation|dall|sora|veo|imagen|realtime|transcribe|video", re.I)
    return sorted({a for a in adlar if a and not disla.search(a)})


def _sse(yanit):
    for satir in yanit:
        satir = satir.strip()
        if not satir.startswith(b"data:"):
            continue
        parca = satir[5:].strip()
        if parca == b"[DONE]":
            return
        if parca:
            try:
                yield json.loads(parca)
            except ValueError:
                continue


def _cagri(kimlik, ad, arg):
    return {"id": kimlik, "type": "function", "function": {"name": ad, "arguments": arg}}


def _openai_mesajlari(s, mesajlar):
    cikan = []
    for m in mesajlar:
        temiz = {k: v for k, v in m.items() if not k.startswith("_")}
        if m.get("tool_calls"):
            cagrilar = []
            for i, c in enumerate(m["tool_calls"]):
                c = dict(c)
                if s["kimlik"] != "gemini":
                    c.pop("extra_content", None)
                elif m.get("_kaynak") != "gemini" and i == 0:
                    c["extra_content"] = {"google": {"thought_signature": "skip_thought_signature_validator"}}
                cagrilar.append(c)
            temiz["tool_calls"] = cagrilar
        cikan.append(temiz)
    return cikan


def _openai(s, sistem, mesajlar, araclar, yaz, bildir):
    govde = {
        "model": s["model"], "stream": True,
        "messages": [{"role": "system", "content": sistem}] + _openai_mesajlari(s, mesajlar),
        s.get("cikti_alani", "max_tokens"): s["cikti"],
    }
    if araclar:
        govde["tools"] = araclar
    if s.get("kullanim"):
        govde["stream_options"] = {"include_usage": True}
    metin, cagrilar, bitis, kullanim = [], {}, "", None
    with istek(s, "/chat/completions", govde, bildir) as yanit:
        for olay in _sse(yanit):
            if olay.get("error"):
                h = olay["error"]
                ileti = h.get("message", str(h)) if isinstance(h, dict) else str(h)
                raise ApiHatasi(f"{s['ad']}: {ileti[:400]}", 400, f"{ileti} {_hata_kodu(h)}".strip())
            u = olay.get("usage")
            if u:
                kullanim = (u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0)
            for secim in olay.get("choices") or []:
                d = secim.get("delta") or {}
                if d.get("reasoning_content") or d.get("reasoning"):
                    yaz("", True)
                if d.get("content"):
                    metin.append(d["content"])
                    yaz(d["content"], False)
                for c in d.get("tool_calls") or []:
                    f = c.get("function") or {}
                    no = c.get("index")
                    if no is None:
                        no = len(cagrilar) if f.get("name") else max(len(cagrilar) - 1, 0)
                    elif no in cagrilar and c.get("id") and f.get("name") and cagrilar[no]["id"] != c["id"]:
                        no = len(cagrilar)
                    k = cagrilar.setdefault(no, _cagri("", "", ""))
                    if c.get("id"):
                        k["id"] = c["id"]
                    if f.get("name"):
                        k["function"]["name"] = f["name"]
                    if f.get("arguments"):
                        k["function"]["arguments"] += f["arguments"]
                    if c.get("extra_content"):
                        k["extra_content"] = c["extra_content"]
                    yaz("", True)
                bitis = secim.get("finish_reason") or bitis
    return "".join(metin), list(cagrilar.values()), bitis, kullanim, None


def _anthropic_mesajlari(mesajlar):
    cikan = []

    def ekle(rol, bloklar):
        if not bloklar:
            return
        if cikan and cikan[-1]["role"] == rol:
            cikan[-1]["content"].extend(bloklar)
        else:
            cikan.append({"role": rol, "content": bloklar})

    for m in mesajlar:
        if m["role"] == "tool":
            ekle("user", [{"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"] or "(boş)"}])
        elif m["role"] == "assistant":
            b = list(m.get("_dusunce") or []) if m.get("_kaynak") == "anthropic" else []
            if (m.get("content") or "").strip():
                b.append({"type": "text", "text": m["content"]})
            for c in m.get("tool_calls") or []:
                try:
                    girdi = json.loads(c["function"]["arguments"] or "{}")
                except ValueError:
                    girdi = {}
                b.append({"type": "tool_use", "id": c["id"], "name": c["function"]["name"],
                          "input": girdi if isinstance(girdi, dict) else {}})
            ekle("assistant", b)
        else:
            ekle("user", [{"type": "text", "text": m["content"]}])
    if cikan:
        cikan[-1]["content"][-1] = dict(cikan[-1]["content"][-1], cache_control={"type": "ephemeral"})
    return cikan


def _anthropic(s, sistem, mesajlar, araclar, yaz, bildir):
    govde = {
        "model": s["model"], "stream": True, "max_tokens": s["cikti"],
        "system": [{"type": "text", "text": sistem, "cache_control": {"type": "ephemeral"}}],
        "messages": _anthropic_mesajlari(mesajlar),
    }
    if araclar:
        govde["tools"] = [{"name": a["function"]["name"], "description": a["function"]["description"],
                           "input_schema": a["function"]["parameters"]} for a in araclar]
    bloklar, bitis, giren, cikan = {}, "", 0, 0
    with istek(s, "/messages", govde, bildir) as yanit:
        for o in _sse(yanit):
            t = o.get("type")
            if t == "error":
                ileti = o.get("error", {}).get("message", "bilinmeyen hata")
                raise ApiHatasi(f"{s['ad']}: {ileti[:400]}", 400, ileti)
            if t == "message_start":
                u = o["message"].get("usage", {})
                giren = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            elif t == "content_block_start":
                bloklar[o["index"]] = dict(o["content_block"])
                if o["content_block"]["type"] == "tool_use":
                    bloklar[o["index"]]["_json"] = ""
                    yaz("", True)
            elif t == "content_block_delta":
                b, d = bloklar[o["index"]], o["delta"]
                if d["type"] == "text_delta":
                    b["text"] = b.get("text", "") + d["text"]
                    yaz(d["text"], False)
                elif d["type"] == "input_json_delta":
                    b["_json"] += d["partial_json"]
                elif d["type"] == "thinking_delta":
                    b["thinking"] = b.get("thinking", "") + d["thinking"]
                    yaz("", True)
                elif d["type"] == "signature_delta":
                    b["signature"] = d["signature"]
            elif t == "message_delta":
                bitis = o["delta"].get("stop_reason") or bitis
                cikan = o.get("usage", {}).get("output_tokens") or cikan
    sirali = [bloklar[i] for i in sorted(bloklar)]
    metin = "".join(b.get("text", "") for b in sirali if b["type"] == "text")
    cagrilar = [_cagri(b["id"], b["name"], b["_json"] or "{}") for b in sirali if b["type"] == "tool_use"]
    dusunce = [b for b in sirali if b["type"] in ("thinking", "redacted_thinking")]
    return metin, cagrilar, "length" if bitis == "max_tokens" else bitis, (giren, cikan), dusunce


def _ollama_mesajlari(mesajlar):
    adlar, cikan = {}, []
    for m in mesajlar:
        if m["role"] == "tool":
            cikan.append({"role": "tool", "tool_name": adlar.get(m["tool_call_id"], ""), "content": m["content"]})
            continue
        y = {"role": m["role"], "content": m.get("content") or ""}
        if m.get("tool_calls"):
            y["tool_calls"] = []
            for c in m["tool_calls"]:
                adlar[c["id"]] = c["function"]["name"]
                try:
                    arg = json.loads(c["function"]["arguments"] or "{}")
                except ValueError:
                    arg = {}
                y["tool_calls"].append({"function": {"name": c["function"]["name"], "arguments": arg}})
        cikan.append(y)
    return cikan


def _ollama(s, sistem, mesajlar, araclar, yaz, bildir):
    govde = {
        "model": s["model"], "stream": True,
        "messages": [{"role": "system", "content": sistem}] + _ollama_mesajlari(mesajlar),
        "options": {"num_ctx": s["baglam"] + s["cikti"], "num_predict": s["cikti"]},
    }
    if araclar:
        govde["tools"] = araclar
    metin, cagrilar, bitis, kullanim = [], [], "", None
    try:
        yanit = istek(s, "/api/chat", govde, bildir, sure=900)
    except ApiHatasi as h:
        if "does not support tools" not in h.ayrinti:
            raise
        raise ApiHatasi(f"{s['model']} araç kullanmayı desteklemiyor. /model ile araç destekli bir model seç.", 400) from None
    with yanit:
        for satir in yanit:
            try:
                o = json.loads(satir)
            except ValueError:
                continue
            if o.get("error"):
                raise ApiHatasi(f"Ollama: {o['error']}", 400, str(o["error"]))
            m = o.get("message") or {}
            if m.get("thinking"):
                yaz("", True)
            if m.get("content"):
                metin.append(m["content"])
                yaz(m["content"], False)
            for c in m.get("tool_calls") or []:
                f = c.get("function") or {}
                cagrilar.append(_cagri(f"o{time.time_ns()}{len(cagrilar)}", f.get("name", ""),
                                       json.dumps(f.get("arguments") or {}, ensure_ascii=False)))
            if o.get("done"):
                bitis = o.get("done_reason", "stop")
                kullanim = (o.get("prompt_eval_count") or 0, o.get("eval_count") or 0)
    return "".join(metin), cagrilar, bitis, kullanim, None


def _nesneler(metin):
    cozucu, i = json.JSONDecoder(), 0
    while (i := metin.find("{", i)) >= 0:
        try:
            nesne, son = cozucu.raw_decode(metin, i)
        except ValueError:
            i += 1
            continue
        yield nesne
        i = son


def metinden_cagri(metin, adlar):
    ozu = re.sub(r"<think>.*?</think>", "", metin, flags=re.S).strip()
    if "<tool_call>" in ozu:
        ozu = "\n".join(re.findall(r"<tool_call>(.*?)(?:</tool_call>|$)", ozu, re.S))
    else:
        cit = re.fullmatch(r"```(?:json)?\s*(.*?)```", ozu, re.S)
        ozu = cit.group(1) if cit else ozu
        if not ozu.lstrip().startswith(("{", "[")):
            return []
    cagrilar = []
    for n in _nesneler(ozu):
        arg = n.get("arguments", n.get("parameters"))
        if isinstance(arg, str):
            try:
                arg = json.loads(arg)
            except ValueError:
                continue
        if n.get("name") in adlar and isinstance(arg, dict):
            cagrilar.append(_cagri(f"m{time.time_ns()}{len(cagrilar)}", n["name"], json.dumps(arg, ensure_ascii=False)))
    return cagrilar


def sor(s, sistem, mesajlar, araclar, yaz, bildir=None):
    islev = {"openai": _openai, "anthropic": _anthropic, "ollama": _ollama}[s["bicim"]]
    try:
        metin, cagrilar, bitis, kullanim, dusunce = islev(s, sistem, mesajlar, araclar, yaz, bildir)
    except (OSError, urllib.error.URLError) as h:
        raise ApiHatasi(f"{s['ad']} bağlantısı yanıt sırasında koptu: {h}") from None
    if not cagrilar and metin and (s["tur"] == "yerel" or s["kimlik"] == "ozel"):
        cagrilar = metinden_cagri(metin, {a["function"]["name"] for a in araclar or []})
        if cagrilar:
            metin = ""
    for i, c in enumerate(cagrilar):
        c["id"] = c["id"] or f"b{time.time_ns()}{i}"
    mesaj = {"role": "assistant", "content": metin, "_kaynak": s["kimlik"]}
    if cagrilar:
        mesaj["tool_calls"] = cagrilar
    if dusunce:
        mesaj["_dusunce"] = dusunce
    return mesaj, bitis, kullanim
