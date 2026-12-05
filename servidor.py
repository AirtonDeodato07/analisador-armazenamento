"""
Servidor local do dashboard (só escuta em 127.0.0.1).

Toda chamada /api exige o token aleatório gerado a cada execução, então outros
sites abertos no navegador não conseguem apagar nada.
"""
from __future__ import annotations

import ctypes
import html as htmlmod
import json
import os
import queue
import secrets
import shutil
import stat
import string
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import gdrive
import motor

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "dashboard_template.html"
HISTORY = HERE / "relatorios" / "historico.json"


# ---------------------------------------------------------------- operações de arquivo
def _protected_set():
    s = {motor.L(p) for p in (motor.HOME, motor.LOCAL, motor.ROAMING, motor.LOCALLOW, motor.PROGDATA, motor.PF,
                              motor.PF86, motor.DOWNLOADS, motor.DOCUMENTS, os.path.dirname(motor.HOME),
                              os.path.join(motor.HOME, "Desktop"), os.path.join(motor.HOME, "Pictures"),
                              os.path.join(motor.HOME, "Videos"), os.path.join(motor.HOME, "Music"),
                              os.path.join(motor.LOCAL, "Packages"), os.path.join(motor.LOCAL, "Programs"),
                              *motor.USER_FOLDERS)}  # local real, mesmo se movidas para D:\ ou para o OneDrive
    return s | motor.TEMP_DIRS


PROTECTED = _protected_set()
# pastas em que nada pode ser apagado, nem dentro delas
_SD = motor.SYSDRIVE
PROTECTED_TREES = {motor.L(p) for p in (
    motor.WINDIR, os.path.join(_SD, "Recovery"), os.path.join(_SD, "Boot"), os.path.join(_SD, "EFI"),
    os.path.join(motor.PF, "WindowsApps"), os.path.join(motor.PF, "Windows Defender"),
    os.path.join(motor.PF86, "Windows Defender"), os.path.join(motor.PF, "Common Files", "microsoft shared"),
    os.path.join(motor.PROGDATA, "Microsoft"),
)}
# dentro de ProgramData\Microsoft só logs e relatórios de erro podem sair
_TREE_ALLOWED_SEGMENTS = {"logs", "log", "wer"}
PROTECTED_EXTRA = {motor.L(p) for p in (
    os.path.join(os.path.dirname(motor.HOME), "Default"), os.path.join(os.path.dirname(motor.HOME), "Public"),
    os.path.join(motor.PF, "Common Files"), os.path.join(motor.PF86, "Common Files"),
)}


def _long_path(path: str) -> str:
    """Troca nomes curtos 8.3 (C:\\PROGRA~1) pelo nome completo."""
    if sys.platform != "win32" or "~" not in path:
        return path
    try:
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetLongPathNameW(path, buf, len(buf))
        return buf.value if 0 < n < len(buf) else path
    except Exception:  # noqa: BLE001
        return path


def _protected_one(pl: str) -> str | None:
    drive, rest = os.path.splitdrive(pl)
    if not rest.strip(os.sep):
        return "não é permitido apagar a raiz de um disco"
    for t in PROTECTED_TREES:
        if pl == t or pl.startswith(t + os.sep):
            if t != motor.L(os.path.join(motor.PROGDATA, "Microsoft")) or pl == t or not (
                    _TREE_ALLOWED_SEGMENTS & set(pl[len(t) + 1:].split(os.sep))):
                return "pasta do Windows ou do sistema"
    if pl in PROTECTED or pl in PROTECTED_EXTRA:
        return "pasta essencial do sistema ou do usuário"
    # apagar uma pasta "mãe" apagaria junto as pastas protegidas que estão dentro dela
    for x in PROTECTED | PROTECTED_EXTRA | PROTECTED_TREES:
        if x.startswith(pl + os.sep):
            return "contém pastas essenciais do sistema ou do usuário"
    if os.path.basename(pl) in motor.SYSTEM_MEM or "$recycle.bin" in pl or "system volume information" in pl:
        return "arquivo do sistema"
    here = motor.L(str(HERE))
    if pl == here or pl.startswith(here + os.sep) or here.startswith(pl + os.sep):
        return "pasta do próprio analisador"
    return None


