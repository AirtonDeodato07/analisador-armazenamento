"""
Google Drive: duas formas de enviar arquivos.

1. Google Drive para computador (já instalado): copia para a pasta "Meu Drive"
   (ex.: G:\\Meu Drive) e o próprio aplicativo sincroniza. Não precisa configurar nada.
2. Conta Google pela API (opcional): envio direto, sem o aplicativo. Precisa de um
   arquivo google_credentials.json (veja o README). Usa só a permissão "drive.file",
   que dá acesso apenas aos arquivos que este programa criar.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import secrets
import shutil
import stat
import string
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CRED_FILE = HERE / "google_credentials.json"
TOKEN_FILE = HERE / ".google_token.json"
SCOPE = "https://www.googleapis.com/auth/drive.file"
FOLDER_NAME = "Analisador de Armazenamento"
FOLDER_MIME = "application/vnd.google-apps.folder"
CHUNK = 16 * 1024 * 1024  # múltiplo de 256 KB


class Cancelled(Exception):
    pass


def list_files(src: str) -> tuple[list[str], list[str]]:
    """Arquivos e subpastas de src, sem entrar em atalhos de pasta (junctions/links).
    Dá erro se alguma pasta não puder ser lida, para nunca apagar algo que não foi enviado."""
    files, dirs, stack = [], [], [src]
    while stack:
        d = stack.pop()
        with os.scandir(d) as it:  # erro de leitura sobe: o envio falha e nada é apagado
            for e in it:
                st = e.stat(follow_symlinks=False)
                if e.is_symlink() or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    continue  # atalho: não envia e não apaga
                if stat.S_ISDIR(st.st_mode):
                    dirs.append(e.path)
                    stack.append(e.path)
                else:
                    files.append(e.path)
    return files, dirs


# ---------------------------------------------------------------- Drive para computador
_DRIVE_NAMES = ("Meu Drive", "My Drive", "Mi unidad", "Mon Drive", "Meine Ablage", "Il mio Drive", "Mijn Drive")


def _volume_label(root: str) -> str:
    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(261)
        if ctypes.windll.kernel32.GetVolumeInformationW(root, buf, 261, None, None, None, None, 0):
            return buf.value
    except Exception:  # noqa: BLE001
        pass
    return ""


def desktop_folder() -> str | None:
    """Pasta 'Meu Drive' do Google Drive para computador (disco virtual com o nome 'Google Drive')."""
    for letter in string.ascii_uppercase[3:]:
        root = f"{letter}:\\"
        if not os.path.isdir(root):
            continue
        for name in _DRIVE_NAMES:
            p = root + name
            if os.path.isdir(p) and "google" in _volume_label(root).lower():
                return p
    return None


def mirror_folder() -> str | None:
    """Drive em modo "espelhar": a pasta fica dentro do perfil e tudo continua guardado no computador."""
    home = os.path.expanduser("~")
    for name in _DRIVE_NAMES:
        p = os.path.join(home, name)
        if os.path.isdir(p):
            return p
    return None


def desktop_status():
    p = desktop_folder()
    if not p:
        m = mirror_folder()
        # em modo espelhar mover para o Drive não libera espaço: não é oferecido como destino
        return {"path": m, "mirror": True, "total": 0, "free": 0} if m else None
    try:
        u = shutil.disk_usage(p)
        return {"path": p, "total": u.total, "free": u.free}
    except OSError:
        return {"path": p, "total": 0, "free": 0}


def _unique(dest: str) -> str:
    if not os.path.exists(dest):
        return dest
    base, ext = os.path.splitext(dest)
    i = 2
    while os.path.exists(f"{base} ({i}){ext}"):
        i += 1
    return f"{base} ({i}){ext}"


def _same_or_inside(a: str, b: str) -> bool:
    a, b = os.path.normcase(os.path.abspath(a)), os.path.normcase(os.path.abspath(b))
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


def copy_to_desktop(src: str, progress, cancel) -> list[str]:
    """Copia arquivo ou pasta para Meu Drive\\Analisador de Armazenamento, conferindo os tamanhos.
    Retorna a lista de arquivos de origem que foram copiados e conferidos."""
    root = desktop_folder()
    if not root:
        raise RuntimeError("Google Drive para computador não encontrado.")
    drive_letter = os.path.splitdrive(root)[0].upper()
    whole_disk = drive_letter != os.environ.get("SystemDrive", "C:").upper()  # disco virtual só do Drive (ex.: G:)
    if (_same_or_inside(src, root) or _same_or_inside(root, src)
            or (whole_disk and os.path.splitdrive(os.path.abspath(src))[0].upper() == drive_letter)):
        raise RuntimeError("Este item já está no Google Drive.")
    target_dir = os.path.join(root, FOLDER_NAME)
    os.makedirs(target_dir, exist_ok=True)
    dest = _unique(os.path.join(target_dir, os.path.basename(src.rstrip(os.sep))))

    def copy_file(a, b):
        os.makedirs(os.path.dirname(b), exist_ok=True)
        with open(a, "rb") as fa, open(b, "wb") as fb:
            while True:
                if cancel():
                    raise Cancelled()
                buf = fa.read(CHUNK)
                if not buf:
                    break
                fb.write(buf)
                progress(len(buf))
        shutil.copystat(a, b, follow_symlinks=False)
        if os.path.getsize(a) != os.path.getsize(b):
            raise RuntimeError(f"Cópia incompleta: {a}")

    if os.path.isdir(src):
        files, dirs = list_files(src)
        os.makedirs(dest, exist_ok=True)
        for d in dirs:
            os.makedirs(os.path.join(dest, os.path.relpath(d, src)), exist_ok=True)
        for a in files:
            copy_file(a, os.path.join(dest, os.path.relpath(a, src)))
        return files
    copy_file(src, dest)
    return [src]


# ---------------------------------------------------------------- conta Google (API)
class DriveAPI:
    def __init__(self):
        self._pending = {}      # state -> verifier
        self._token = None
        self._about = None
        if TOKEN_FILE.exists():
            try:
                self._token = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._token = None

    # -- configuração
    @staticmethod
    def client():
        if not CRED_FILE.exists():
            return None
        try:
            d = json.loads(CRED_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        d = d.get("installed") or d.get("web") or {}
        if not d.get("client_id"):
            return None
        return d

    def status(self):
        st = {"configured": self.client() is not None, "connected": bool(self._token and self._token.get("refresh_token"))}
        if st["connected"]:
            try:
                st["about"] = self.about()
            except Exception as e:  # noqa: BLE001
                st["error"] = str(e)
        return st

    def auth_url(self, redirect_uri: str) -> str:
        c = self.client()
        if not c:
            raise RuntimeError("Arquivo google_credentials.json não encontrado.")
        state = secrets.token_urlsafe(24)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self._pending = {state: (verifier, redirect_uri, time.time())}
        q = {"client_id": c["client_id"], "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPE,
             "access_type": "offline", "prompt": "consent", "state": state,
             "code_challenge": challenge, "code_challenge_method": "S256"}
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(q)

    def finish(self, state: str, code: str):
        pend = self._pending.pop(state, None)
        if not pend or time.time() - pend[2] > 900:
            raise RuntimeError("Pedido de login expirado. Tente conectar de novo.")
        verifier, redirect_uri, _ = pend
        c = self.client()
        if not c:
            raise RuntimeError("Arquivo google_credentials.json não encontrado.")
        tok = self._post_form("https://oauth2.googleapis.com/token", {
            "client_id": c["client_id"], "client_secret": c.get("client_secret", ""), "code": code,
            "code_verifier": verifier, "redirect_uri": redirect_uri, "grant_type": "authorization_code"})
        tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
        self._token = tok
        self._about = None
        self._save()

    def disconnect(self):
        tok = self._token
        self._token = None
        self._about = None
        try:
            TOKEN_FILE.unlink()
        except OSError:
            pass
        if tok and tok.get("refresh_token"):
            try:
                self._post_form("https://oauth2.googleapis.com/revoke", {"token": tok["refresh_token"]})
            except Exception:  # noqa: BLE001
                pass

    def _save(self):
        TOKEN_FILE.write_text(json.dumps(self._token), encoding="utf-8")
        try:
            os.chmod(TOKEN_FILE, 0o600)
        except OSError:
            pass

    @staticmethod
    def _post_form(url, data):
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Google respondeu {e.code}: {e.read()[:300].decode(errors='ignore')}") from None

    def access_token(self):
        if not self._token:
            raise RuntimeError("Conta Google não conectada.")
        if time.time() >= self._token.get("expires_at", 0):
            c = self.client()
            if not c:
                raise RuntimeError("Arquivo google_credentials.json não encontrado.")
            if not self._token.get("refresh_token"):
                raise RuntimeError("Login do Google expirou. Desconecte e conecte a conta de novo.")
            new = self._post_form("https://oauth2.googleapis.com/token", {
                "client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
                "refresh_token": self._token["refresh_token"], "grant_type": "refresh_token"})
            self._token.update(new)
            self._token["expires_at"] = time.time() + int(new.get("expires_in", 3600)) - 60
            self._save()
        return self._token["access_token"]

    def _api(self, method, url, body=None, headers=None):
        h = {"Authorization": f"Bearer {self.access_token()}"}
        if body is not None:
            h["Content-Type"] = "application/json"
            body = json.dumps(body).encode()
        h.update(headers or {})
        req = urllib.request.Request(url, data=body, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
                return json.loads(data) if data else {}, r.headers
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Drive respondeu {e.code}: {e.read()[:300].decode(errors='ignore')}") from None

    def about(self):
        if self._about and time.time() - self._about[0] < 60:
            return self._about[1]
        d, _ = self._api("GET", "https://www.googleapis.com/drive/v3/about?fields=user(emailAddress,displayName),storageQuota")
        q = d.get("storageQuota", {})
        info = {"email": d.get("user", {}).get("emailAddress", ""), "name": d.get("user", {}).get("displayName", ""),
                "limit": int(q.get("limit", 0) or 0), "usage": int(q.get("usage", 0) or 0)}
        self._about = (time.time(), info)
        return info

    def folder(self, name, parent=None):
        q = f"name = '{name.replace(chr(39), chr(92) + chr(39))}' and mimeType = '{FOLDER_MIME}' and trashed = false"
        if parent:
            q += f" and '{parent}' in parents"
        d, _ = self._api("GET", "https://www.googleapis.com/drive/v3/files?" + urllib.parse.urlencode({"q": q, "fields": "files(id)"}))
        if d.get("files"):
            return d["files"][0]["id"]
        meta = {"name": name, "mimeType": FOLDER_MIME}
        if parent:
            meta["parents"] = [parent]
        d, _ = self._api("POST", "https://www.googleapis.com/drive/v3/files?fields=id", meta)
        return d["id"]

    def upload_file(self, path, parent, progress, cancel):
        size = os.path.getsize(path)
        _, headers = self._api("POST", "https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&fields=id,md5Checksum,size",
                               {"name": os.path.basename(path), "parents": [parent]},
                               {"X-Upload-Content-Length": str(size)})
        loc = urllib.parse.urlsplit(headers["Location"])
        sel = loc.path + ("?" + loc.query if loc.query else "")
        conn = [http.client.HTTPSConnection(loc.netloc, timeout=120)]

        def put(body: bytes, rng: str):
            conn[0].request("PUT", sel, body=body, headers={"Authorization": f"Bearer {self.access_token()}",
                                                           "Content-Length": str(len(body)), "Content-Range": rng})
            resp = conn[0].getresponse()
            return resp.status, resp.getheader("Range"), resp.read()

        result = None
        failures = 0
        try:
            with open(path, "rb") as f:
                pos = 0
                ask_status = False
                while True:
                    if cancel():
                        raise Cancelled()
                    try:
                        if ask_status:  # depois de uma falha: pergunta ao Google até onde ele guardou
                            status, rh, data = put(b"", f"bytes */{size}")
                            buf = b""
                        else:
                            f.seek(pos)
                            buf = f.read(CHUNK)
                            if not buf and pos < size:
                                raise RuntimeError(f"O arquivo mudou durante o envio: {path}")
                            rng = f"bytes {pos}-{pos + len(buf) - 1}/{size}" if buf else f"bytes */{size}"
                            status, rh, data = put(buf, rng)
                    except (OSError, http.client.HTTPException) as e:
                        status, rh, data = None, None, str(e).encode()
                    if status in (200, 201):
                        result = json.loads(data or b"{}")
                        progress(size - pos)
                        break
                    if status == 308:
                        # o Google diz até onde guardou (pode ser menos que o pedaço enviado)
                        new_pos = int(rh.rsplit("-", 1)[1]) + 1 if rh else 0
                        if new_pos <= pos and buf:
                            status = None  # não avançou: trata como falha temporária
                        else:
                            progress(new_pos - pos)
                            pos, ask_status, failures = new_pos, False, 0
                            continue
                    if status is not None and status not in (408, 429) and status < 500:
                        raise RuntimeError(f"Envio falhou ({status}): {data[:200].decode(errors='ignore')}")
                    # internet caiu, servidor ocupado ou erro temporário: espera e continua de onde parou
                    failures += 1
                    if failures > 6:
                        raise RuntimeError(f"Sem conexão com o Google Drive ({data[:120].decode(errors='ignore')}). "
                                           "Nada foi apagado; tente de novo mais tarde.")
                    for _ in range(min(60, 2 ** failures)):
                        if cancel():
                            raise Cancelled()
                        time.sleep(1)
                    conn[0].close()
                    conn[0] = http.client.HTTPSConnection(loc.netloc, timeout=120)
                    ask_status = True
        finally:
            conn[0].close()
        md5 = hashlib.md5()
        with open(path, "rb") as f:
            for buf in iter(lambda: f.read(CHUNK), b""):
                md5.update(buf)
        if not result.get("md5Checksum") or result["md5Checksum"] != md5.hexdigest() \
                or int(result.get("size", -1)) != size or os.path.getsize(path) != size:
            raise RuntimeError(f"Conferência falhou para {path}: o arquivo no Drive é diferente do original.")
        return result

    def upload(self, src, progress, cancel) -> list[str]:
        """Envia arquivo ou pasta para 'Analisador de Armazenamento' no Drive.
        Retorna a lista de arquivos de origem enviados e conferidos."""
        base = self.folder(FOLDER_NAME)
        if os.path.isdir(src):
            files, dirs = list_files(src)
            ids = {src: self.folder(os.path.basename(src.rstrip(os.sep)), base)}
            for d in sorted(dirs, key=len):
                ids[d] = self.folder(os.path.basename(d), ids[os.path.dirname(d)])
            for f in files:
                self.upload_file(f, ids[os.path.dirname(f)], progress, cancel)
            return files
        self.upload_file(src, base, progress, cancel)
        return [src]
