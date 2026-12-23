import fnmatch
import json
import locale
import os
import re
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from .ayar import SAGLAYICILAR

ATLA = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env", "dist", "build",
        ".idea", ".vscode", ".next", "target", ".mypy_cache", ".pytest_cache", ".gradle", "vendor"}
GIZLI = ("*.pem", "*.key", "*.p12", "*.pfx", "*.keystore", "id_rsa*", "id_ed25519*", "id_ecdsa*",
         ".netrc", ".npmrc", ".pypirc", "credentials", "credentials.json", "secrets.*")
ORNEK = (".env.example", ".env.sample", ".env.template", ".env.ornek")
SERBEST = {"git status", "git status -s", "git diff --stat", "git log --oneline -10", "ls", "ls -la", "dir", "pwd"}
RISKLI = [
    (r"\brm\b|\brmdir\b|\bdel\b|\berase\b|\brd\b|remove-item|\bunlink\b|\bshred\b|-delete\b|\brimraf\b", "dosya siler"),
    (r"\bformat\b|\bmkfs|\bdd\b|\bdiskpart\b|\bfdisk\b", "disk üzerinde işlem yapar"),
    (r"\bsudo\b|\bsu\b|\brunas\b|\bdoas\b", "yönetici yetkisi ister"),
    (r"git\s+(.*\s)?(push|reset|clean|checkout|restore|rebase|filter-branch|stash|branch\s+-d)", "git geçmişini ya da uzak depoyu etkiler"),
    (r"\bcurl\b|\bwget\b|\biwr\b|\birm\b|invoke-webrequest|invoke-restmethod|\bssh\b|\bscp\b|\brsync\b|\bnc\b|\bftp\b", "ağa bağlanır"),
    (r"\bshutdown\b|\breboot\b|\bkill|\btaskkill\b|\breg\b|\bschtasks\b|\bcrontab\b|\bsystemctl\b|\bchmod\b|\bchown\b|\bicacls\b", "sistemi etkiler"),
    (r"\bpublish\b|\bdeploy\b|\btwine\b", "dışarıya yayınlar"),
    (r"drop\s+(table|database)|truncate\s+table|delete\s+from", "veritabanından siler"),
    (r"\beval\b|base64|-enc|\bfromhex\b", "içeriği gizlenmiş olabilir"),
    (r"\.env\b|\.ssh|\.boru|id_rsa|\.aws", "gizli bilgilere dokunur"),
    (r"(^|[\s=\"'>])(~|/(?!dev/null)\w|[a-z]:\\|\.\.[/\\])", "proje klasörünün dışına erişebilir"),
]


class AracHatasi(Exception):
    pass


def _alan(tip, aciklama):
    return {"type": tip, "description": aciklama}


def _tanim(ad, aciklama, alanlar, zorunlu):
    return {"type": "function", "function": {"name": ad, "description": aciklama, "parameters": {
        "type": "object", "properties": alanlar, "required": zorunlu}}}


OKUMA = [
    _tanim("read_file", "Read a text file from the project.", {
        "path": _alan("string", "Relative path"), "start": _alan("integer", "First line, from 1"),
        "limit": _alan("integer", "Number of lines")}, ["path"]),
    _tanim("search", "Search file contents with a regular expression. Returns path:line: text.", {
        "pattern": _alan("string", "Regular expression"), "glob": _alan("string", "File filter, e.g. *.py")}, ["pattern"]),
    _tanim("list_files", "List project files.", {"glob": _alan("string", "Filter, e.g. src/*.js")}, []),
]
YAZMA = [
    _tanim("edit_file", "Replace exact text in a file. 'old' must match one place only, so include enough context.", {
        "path": _alan("string", "Relative path"), "old": _alan("string", "Exact existing text"),
        "new": _alan("string", "Replacement"), "all": _alan("boolean", "Replace every match")}, ["path", "old", "new"]),
    _tanim("write_file", "Create or overwrite a file. Use append=true to add long content in parts.", {
        "path": _alan("string", "Relative path"), "content": _alan("string", "File content"),
        "append": _alan("boolean", "Add to the end")}, ["path", "content"]),
    _tanim("run", "Run a shell command in the project folder. No interactive input.", {
        "command": _alan("string", "Command"), "timeout": _alan("integer", "Seconds, default 60, max 600")}, ["command"]),
]
ADLAR = {t["function"]["name"] for t in OKUMA + YAZMA}


def gizli_mi(yol):
    ad = yol.name.lower()
    if ad in ORNEK:
        return False
    return ad == ".env" or ad.startswith(".env.") or any(fnmatch.fnmatch(ad, g) for g in GIZLI) or ".ssh" in yol.parts


def risk(komut):
    for desen, neden in RISKLI:
        if re.search(desen, komut, re.I):
            return neden
    return ""


def serbest_mi(komut):
    return komut.strip() in SERBEST


def coz(ham):
    if ham.startswith(b"\xef\xbb\xbf"):
        return ham[3:].decode("utf-8", "replace"), "utf-8-sig"
    try:
        return ham.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return ham.decode("cp1254"), "cp1254"
    except UnicodeDecodeError:
        return ham.decode("latin-1"), "latin-1"