def protected(path: str) -> str | None:
    if not isinstance(path, str) or not path or not os.path.isabs(path):
        return "caminho inválido"
    # só caminhos comuns de disco local: nada de \\?\, \\.\, rede (\\servidor\) ou fluxos alternativos (arq:fluxo)
    if path.startswith(("\\\\", "//")) or ":" in path[2:] or "\0" in path:
        return "caminho não suportado"
    if not os.path.splitdrive(path)[0]:
        return "caminho inválido"
    pl = motor.L(_long_path(os.path.abspath(path)))
    why = _protected_one(pl)
    if why:
        return why
    # se for um atalho de pasta (junction/link), confere também para onde ele aponta
    try:
        real = motor.L(os.path.realpath(path))
    except (OSError, ValueError):
        real = pl
    if real != pl and not real.startswith("\\\\"):
        why = _protected_one(real)
        if why:
            return why + " (atalho)"
    return None


def _is_link(path: str) -> bool:
    try:
        st = os.stat(path, follow_symlinks=False)
    except OSError:
        return False
    return os.path.islink(path) or bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def path_size(path: str) -> int:
    try:
        st = os.stat(path, follow_symlinks=False)
    except OSError:
        return 0
    if not stat.S_ISDIR(st.st_mode):
        return st.st_size
    total = 0
    stack = [path]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_symlink():
                            continue
                        s = e.stat(follow_symlinks=False)
                        if getattr(s, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                            continue
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        else:
                            total += s.st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total


if sys.platform == "win32":
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", ctypes.c_uint), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


def to_recycle_bin(path: str):
    if sys.platform != "win32":
        raise RuntimeError("Lixeira só disponível no Windows")
    op = SHFILEOPSTRUCTW()
    op.wFunc = 3  # FO_DELETE
    op.pFrom = path + "\0"
    op.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400  # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
    res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if res != 0 or op.fAnyOperationsAborted:
        raise RuntimeError(f"o Windows recusou (código {res}); o arquivo pode estar em uso")


def delete_permanent(path: str):
    def onerror(func, p, exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass  # em uso: fica para trás, o resto é apagado
    if _is_link(path) and os.path.isdir(path):
        os.rmdir(path)  # junction/link de pasta: remove só o atalho, nunca o destino
        return
    if os.path.isdir(path) and not os.path.islink(path):
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=onerror)
        else:
            shutil.rmtree(path, onerror=onerror)
    else:
        try:
            os.remove(path)
        except PermissionError:
            os.chmod(path, stat.S_IWRITE)
            os.remove(path)


def delete_sent(src: str, sent: list[str], recycle: bool = False):
    """Apaga só os arquivos que foram enviados e conferidos; depois remove as pastas que ficaram vazias.
    Arquivos novos criados durante o envio, ou que não foram enviados, ficam onde estão.
    Com recycle=True vão para a Lixeira (dá para recuperar se a sincronização do Drive falhar)."""
    if recycle and sys.platform == "win32":
        if os.path.isdir(src) and not _is_link(src):
            try:
                now = set(map(os.path.normcase, gdrive.list_files(src)[0]))
            except OSError:
                now = None
            if now is not None and now <= set(map(os.path.normcase, sent)):
                to_recycle_bin(src)  # tudo foi enviado: a pasta inteira vai para a Lixeira, fácil de restaurar
                return
            for i in range(0, len(sent), 200):
                to_recycle_bin("\0".join(sent[i:i + 200]))
        else:
            to_recycle_bin(src)
            return
        sent = []
    for f in sent:
        try:
            os.remove(f)
        except PermissionError:
            try:
                os.chmod(f, stat.S_IWRITE)
                os.remove(f)
            except OSError:
                pass
        except OSError:
            pass
    if os.path.isdir(src) and not os.path.islink(src):
        for d, _, _ in sorted(os.walk(src), key=lambda x: len(x[0]), reverse=True):
            try:
                os.rmdir(d)  # só remove se estiver vazia
            except OSError:
                pass


def empty_recycle_bin():
    if sys.platform == "win32":
        ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x1 | 0x2 | 0x4)


