import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Sahte:
    def __init__(self, adimlar):
        self.adimlar = list(adimlar)
        self.istekler = []
        disari = self

        class Isleyici(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _yolla(self, kod, govde, basliklar=()):
                self.send_response(kod)
                for k, v in basliklar:
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(govde)))
                self.end_headers()
                self.wfile.write(govde)

            def do_GET(self):
                if self.path.endswith("/api/tags"):
                    self._yolla(200, b'{"models":[{"name":"qwen-test:7b"}]}')
                else:
                    self._yolla(200, b'{"data":[{"id":"models/test-1"},{"id":"whisper-x"}]}')

            def do_POST(self):
                govde = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                disari.istekler.append((self.path, dict(self.headers), govde))
                adim = disari.adimlar.pop(0)
                if callable(adim):
                    adim = adim(govde)
                if isinstance(adim, tuple):
                    kod, mesaj, basliklar = adim
                    return self._yolla(kod, json.dumps({"error": {"message": mesaj}}).encode(), basliklar)
                self._yolla(200, BICIM[self.path.rsplit("/", 1)[-1]](adim))

        self.sunucu = ThreadingHTTPServer(("127.0.0.1", 0), Isleyici)
        self.adres = f"http://127.0.0.1:{self.sunucu.server_port}"
        threading.Thread(target=self.sunucu.serve_forever, daemon=True).start()

    def kapat(self):
        self.sunucu.shutdown()
        self.sunucu.server_close()


def _sse(olaylar):
    return b"".join(b"data: " + json.dumps(o, ensure_ascii=False).encode() + b"\n\n" for o in olaylar)


def openai(a):
    if a.get("hata"):
        return _sse([{"choices": [{"delta": {"reasoning": "..."}}]}, {"error": a["hata"]}])
    o = [{"choices": [{"delta": {"content": p}}]} for p in a.get("metin", "").splitlines(True)]
    for i, (ad, arg) in enumerate(a.get("arac", [])):
        ham = arg if isinstance(arg, str) else json.dumps(arg, ensure_ascii=False)
        ilk = {"index": i, "id": f"c{id(a)}{i}", "type": "function", "function": {"name": ad, "arguments": ""}}
        if a.get("imza") and i == 0:
            ilk["extra_content"] = {"google": {"thought_signature": a["imza"]}}
        o.append({"choices": [{"delta": {"tool_calls": [ilk]}}]})
        for j in range(0, len(ham), 7):
            o.append({"choices": [{"delta": {"tool_calls": [{"index": i, "function": {"arguments": ham[j:j + 7]}}]}}]})
    o.append({"choices": [{"delta": {}, "finish_reason": a.get("bitis", "stop")}]})
    o.append({"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 10}})
    return _sse(o) + b"data: [DONE]\n\n"


def anthropic(a):
    o = [{"type": "message_start", "message": {"usage": {"input_tokens": 100}}}]
    n = 0
    if a.get("dusunce"):
        o += [{"type": "content_block_start", "index": n, "content_block": {"type": "thinking", "thinking": ""}},
              {"type": "content_block_delta", "index": n, "delta": {"type": "thinking_delta", "thinking": a["dusunce"]}},
              {"type": "content_block_delta", "index": n, "delta": {"type": "signature_delta", "signature": "imza"}}]
        n += 1
    if a.get("metin"):
        o += [{"type": "content_block_start", "index": n, "content_block": {"type": "text", "text": ""}},
              {"type": "content_block_delta", "index": n, "delta": {"type": "text_delta", "text": a["metin"]}}]
        n += 1
    for ad, arg in a.get("arac", []):
        o += [{"type": "content_block_start", "index": n, "content_block": {"type": "tool_use", "id": f"t{id(a)}{n}", "name": ad, "input": {}}},
              {"type": "content_block_delta", "index": n, "delta": {"type": "input_json_delta", "partial_json": json.dumps(arg)}}]
        n += 1
    o += [{"type": "message_delta", "delta": {"stop_reason": a.get("bitis", "end_turn")}, "usage": {"output_tokens": 9}}, {"type": "message_stop"}]
    return _sse(o)


def ollama(a):
    o = [{"message": {"role": "assistant", "content": a.get("metin", ""),
                      "tool_calls": [{"function": {"name": ad, "arguments": arg}} for ad, arg in a.get("arac", [])]}},
         {"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop", "prompt_eval_count": 50, "eval_count": 5}]
    return b"".join(json.dumps(x).encode() + b"\n" for x in o)


BICIM = {"completions": openai, "messages": anthropic, "chat": ollama}