def kisalt(metin, sinir):
    if len(metin) <= sinir:
        return metin
    bas = sinir * 2 // 5
    return f"{metin[:bas]}\n[... {len(metin) - sinir} karakter atlandı ...]\n{metin[-(sinir - bas):]}"


def soz_dizimi(yol, metin):
    try:
        if yol.suffix == ".py":
            compile(metin, yol.name, "exec", dont_inherit=True)
        elif yol.suffix == ".json":
            json.loads(metin)
    except SyntaxError as h:
        return f"SYNTAX ERROR line {h.lineno}: {h.msg}. Fix it."
    except ValueError as h:
        return f"INVALID: {h}. Fix it."
    return ""


class Araclar:
    def __init__(self, kok, yedek, sinir=12000):
        self.kok = Path(kok).resolve()
        self.yedek = yedek
        self.sinir = sinir
        self.dur = None

    def yol(self, ad, yazma=False):
        if not isinstance(ad, str) or not ad.strip() or "\0" in ad:
            raise AracHatasi("path is required")
        y = (self.kok / ad).resolve()
        if y != self.kok and self.kok not in y.parents:
            raise AracHatasi("Path is outside the project folder. Not allowed.")
        if yazma:
            if y == self.kok or y.is_dir():
                raise AracHatasi("That is a folder, not a file.")
            if ".git" in (p.lower() for p in y.relative_to(self.kok).parts):
                raise AracHatasi("Writing inside .git is not allowed.")
        return y

    def goreli(self, y):
        return y.relative_to(self.kok).as_posix()

    def gez(self):
        for kok, klasorler, dosyalar in os.walk(self.kok):
            klasorler[:] = sorted(k for k in klasorler if k not in ATLA and not k.endswith(".egg-info"))
            for d in sorted(dosyalar):
                yield Path(kok, d)

    def oku(self, y):
        if not y.is_file():
            raise AracHatasi(f"File not found: {self.goreli(y)}")
        if y.stat().st_size > 5_000_000:
            raise AracHatasi("File is larger than 5 MB. Use search or run.")
        ham = y.read_bytes()
        if b"\0" in ham[:8000]:
            raise AracHatasi("Binary file.")
        return coz(ham)

    def read_file(self, path, start=1, limit=400):
        y = self.yol(path)
        if y.is_dir():
            return self.list_files(self.goreli(y) + "/*")
        satirlar = self.oku(y)[0].splitlines()
        bas = max(int(start or 1), 1)
        secilen, boy = [], 0
        for s in satirlar[bas - 1:bas - 1 + max(int(limit or 400), 1)]:
            if boy + len(s) + 1 > self.sinir and secilen:
                break
            secilen.append(s[:self.sinir])
            boy += len(s) + 1
        son = bas + len(secilen) - 1
        if not secilen:
            return f"{self.goreli(y)}: {len(satirlar)} lines, nothing at line {bas}"
        ek = f"\n[continue with start={son + 1}]" if son < len(satirlar) else ""
        return f"{self.goreli(y)} lines {bas}-{son} of {len(satirlar)}\n" + "\n".join(secilen) + ek

    def _eslesir(self, y, glob):
        if not glob:
            return True
        ad = self.goreli(y)
        glob = glob.removeprefix("./")
        return any(fnmatch.fnmatch(ad, g) for g in (glob, glob.replace("**/", ""))) or fnmatch.fnmatch(y.name, glob)

    def search(self, pattern, glob=""):
        try:
            d = re.compile(pattern)
        except re.error:
            d = re.compile(re.escape(pattern))
        cikan, boy = [], 0
        for y in self.gez():
            if gizli_mi(y) or y.is_symlink() or not self._eslesir(y, glob):
                continue
            try:
                if y.stat().st_size > 1_000_000:
                    continue
                with open(y, "rb") as f:
                    if b"\0" in f.read(2000):
                        continue
                    f.seek(0)
                    for no, ham in enumerate(f, 1):
                        s = coz(ham)[0].rstrip()
                        if len(s) < 2000 and d.search(s):
                            satir = f"{self.goreli(y)}:{no}: {s.strip()[:200]}"
                            if boy + len(satir) > self.sinir or len(cikan) >= 100:
                                return "\n".join(cikan) + "\n[more matches not shown, narrow the search]"
                            cikan.append(satir)
                            boy += len(satir) + 1
            except OSError:
                continue
        return "\n".join(cikan) or "No match."

    def list_files(self, glob=""):
        cikan, boy, fazla = [], 0, 0
        for y in self.gez():
            if not self._eslesir(y, glob):
                continue
            ad = self.goreli(y)
            if fazla or boy + len(ad) > self.sinir // 2:
                fazla += 1
                continue
            cikan.append(ad)
            boy += len(ad) + 1
        if fazla:
            cikan.append(f"[{fazla} more files]")
        return "\n".join(cikan) or "No files."

    def hazirla(self, ad, arg):
        y = self.yol(arg.get("path"), yazma=True)
        eski, kod = self.oku(y) if y.exists() else ("", "utf-8")
        if ad == "write_file":
            yeni = arg.get("content")
            if not isinstance(yeni, str):
                raise AracHatasi("content is required")
            if yeni.startswith("[kısaltıldı"):
                raise AracHatasi("That is a placeholder. Send the real content.")
            if "\r\n" in eski:
                yeni = re.sub(r"\r?\n", "\r\n", yeni)
            return y, eski, eski + yeni if arg.get("append") else yeni, kod
        if not y.exists():
            raise AracHatasi(f"File not found: {self.goreli(y)}. Use write_file to create it.")
        bul, koy = arg.get("old"), arg.get("new")
        if not isinstance(bul, str) or not isinstance(koy, str) or not bul:
            raise AracHatasi("old and new are required")
        if bul == koy:
            raise AracHatasi("old and new are the same")
        crlf = "\r\n" in eski
        duz = eski.replace("\r\n", "\n")
        bul, koy = bul.replace("\r\n", "\n"), koy.replace("\r\n", "\n")
        adet = duz.count(bul)
        if adet == 0:
            aralik = self._bosluk_farkiyla(duz, bul)
            if not aralik:
                raise AracHatasi("'old' text not found. Read the file again and copy the exact text.")
            yeni = duz[:aralik[0]] + koy.rstrip("\n") + duz[aralik[1]:]
        elif adet > 1 and not arg.get("all"):
            raise AracHatasi(f"'old' matches {adet} places. Add more surrounding lines or set all=true.")
        else:
            yeni = duz.replace(bul, koy)
        return y, eski, yeni.replace("\n", "\r\n") if crlf else yeni, kod

    @staticmethod
    def _bosluk_farkiyla(metin, bul):
        hedef = [s.rstrip() for s in bul.strip("\n").split("\n")]
        if not any(hedef):
            return None
        satirlar = metin.split("\n")
        yerler = [i for i in range(len(satirlar) - len(hedef) + 1)
                  if [s.rstrip() for s in satirlar[i:i + len(hedef)]] == hedef]
        if len(yerler) != 1:
            return None
        bas = sum(len(s) + 1 for s in satirlar[:yerler[0]])
        return bas, bas + len("\n".join(satirlar[yerler[0]:yerler[0] + len(hedef)]))

    def uygula(self, y, yeni, kod):
        try:
            ham = yeni.encode(kod)
        except UnicodeEncodeError:
            ham = yeni.encode("utf-8")
        self.yedek.once(y)
        try:
            y.parent.mkdir(parents=True, exist_ok=True)
            with open(y, "wb") as f:
                f.write(ham)
        finally:
            self.yedek.sonra(y)
        return f"OK: {self.goreli(y)} ({len(yeni.splitlines())} lines). {soz_dizimi(y, yeni)}".strip()

    def run(self, command, timeout=60):
        sure = min(max(int(timeout or 60), 1), 600)
        ortam = {k: v for k, v in os.environ.items()
                 if k not in {s.get("env") for s in SAGLAYICILAR.values()}}
        ortam.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", GIT_PAGER="cat", PAGER="cat", GIT_TERMINAL_PROMPT="0")
        win = os.name == "nt"
        with tempfile.TemporaryFile() as f:
            p = subprocess.Popen(command, shell=True, cwd=self.kok, stdin=subprocess.DEVNULL, stdout=f,
                                 stderr=subprocess.STDOUT, env=ortam, start_new_session=not win)
            durum = ""
            try:
                self._bekle(p, sure)
                durum = f"exit code {p.returncode}"
            except subprocess.TimeoutExpired:
                self._bitir(p, win)
                durum = f"stopped after {sure}s (timeout)"
            except BaseException:
                self._bitir(p, win)
                raise
            boy = f.seek(0, 2)
            pay = self.sinir * 4
            f.seek(0)
            ham = f.read(pay)
            if boy > pay:
                f.seek(max(pay, boy - pay))
                ham += b"\n[...]\n" + f.read()
        return f"{durum}\n{kisalt(self._komut_coz(ham, win).strip(), self.sinir)}".strip()

    def _bekle(self, p, sure):
        if self.dur is None:
            p.wait(sure)
            return
        son = time.monotonic() + sure
        while True:
            try:
                p.wait(0.2)
                return
            except subprocess.TimeoutExpired:
                if self.dur.is_set():
                    raise KeyboardInterrupt from None
                if time.monotonic() > son:
                    raise

    @staticmethod
    def _komut_coz(ham, win):
        kodlama = "utf-8"
        try:
            return ham.decode("utf-8")
        except UnicodeDecodeError:
            if win:
                import ctypes
                kodlama = f"cp{ctypes.windll.kernel32.GetOEMCP()}"
            else:
                kodlama = locale.getpreferredencoding(False)
        return ham.decode(kodlama, "replace")

    @staticmethod
    def _bitir(p, win):
        try:
            if win:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            p.kill()
        p.wait()