def drives():
    out = []
    for letter in string.ascii_uppercase:
        p = f"{letter}:\\"
        if os.path.exists(p):
            try:
                u = shutil.disk_usage(p)
                out.append({"path": p, "total": u.total, "free": u.free})
            except OSError:
                pass
    return out


# ---------------------------------------------------------------- estado do aplicativo
class App:
    def __init__(self, root: str):
        self.lock = threading.Lock()
        self.root = os.path.abspath(root)
        self.status = "idle"
        self.progress = {}
        self.error = None
        self.data_json = b"null"
        self.r = None
        self.programs = None
        self.root_owner = {}
        self.cancel_scan = False
        self.freed = 0
        self.drive = gdrive.DriveAPI()
        self.jobs = {}
        self.jobs_lock = threading.Lock()
        self.job_q = queue.Queue()
        threading.Thread(target=self._job_worker, daemon=True).start()

    # -- varredura
    def start_scan(self, root=None):
        with self.lock:
            if self.status == "scanning":
                return False
            if root:
                self.root = os.path.abspath(root)
            if not os.path.isdir(self.root):
                self.status = "error"
                self.error = f"O disco ou a pasta {self.root} não existe ou não está acessível. Escolha outro disco no topo da tela."
                return True
            self.status = "scanning"
            self.error = None
            self.cancel_scan = False
            self.progress = {"files": 0, "bytes": 0, "dir": self.root, "seconds": 0, "phase": "Identificando programas"}
        threading.Thread(target=self._scan, daemon=True).start()
        return True

    def _scan(self):
        try:
            P = motor.detect_programs()
            self.progress["phase"] = "Lendo arquivos"

            def prog(files, size, d, secs):
                self.progress.update(files=files, bytes=size, dir=d, seconds=round(secs))

            r = motor.scan(self.root, P, progress=prog, cancel=lambda: self.cancel_scan)
            self.progress["phase"] = "Procurando arquivos duplicados"
            dups = motor.find_duplicates(r.pop("dup_cand"), cancel=lambda: self.cancel_scan)
            try:
                disk = shutil.disk_usage(self.root)
            except OSError:
                disk = None
            hist = []
            try:
                hist = json.loads(HISTORY.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            prev = next((h for h in reversed(hist) if h.get("root") == self.root), None)
            data = motor.build_data(r, P, disk, prev, dups)
            hist.append(motor.history_entry(r, disk))
            try:
                HISTORY.parent.mkdir(exist_ok=True)
                HISTORY.write_text(json.dumps(hist[-50:], ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
            owner = {motor.L(p): P.items[pid]["name"] for p, pid in P.root_list}
            with self.lock:
                self.r, self.programs, self.root_owner = r, P, owner
                self.data_json = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
                self.status = "ready"
                self.freed = 0
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            with self.lock:
                self.status = "error"
                self.error = str(e)

    # -- listagem ao vivo (gerenciador de arquivos)
    def list_dir(self, path: str):
        path = os.path.abspath(path)
        fs = self.r["folder_size"] if self.r else {}
        out = []
        with os.scandir(path) as it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                    link = e.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
                    is_dir = e.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                size = st.st_size if not is_dir else fs.get(e.path)
                hidden = bool(getattr(st, "st_file_attributes", 0) & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM))
                out.append({"name": e.name, "path": e.path, "dir": is_dir, "link": link, "hidden": hidden,
                            "size": size, "mtime": int(st.st_mtime), "prog": self.root_owner.get(motor.L(e.path)),
                            "locked": bool(protected(e.path))})
        parent = os.path.dirname(path.rstrip(os.sep)) if os.path.splitdrive(path)[1].strip(os.sep) else None
        if parent and not parent.endswith(os.sep) and len(parent) == 2:
            parent += os.sep
        return {"path": path, "parent": parent, "entries": out, "size": fs.get(path)}

    def forget(self, path: str, size: int):
        """Desconta o espaço apagado do tamanho das pastas (para o gerenciador ficar certo)."""
        with self.lock:
            if size > 0 and self.r:
                self._forget(path, size)

    def _forget(self, path: str, size: int):
        fs = self.r["folder_size"]
        fs.pop(path, None)
        p = os.path.dirname(path)
        while True:
            if p in fs:
                fs[p] = max(0, fs[p] - size)
            np = os.path.dirname(p)
            if np == p:
                break
            p = np

    def delete(self, paths, permanent: bool):
        results = []
        for p in paths:
            p = os.path.abspath(p)
            why = protected(p)
            if why:
                results.append({"path": p, "ok": False, "error": f"Bloqueado: {why}"})
                continue
            if not os.path.lexists(p):
                results.append({"path": p, "ok": True, "freed": 0, "error": "já não existia"})
                continue
            before = path_size(p)
            try:
                if permanent:
                    delete_permanent(p)
                else:
                    to_recycle_bin(p)
            except Exception as e:  # noqa: BLE001
                left = path_size(p) if os.path.lexists(p) else 0
                freed = max(0, before - left)
                self.forget(p, freed)
                if permanent:
                    self._add_freed(freed)
                results.append({"path": p, "ok": False, "freed": freed, "error": str(e)})
                continue
            left = path_size(p) if os.path.lexists(p) else 0
            freed = max(0, before - left)
            self.forget(p, freed)
            if permanent:
                self._add_freed(freed)
            results.append({"path": p, "ok": left == 0, "freed": freed, "partial": left > 0,
                            "error": f"{left} bytes em uso ficaram para trás" if left else None})
        return results

    def _add_freed(self, n: int):
        with self.lock:
            self.freed += max(0, n)

    # -- envio ao Google Drive (fila em segundo plano)
    def add_job(self, paths, target: str, remove: bool):
        jid = secrets.token_hex(6)
        items = []
        for p in paths:
            p = os.path.abspath(p)
            why = protected(p) if remove else None
            if not why and _is_link(p):
                why = "atalho de pasta (envie a pasta de verdade)"
            if why:
                items.append({"path": p, "size": 0, "status": "erro", "error": f"Bloqueado: {why}"})
            else:
                items.append({"path": p, "size": path_size(p), "status": "na fila", "error": None})
        job = {"id": jid, "target": target, "remove": remove, "items": items, "done": 0,
               "total": sum(i["size"] for i in items), "status": "na fila", "freed": 0, "cancel": False,
               "created": datetime.now().strftime("%H:%M"), "seq": time.time()}
        with self.jobs_lock:
            self.jobs[jid] = job
        self.job_q.put(jid)
        return job

    def _job_worker(self):
        while True:
            jid = self.job_q.get()
            with self.jobs_lock:
                job = self.jobs.get(jid)
            if not job or job["cancel"]:
                continue
            job["status"] = "enviando"
            cancel = lambda: job["cancel"]  # noqa: E731

            def progress(n):
                job["done"] += n

            for it in job["items"]:
                if it["status"] == "erro":
                    continue
                if job["cancel"]:
                    it["status"] = "cancelado"
                    continue
                it["status"] = "enviando"
                try:
                    if job["target"] == "desktop":
                        sent = gdrive.copy_to_desktop(it["path"], progress, cancel)
                    else:
                        sent = self.drive.upload(it["path"], progress, cancel)
                    if job["remove"]:
                        before = it["size"]
                        # Drive para computador: o app do Drive ainda vai subir para a nuvem depois, então o
                        # original vai para a Lixeira (se a sincronização falhar, dá para restaurar)
                        recycle = job["target"] == "desktop"
                        delete_sent(it["path"], sent, recycle=recycle)
                        left = path_size(it["path"]) if os.path.lexists(it["path"]) else 0
                        freed = max(0, before - left)
                        self.forget(it["path"], freed)
                        if recycle:
                            job["recycled"] = job.get("recycled", 0) + freed
                        else:
                            job["freed"] += freed
                            self._add_freed(freed)
                        if left:
                            it["error"] = "alguns arquivos ficaram no computador (em uso, novos ou atalhos)"
                    it["status"] = "concluído"
                except gdrive.Cancelled:
                    it["status"] = "cancelado"
                except Exception as e:  # noqa: BLE001
                    it["status"] = "erro"
                    it["error"] = str(e)
            job["status"] = "cancelado" if job["cancel"] else (
                "concluído com erros" if any(i["status"] == "erro" for i in job["items"]) else "concluído")

    def jobs_public(self):
        with self.jobs_lock:
            jobs = list(self.jobs.values())
        return [{k: (list(map(dict, v)) if k == "items" else v) for k, v in j.items() if k != "cancel"}
                for j in sorted(jobs, key=lambda j: j["seq"], reverse=True)]


# ---------------------------------------------------------------- HTTP
def make_handler(app: App, token: str, port_ref: list):
    class H(BaseHTTPRequestHandler):
        server_version = "Analisador/2"

        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode()
            elif isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _host_ok(self):
            host = self.headers.get("Host", "")
            return host in (f"127.0.0.1:{port_ref[0]}", f"localhost:{port_ref[0]}")

        def _auth(self):
            return self._host_ok() and secrets.compare_digest(self.headers.get("X-Token", ""), token)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 5_000_000:
                raise ValueError("pedido grande demais")
            return json.loads(self.rfile.read(n) or b"{}")

        # -- GET
        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"error": "host inválido"})
            u = urllib.parse.urlsplit(self.path)
            q = dict(urllib.parse.parse_qsl(u.query))
            if u.path == "/":
                html = TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", "null").replace("__LIVE__", "true")
                return self._send(200, html, "text/html; charset=utf-8",
                                  {"Content-Security-Policy": "frame-ancestors 'none'"})
            if u.path == "/oauth2callback":
                try:
                    if q.get("error"):
                        raise RuntimeError(q["error"])
                    app.drive.finish(q.get("state", ""), q.get("code", ""))
                    msg = "Conta Google conectada. Pode fechar esta aba e voltar ao dashboard."
                except Exception as e:  # noqa: BLE001
                    msg = f"Não foi possível conectar: {e}"
                page = (f"<!doctype html><meta charset=utf-8><title>Google Drive</title><body style='font:16px system-ui;"
                        f"background:#08080a;color:#eee;display:grid;place-items:center;height:100vh'><p>{htmlmod.escape(msg)}</p>"
                        f"<script>setTimeout(()=>{{try{{window.opener&&window.opener.postMessage('drive-ok',location.origin)}}catch(e){{}}}},200)</script>")
                return self._send(200, page, "text/html; charset=utf-8",
                                  {"Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'"})
            if not u.path.startswith("/api/"):
                return self._send(404, {"error": "não encontrado"})
            if not self._auth():
                return self._send(403, {"error": "token inválido"})
            try:
                if u.path == "/api/state":
                    disk = None
                    try:
                        d = shutil.disk_usage(app.root)
                        disk = {"total": d.total, "free": d.free, "used": d.total - d.free}
                    except OSError:
                        pass
                    return self._send(200, {"status": app.status, "progress": app.progress, "error": app.error,
                                            "root": app.root, "drives": drives(), "disk": disk, "freed": app.freed})
                if u.path == "/api/data":
                    return self._send(200, app.data_json)
                if u.path == "/api/list":
                    return self._send(200, app.list_dir(q.get("path") or app.root))
                if u.path == "/api/drive":
                    return self._send(200, {"desktop": gdrive.desktop_status(), "api": app.drive.status(),
                                            "jobs": app.jobs_public(), "cred_file": str(gdrive.CRED_FILE)})
            except Exception as e:  # noqa: BLE001
                return self._send(500, {"error": str(e)})
            return self._send(404, {"error": "não encontrado"})

        # -- POST
        def do_POST(self):
            if not self._auth():
                return self._send(403, {"error": "token inválido"})
            u = urllib.parse.urlsplit(self.path)
            try:
                b = self._body()
                if u.path == "/api/scan":
                    root = b.get("root") or app.root
                    if not os.path.isdir(root):
                        return self._send(400, {"error": "pasta não encontrada"})
                    return self._send(200, {"ok": app.start_scan(root)})
                if u.path == "/api/cancel-scan":
                    app.cancel_scan = True
                    return self._send(200, {"ok": True})
                if u.path == "/api/size":
                    return self._send(200, {"size": path_size(b["path"])})
                if u.path == "/api/delete":
                    paths = [p for p in b.get("paths", []) if isinstance(p, str)]
                    return self._send(200, {"results": app.delete(paths, bool(b.get("permanent"))), "freed": app.freed})
                if u.path == "/api/empty-recycle":
                    empty_recycle_bin()
                    return self._send(200, {"ok": True})
                if u.path == "/api/open":
                    p = os.path.abspath(b["path"])
                    if '"' in p or not os.path.lexists(p):
                        return self._send(400, {"error": "caminho inválido"})
                    if os.path.isdir(p) and not b.get("select"):
                        os.startfile(p)
                    else:
                        subprocess.Popen(f'explorer /select,"{p}"')
                    return self._send(200, {"ok": True})
                if u.path == "/api/cleanmgr":
                    subprocess.Popen(["cleanmgr.exe"])
                    return self._send(200, {"ok": True})
                if u.path == "/api/uninstall":
                    pid = int(b["id"])
                    cmd = app.programs.items[pid]["uninstall"] if app.programs and 0 <= pid < len(app.programs.items) else ""
                    if not cmd:
                        os.startfile("ms-settings:appsfeatures")
                    else:
                        low = cmd.lower()
                        if not cmd.startswith('"') and ".exe" in low and " " in cmd[:low.find(".exe")]:
                            i = low.find(".exe") + 4  # caminho sem aspas com espaços: põe aspas no executável
                            cmd = f'"{cmd[:i]}"{cmd[i:]}'
                        subprocess.Popen(cmd)
                    return self._send(200, {"ok": True, "settings": not cmd})
                if u.path == "/api/drive/connect":
                    return self._send(200, {"url": app.drive.auth_url(f"http://127.0.0.1:{port_ref[0]}/oauth2callback")})
                if u.path == "/api/drive/disconnect":
                    app.drive.disconnect()
                    return self._send(200, {"ok": True})
                if u.path == "/api/drive/send":
                    target = b.get("target")
                    if target not in ("desktop", "api"):
                        return self._send(400, {"error": "destino inválido"})
                    paths = [p for p in b.get("paths", []) if isinstance(p, str) and os.path.lexists(p)]
                    return self._send(200, app.add_job(paths, target, bool(b.get("remove"))))
                if u.path == "/api/drive/cancel":
                    with app.jobs_lock:
                        j = app.jobs.get(b.get("id"))
                    if j:
                        j["cancel"] = True
                    return self._send(200, {"ok": True})
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                return self._send(500, {"error": str(e)})
            return self._send(404, {"error": "não encontrado"})

    return H


def serve(root: str, port: int = 8777, open_browser: bool = True):
    app = App(root)
    token = secrets.token_urlsafe(18)
    port_ref = [port]
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app, token, port_ref))
    except OSError:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app, token, port_ref))
    port_ref[0] = httpd.server_address[1]
    url = f"http://127.0.0.1:{port_ref[0]}/#t={token}"
    app.start_scan()
    print(f"\nDashboard aberto em: {url}\n(Feche esta janela para encerrar.)\n", flush=True)
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
