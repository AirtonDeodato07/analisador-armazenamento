"""
Motor de análise: varre o disco, identifica programas/jogos (juntando todas as
pastas de um mesmo programa), classifica o resto por categoria e monta a lista
de sugestões de limpeza.
"""
from __future__ import annotations

import glob
import hashlib
import heapq
import json
import os
import re
import stat
import sys
import time
import unicodedata
from collections import defaultdict
from datetime import datetime

# ---------------------------------------------------------------- locais do sistema
def _env(k, d=""):
    return os.environ.get(k, d)


HOME = os.path.expanduser("~")
LOCAL = _env("LOCALAPPDATA", os.path.join(HOME, "AppData", "Local"))
ROAMING = _env("APPDATA", os.path.join(HOME, "AppData", "Roaming"))
LOCALLOW = os.path.join(os.path.dirname(LOCAL), "LocalLow")
PROGDATA = _env("ProgramData", r"C:\ProgramData")
PF = _env("ProgramFiles", r"C:\Program Files")
PF86 = _env("ProgramFiles(x86)", r"C:\Program Files (x86)")
WINDIR = _env("SystemRoot", r"C:\Windows")
SYSDRIVE = _env("SystemDrive", "C:") + os.sep
TEMP = _env("TEMP", os.path.join(LOCAL, "Temp"))


def _shell_folder(value_name: str, default: str) -> str:
    """Local real de uma pasta do usuário (o Windows deixa mover Downloads/Documentos para outro disco
    ou para o OneDrive). Lê 'User Shell Folders' no registro; se não achar, usa o padrão."""
    if sys.platform != "win32":
        return default
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            v, _ = winreg.QueryValueEx(k, value_name)
        v = os.path.expandvars(v)
        return v if v and os.path.isabs(v) else default
    except OSError:
        return default


DOWNLOADS = _shell_folder("{374DE290-123F-4565-9164-39C4925E467B}", os.path.join(HOME, "Downloads"))
DOCUMENTS = _shell_folder("Personal", os.path.join(HOME, "Documents"))
DESKTOP = _shell_folder("Desktop", os.path.join(HOME, "Desktop"))
PICTURES = _shell_folder("My Pictures", os.path.join(HOME, "Pictures"))
VIDEOS = _shell_folder("My Video", os.path.join(HOME, "Videos"))
MUSIC = _shell_folder("My Music", os.path.join(HOME, "Music"))
USER_FOLDERS = (DOWNLOADS, DOCUMENTS, DESKTOP, PICTURES, VIDEOS, MUSIC)
TOKENS = {"%HOME%": HOME, "%LOCAL%": LOCAL, "%ROAMING%": ROAMING, "%LOCALLOW%": LOCALLOW,
          "%PROGDATA%": PROGDATA, "%PF%": PF, "%PF86%": PF86, "%DOCS%": DOCUMENTS}


def L(p: str) -> str:
    return os.path.normcase(os.path.abspath(p)).rstrip(os.sep) if p else ""


HOME_L, LOCAL_L, ROAMING_L, LOCALLOW_L = L(HOME), L(LOCAL), L(ROAMING), L(LOCALLOW)
PROGDATA_L, PF_L, PF86_L, WINDIR_L = L(PROGDATA), L(PF), L(PF86), L(WINDIR)
DOWNLOADS_L = L(DOWNLOADS)
USER_FOLDERS_L = {L(x) for x in USER_FOLDERS}
TEMP_DIRS = {L(TEMP), L(os.path.join(LOCAL, "Temp")), L(os.path.join(LOCALLOW, "Temp")), L(os.path.join(WINDIR, "Temp")), L(os.path.join(LOCAL, "SquirrelTemp"))}
WINOLD_L = L(os.path.join(SYSDRIVE, "Windows.old"))
WINUPDATE_L = L(os.path.join(WINDIR, "SoftwareDistribution", "Download"))
GENERIC_LOCS = {L(x) for x in (HOME, LOCAL, ROAMING, LOCALLOW, PROGDATA, PF, PF86, WINDIR, SYSDRIVE, DOCUMENTS,
                                DOWNLOADS, os.path.join(LOCAL, "Programs"), os.path.join(PF, "Common Files"),
                                os.path.join(PF86, "Common Files"), os.path.dirname(HOME),
                                os.path.join(PF, "Epic Games"), os.path.join(PF86, "Epic Games"),
                                os.path.join(PF, "EA Games"), os.path.join(PF, "Rockstar Games"),
                                os.path.join(PF86, "Steam", "steamapps", "common"), os.path.join(LOCAL, "Packages"))}

# ---------------------------------------------------------------- categorias
# (id, nome, grupo)
CATEGORIES = [
    ("jogos", "Jogos", "Programas e jogos"),
    ("programas", "Programas", "Programas e jogos"),
    ("appdata", "Dados de aplicativos", "Programas e jogos"),
    ("sistema", "Windows e sistema", "Sistema"),
    ("memoria", "Memória virtual e hibernação", "Sistema"),
    ("cache", "Cache e temporários", "Limpável"),
    ("logs", "Logs e relatórios de erro", "Limpável"),
    ("lixeira", "Lixeira", "Limpável"),
    ("videos", "Vídeos", "Seus arquivos"),
    ("imagens", "Imagens", "Seus arquivos"),
    ("audio", "Áudio", "Seus arquivos"),
    ("documentos", "Documentos", "Seus arquivos"),
    ("pdfs", "PDFs", "Seus arquivos"),
    ("compactados", "Compactados", "Seus arquivos"),
    ("instaladores", "Instaladores", "Seus arquivos"),
    ("discos", "Imagens de disco e VMs", "Seus arquivos"),
    ("modelos3d", "Modelos 3D e texturas", "Seus arquivos"),
    ("codigo", "Código e projetos", "Seus arquivos"),
    ("outros", "Outros", "Outros"),
]
CAT_NAME = {c: n for c, n, _ in CATEGORIES}
EXTS = {
    "pdfs": ".pdf",
    "documentos": ".doc .docx .odt .rtf .txt .md .xls .xlsx .xlsm .ods .csv .ppt .pptx .odp .pages .numbers .key "
                  ".epub .mobi .one .pub .xps .gdoc .gsheet",
    "imagens": ".jpg .jpeg .png .gif .bmp .tif .tiff .webp .heic .heif .raw .cr2 .cr3 .nef .arw .dng .svg .ico .psd "
               ".ai .xcf .avif",
    "videos": ".mp4 .mkv .mov .avi .wmv .flv .webm .m4v .mpg .mpeg .3gp .mts .m2ts .prproj .braw .r3d",
    "audio": ".mp3 .wav .flac .aac .ogg .m4a .wma .opus .aiff",
    "compactados": ".zip .rar .7z .tar .gz .bz2 .xz .tgz",
    "instaladores": ".msi .msix .msixbundle .appx .appxbundle .exe",
    "discos": ".iso .img .vhd .vhdx .vmdk .vdi .qcow2 .wim .esd",
    "codigo": ".py .js .ts .tsx .jsx .json .html .css .java .c .cpp .h .hpp .cs .go .rs .php .rb .lua .luau .sql "
              ".sh .ps1 .bat .yml .yaml .xml .rbxl .rbxlx .unity .prefab .ipynb",
    "modelos3d": ".fbx .obj .blend .blend1 .glb .gltf .stl .3ds .max .ma .mb .c4d .abc .usd .usdz .usdc .dae .uasset "
                 ".umap .tga .exr .hdr .spp .sbsar .ztl .zpr .3mf",
    "logs": ".dmp .etl",
}
EXT_TO_CAT = {e: c for c, s in EXTS.items() for e in s.split()}
SYSTEM_MEM = {"pagefile.sys", "hiberfil.sys", "swapfile.sys"}
CACHE_NAMES = {"cache", "cache2", "caches", "code cache", "gpucache", "shadercache", "dawncache", "dawngraphitecache",
               "dawnwebgpucache", "grshadercache", "graphitedawncache", "dxcache", "glcache", "d3dscache", "inetcache",
               "temp", "tmp", "derivedcache", "pipelinecache"}
# "Service Worker\CacheStorage/ScriptCache" ficam de fora: guardam os scripts e dados offline de sites e apps
# (WhatsApp, Codex...) e apagar por fora pode quebrar o app até ele se registrar de novo.
ALWAYS_CACHE = {"shadercache", "dxcache", "glcache", "d3dscache"}
CRASH_NAMES = {"crashdumps", "minidump", "crashes", "crash reports", "crashreports", "reportarchive", "reportqueue",
               "crashpad", "dumps", "logs"}
DEV_CACHES = {L(p) for p in (os.path.join(LOCAL, "npm-cache"), os.path.join(LOCAL, "pip", "cache"),
                             os.path.join(HOME, ".gradle", "caches"), os.path.join(LOCAL, "Yarn", "Cache"),
                             os.path.join(LOCAL, "pnpm-cache"), os.path.join(LOCAL, "uv", "cache"))}
INSTALL_DIRS = (PF_L, PF86_L, L(os.path.join(LOCAL, "Programs")), L(os.path.join(LOCAL, "Packages")))
# ferramentas que não têm instalador próprio: nunca viram "restos"
NEVER_LEFTOVER = {"Playwright (navegadores de teste)", "Node.js e npm", "Python", "Android Studio e SDK", "NVIDIA",
                  "AMD", "Adobe (apps e dados)", "Claude", "Microsoft Edge", "OneDrive", "Unreal Engine",
                  "Modelos de IA (Hugging Face)", "Grok", "Codex", "Ollama (modelos de IA)"}
PROJECT_JUNK = {"node_modules", ".next", ".turbo", ".parcel-cache", ".nuxt", ".svelte-kit"}
# Pastas com nome de "cache"/"logs" que NÃO são lixo: código de bibliotecas (pip\_vendor\cachecontrol\caches,
# undici\lib\web\cache), histórico do git (.git\logs), plugins instalados (.claude\plugins\cache) etc.
UNSAFE_SEGMENTS = {"site-packages", "dist-packages", "node_modules", ".git", "_vendor", "vendor", "plugins",
                   # login das contas Microsoft/Store/Xbox e licenças de vídeo (PlayReady/Widevine)
                   "tokenbroker", "mediafoundationcdmstore", "widevinecdm",
                   # mundos/saves de jogos (um mundo pode se chamar "Temp" ou "Cache")
                   "saves", "savegames", "saved games",
                   # bancos de dados de apps (.log aqui é parte dos dados, não log)
                   "indexeddb", "local storage", "session storage", "leveldb", "databases",
                   # histórico de conversas de clientes de chat fica em "logs"
                   "hexchat", ".purple", "pidgin", "mirc", "quassel", "weechat"}
UNSAFE_JUNK = {L(p) for p in (
    os.path.join(LOCAL, "Microsoft", "Windows", "WebCache"),      # banco do Windows (histórico/cookies), fica travado
    os.path.join(LOCAL, "Microsoft", "Windows", "Caches"),        # cache de fontes do Windows
    os.path.join(PROGDATA, "Microsoft", "Windows", "Caches"),
    os.path.join(LOCAL, "Ubisoft Game Launcher", "cache"),        # guarda ativações dos jogos
    os.path.join(PROGDATA, "Ubisoft", "Ubisoft Game Launcher", "cache"),
    os.path.join(HOME, ".claude"), os.path.join(HOME, ".codex"),  # configurações e plugins de ferramentas
)}


def unsafe_junk(pl: str) -> bool:
    """pl já normalizado com L()."""
    if UNSAFE_SEGMENTS & set(pl.split(os.sep)):
        return True
    return any(pl == u or pl.startswith(u + os.sep) for u in UNSAFE_JUNK)


INSTALLER_EXT = {".exe", ".msi", ".msix", ".msixbundle", ".appx", ".appxbundle"}
INSTALLER_RE = re.compile(r"setup|install|instalador")
DUP_CATS = {"videos", "imagens", "audio", "documentos", "pdfs", "compactados", "instaladores", "discos"}
MIN_AGE_DAYS = {"temp": 2, "downloads": 30}   # só sugere se nada lá dentro mudou nesse período
DOWNLOAD_JUNK_EXT = {".exe", ".msi", ".msix", ".appx", ".zip", ".rar", ".7z", ".iso"}

# ---------------------------------------------------------------- programas conhecidos
# nome, tipo, palavras-chave extras, pastas (aceita * e "pkg:" para apps da Microsoft Store)
KNOWN = [
    ("Fortnite", "game", [], ["%LOCAL%\\FortniteGame", "%PF%\\Epic Games\\Fortnite"]),
    ("Epic Games Launcher", "app", ["epicgames"], ["%LOCAL%\\EpicGamesLauncher", "%PROGDATA%\\Epic",
                                                   "%PF86%\\Epic Games\\Launcher", "%PF%\\Epic Games\\Launcher",
                                                   "%LOCAL%\\Epic Games"]),
    ("Unreal Engine", "app", ["unreal"], ["%LOCAL%\\UnrealEngine", "%LOCAL%\\UnrealEngineLauncher",
                                          "%PF%\\Epic Games\\UE_*"]),
    ("Steam", "app", [], ["%PF86%\\Steam", "%LOCAL%\\Steam"]),
    ("Discord", "app", [], ["%LOCAL%\\Discord", "%ROAMING%\\discord"]),
    ("Google Chrome", "app", ["chrome"], ["%LOCAL%\\Google\\Chrome", "%PF%\\Google\\Chrome"]),
    ("Microsoft Edge", "app", [], ["%LOCAL%\\Microsoft\\Edge", "%PF86%\\Microsoft\\Edge", "%PF86%\\Microsoft\\EdgeUpdate",
                                  "%PF86%\\Microsoft\\EdgeWebView", "%PF86%\\Microsoft\\EdgeCore"]),
    ("Roblox", "game", ["roblox"], ["%LOCAL%\\Roblox", "%PF86%\\Roblox"]),
    ("Minecraft", "game", ["minecraft"], ["%ROAMING%\\.minecraft", "pkg:Microsoft.MinecraftUWP",
                                          "pkg:Microsoft.4297127D64EC6"]),
    ("Spotify", "app", [], ["%ROAMING%\\Spotify", "%LOCAL%\\Spotify", "pkg:SpotifyAB.SpotifyMusic"]),
    ("WhatsApp", "app", [], ["pkg:5319275A.WhatsAppDesktop"]),
    ("Battle.net", "app", ["battlenet"], ["%PF86%\\Battle.net", "%PROGDATA%\\Battle.net", "%LOCAL%\\Battle.net",
                                          "%ROAMING%\\Battle.net"]),
    ("EA app", "app", ["eaapp", "eadesktop"], ["%LOCAL%\\Electronic Arts", "%PROGDATA%\\EA Desktop", "%LOCAL%\\EADesktop",
                                               "%PF%\\Electronic Arts\\EA Desktop", "%LOCAL%\\EALaunchHelper",
                                               "%LOCAL%\\EAConnect_microsoft", "%LOCAL%\\Origin", "%PROGDATA%\\Origin"]),
    ("Ubisoft Connect", "app", ["ubisoftconnect"], ["%PF86%\\Ubisoft\\Ubisoft Game Launcher",
                                                    "%LOCAL%\\Ubisoft Game Launcher"]),
    ("Riot Client", "app", ["riot"], ["%PROGDATA%\\Riot Games", "%LOCAL%\\Riot Games"]),
    ("Rockstar Games Launcher", "app", [], ["%PF%\\Rockstar Games\\Launcher", "%LOCAL%\\Rockstar Games",
                                            "%PROGDATA%\\Rockstar Games"]),
    ("NVIDIA", "app", ["nvidia"], ["%LOCAL%\\NVIDIA", "%LOCAL%\\NVIDIA Corporation", "%PROGDATA%\\NVIDIA",
                                   "%PROGDATA%\\NVIDIA Corporation", "%PF%\\NVIDIA Corporation", "%LOCALLOW%\\NVIDIA"]),
    ("AMD", "app", ["amd", "amdsoftware"], ["%LOCAL%\\AMD", "%PF%\\AMD", "%PROGDATA%\\AMD", "%LOCALLOW%\\AMD"]),
    ("Visual Studio Code", "app", ["vscode", "microsoftvisualstudiocode"], ["%LOCAL%\\Programs\\Microsoft VS Code", "%ROAMING%\\Code",
                                               "%HOME%\\.vscode"]),
    ("Node.js e npm", "app", ["nodejs"], ["%PF%\\nodejs", "%ROAMING%\\npm"]),
    ("Python", "app", ["python"], ["%LOCAL%\\Programs\\Python", "%LOCAL%\\Python"]),
    ("Android Studio e SDK", "app", ["androidstudio"], ["%LOCAL%\\Android", "%HOME%\\.android", "%HOME%\\.gradle"]),
    ("Docker", "app", [], ["%PROGDATA%\\Docker", "%LOCAL%\\Docker", "%PF%\\Docker", "%ROAMING%\\Docker"]),
    ("Blender", "app", [], ["%PF%\\Blender Foundation", "%ROAMING%\\Blender Foundation", "%LOCAL%\\Blender Foundation"]),
    ("OBS Studio", "app", ["obs"], ["%PF%\\obs-studio", "%ROAMING%\\obs-studio"]),
    ("Adobe (apps e dados)", "app", ["adobe"], ["%LOCAL%\\Adobe", "%ROAMING%\\Adobe", "%PF%\\Adobe",
                                                "%PF%\\Common Files\\Adobe", "%PF86%\\Common Files\\Adobe",
                                                "%PROGDATA%\\Adobe", "%LOCALLOW%\\Adobe", "%DOCS%\\Adobe"]),
    ("Microsoft Office", "app", ["office"], ["%PF%\\Microsoft Office", "%PF86%\\Microsoft Office"]),
    ("OneDrive", "app", [], ["%LOCAL%\\Microsoft\\OneDrive"]),
    ("Microsoft Teams", "app", ["teams"], ["pkg:MSTeams", "%LOCAL%\\Microsoft\\Teams"]),
    ("Claude", "app", [], ["%LOCAL%\\AnthropicClaude", "%ROAMING%\\Claude", "%LOCAL%\\Claude", "%LOCAL%\\Claude-3p",
                           "%LOCAL%\\Claude-Data", "%LOCAL%\\claude-cli-nodejs", "%HOME%\\.claude",
                           "%HOME%\\.local\\share\\claude"]),
    ("Telegram", "app", [], ["%ROAMING%\\Telegram Desktop"]),
    ("Zoom", "app", [], ["%ROAMING%\\Zoom"]),
    ("CapCut", "app", [], ["%LOCAL%\\CapCut"]),
    ("DaVinci Resolve", "app", ["davinci"], ["%PF%\\Blackmagic Design", "%PROGDATA%\\Blackmagic Design",
                                             "%ROAMING%\\Blackmagic Design"]),
    ("WSL (Linux)", "app", ["wsl"], ["pkg:CanonicalGroupLimited", "%LOCAL%\\wsl"]),
    ("Playwright (navegadores de teste)", "app", ["playwright"], ["%LOCAL%\\ms-playwright"]),
    ("Modrinth", "game", ["modrinth"], ["%ROAMING%\\ModrinthApp", "%LOCAL%\\Modrinth", "%LOCAL%\\Modrinth App",
                                        "%LOCAL%\\ModrinthApp"]),
    ("Grand Theft Auto V", "game", ["gtav", "gta5"], ["%DOCS%\\Rockstar Games\\GTA V", "%DOCS%\\Rockstar Games\\GTAV Enhanced"]),
    ("Obsidian", "app", [], ["%ROAMING%\\obsidian", "%LOCAL%\\Programs\\obsidian", "%LOCAL%\\obsidian-updater"]),
    ("Reallusion", "app", [], ["%LOCAL%\\Reallusion", "%PF%\\Reallusion", "%LOCAL%\\accurig-updater"]),
    ("Modelos de IA (Hugging Face)", "app", ["huggingface"], ["%HOME%\\.cache\\huggingface"]),
    ("Grok", "app", [], ["%HOME%\\.grok", "%LOCAL%\\grok"]),
    ("Codex", "app", [], ["%HOME%\\.codex"]),
    ("Ollama (modelos de IA)", "app", ["ollama"], ["%HOME%\\.ollama", "%LOCAL%\\Programs\\Ollama", "%LOCAL%\\Ollama"]),
]
BROAD_DIRS = {"games", "jogos", "steamlibrary", "steam", "epic games", "program files", "program files (x86)",
              "programs", "programas", "apps", "aplicativos", "xboxgames", "gog games", "software", "tools"}
GENERIC_WORDS = {"microsoft", "windows", "google", "adobe", "intel", "update", "common", "files", "program", "games",
                 "electronic", "visual", "driver", "drivers", "software", "studio", "service", "runtime", "player",
                 "launcher", "client", "tools", "system", "steam", "desktop", "online", "realtek", "native", "mozilla",
                 "apple", "oracle", "python", "java"}
GENERIC_DIRS = {"microsoft", "google", "packages", "programs", "temp", "cache", "crashdumps", "publishers", "backup",
                "root", "comms", "connecteddevicesplatform", "virtualstore", "assembly", "sentry", "cef", "dbg",
                "placeholdertilelogofolder", "toastnotificationmanagercompat", "windowsoobeapphost", "packagecache",
                "peerdistrepub", "d3dscache", "iconcachedb", "squirreltemp", "temporaryinternetfiles",
                "defaultcompany", "unity", "mygames", "savedgames", "epicgames", "electronicarts", "ubisoft",
                "rockstargames", "riotgames", "programfiles", "commonfiles", "users", "public", "documents",
                "appdata", "local", "roaming", "locallow", "npmcache", "pip", "nodemodules", "logs", "data", "config",
                "user", "updater", "update", "installer", "downloads", "settings", "saved", "steamapps", "common"}
GAME_PATH_HINTS = ("steamapps", os.sep + "epic games" + os.sep, os.sep + "games" + os.sep, "riot games", "ea games",
                   "xboxgames", "gog galaxy" + os.sep + "games", "ubisoft game launcher" + os.sep + "games")
GAME_PUBLISHERS = {"electronic arts", "ubisoft", "rockstar games", "activision", "blizzard entertainment",
                   "riot games", "bethesda softworks", "konami", "warner bros. games", "square enix", "capcom",
                   "bandai namco entertainment", "2k", "sega", "cd projekt red", "team17", "valve"}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def clean_name(name: str) -> str:
    n = re.sub(r"\s*[\(\[].*?[\)\]]", "", name)
    n = re.sub(r"\s+(v(ersion)?\s*)?\d+([.,]\d+)+.*$", "", n, flags=re.I)
    n = re.sub(r"\s+(x64|x86|64-bit|32-bit)$", "", n, flags=re.I)
    return n.strip() or name


# ---------------------------------------------------------------- detecção de programas
class Programs:
    def __init__(self):
        self.items: list[dict] = []
        self.roots: dict[str, int] = {}     # caminho normalizado -> índice em root_list
        self.root_list: list[list] = []     # [caminho, índice do programa]
        self._keys: list[tuple[str, int]] = []

    # -- registro de programas
    def _new(self, name, kind="app", **kw):
        p = {"name": name, "kind": kind, "publisher": "", "version": "", "uninstall": "", "est": 0,
             "installed": False, "source": "", "keys": set(), "wkeys": set(), "id": len(self.items)}
        p.update({k: v for k, v in kw.items() if v})
        p["keys"] = set(p["keys"]) | {norm(clean_name(name))}
        w = norm(clean_name(name).split(" ")[0]) if clean_name(name).split(" ") else ""
        if len(w) >= 5 and w not in GENERIC_WORDS and w not in p["keys"]:
            p["wkeys"].add(w)  # ex.: "fortnite" de "Fortnite Battle Royale": só casa com pasta de nome igual
        p["keys"].discard("")
        self.items.append(p)
        self._keys = []
        return p

    def find(self, name) -> dict | None:
        k = norm(clean_name(name))
        if not k:
            return None
        best, best_len = None, 0
        for p in self.items:
            for key in p["keys"]:
                if k == key:
                    return p
                if len(key) >= 6 and k.startswith(key) and len(key) > best_len:
                    best, best_len = p, len(key)
        return best

    def add_root(self, p, path, installed=False) -> bool:
        if not path:
            return False
        path = os.path.abspath(path)
        pl = L(path)
        if pl in GENERIC_LOCS or pl in self.roots or not os.path.isdir(path):
            return False
        rest = os.path.splitdrive(pl)[1].strip(os.sep)
        if not rest or (os.sep not in rest and rest in BROAD_DIRS):
            return False  # raiz de disco ou pasta que junta vários programas
        self.roots[pl] = len(self.root_list)
        self.root_list.append([path, p["id"]])
        p["keys"].add(norm(os.path.basename(path)))
        p["keys"].discard("")
        if installed or any(pl.startswith(x + os.sep) for x in INSTALL_DIRS):
            p["installed"] = True
        return True

    def key_index(self):
        if not self._keys:
            ks = [(k, p["id"], False) for p in self.items for k in p["keys"] if len(k) >= 3]
            full = {k for k, _, _ in ks}
            # primeira palavra: só se nenhum outro programa usa a mesma palavra
            wcount = defaultdict(int)
            for p in self.items:
                for w in p["wkeys"]:
                    wcount[w] += 1
            ks += [(w, p["id"], True) for p in self.items for w in p["wkeys"] if wcount[w] == 1 and w not in full]
            self._keys = sorted(ks, key=lambda x: -len(x[0]))
        return self._keys

    def match_folder(self, folder_name) -> dict | None:
        f = norm(folder_name)
        if not f or f in GENERIC_DIRS:
            return None
        keys = self.key_index()
        for k, pid, _ in keys:  # nome exato ganha de qualquer prefixo
            if f == k:
                return self.items[pid]
        for k, pid, word_only in keys:
            if not word_only and ((len(k) >= 6 and f.startswith(k)) or (len(f) >= 6 and k.startswith(f))):
                return self.items[pid]
        return None


def _expand(pattern: str) -> list[str]:
    if pattern.startswith("pkg:"):
        return glob.glob(os.path.join(LOCAL, "Packages", pattern[4:] + "*"))
    for t, v in TOKENS.items():
        pattern = pattern.replace(t, v)
    return glob.glob(pattern) if "*" in pattern else [pattern]


def _registry_entries():
    if sys.platform != "win32":
        return []
    import winreg
    keys = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    out = {}
    for hive, path in keys:
        try:
            k = winreg.OpenKey(hive, path)
        except OSError:
            continue
        for i in range(winreg.QueryInfoKey(k)[0]):
            try:
                sk = winreg.OpenKey(k, winreg.EnumKey(k, i))
            except OSError:
                continue

            def val(n, default=None):
                try:
                    return winreg.QueryValueEx(sk, n)[0]
                except OSError:
                    return default

            name = val("DisplayName")
            if not name or val("SystemComponent") == 1 or val("ParentKeyName"):
                continue
            name = str(name).strip()
            loc = str(val("InstallLocation") or "").strip().strip('"')
            if not loc:
                icon = str(val("DisplayIcon") or "").split(",")[0].strip().strip('"')
                if icon.lower().endswith(".exe") and any(L(icon).startswith(x + os.sep) for x in (PF_L, PF86_L, L(os.path.join(LOCAL, "Programs")))):
                    loc = os.path.dirname(icon)
            size_kb = val("EstimatedSize") or 0
            out[name] = {
                "name": name,
                "publisher": str(val("Publisher") or "").strip(),
                "version": str(val("DisplayVersion") or ""),
                "location": loc,
                "uninstall": str(val("UninstallString") or ""),
                "est": int(size_kb) * 1024 if isinstance(size_kb, int) else 0,
            }
    return list(out.values())


def _steam_games():
    games = []
    libs = set()
    for steam in (os.path.join(PF86, "Steam"), os.path.join(PF, "Steam")):
        vdf = os.path.join(steam, "steamapps", "libraryfolders.vdf")
        try:
            txt = open(vdf, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        libs.add(steam)
        for m in re.finditer(r'"path"\s+"([^"]+)"', txt):
            libs.add(m.group(1).replace("\\\\", "\\"))
    for lib in libs:
        for acf in glob.glob(os.path.join(lib, "steamapps", "appmanifest_*.acf")):
            try:
                txt = open(acf, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            g = {k: (re.search(rf'"{k}"\s+"([^"]*)"', txt) or [None, ""])[1] for k in ("appid", "name", "installdir", "SizeOnDisk")}
            if not g["name"]:
                continue
            sa = os.path.join(lib, "steamapps")
            games.append({
                "name": g["name"], "est": int(g["SizeOnDisk"] or 0),
                "kind": "app" if g["appid"] in ("228980",) else "game",
                "roots": [os.path.join(sa, "common", g["installdir"]), os.path.join(sa, "shadercache", g["appid"]),
                          os.path.join(sa, "workshop", "content", g["appid"]), os.path.join(sa, "compatdata", g["appid"])],
            })
    return games


def _epic_games():
    out = []
    for item in glob.glob(os.path.join(PROGDATA, "Epic", "EpicGamesLauncher", "Data", "Manifests", "*.item")):
        try:
            d = json.load(open(item, encoding="utf-8", errors="ignore"))
        except (OSError, ValueError):
            continue
        if not d.get("DisplayName"):
            continue
        cats = [c.lower() for c in d.get("AppCategories", [])]
        out.append({"name": d["DisplayName"], "root": d.get("InstallLocation", ""),
                    "kind": "game" if "games" in cats else "app", "est": int(d.get("InstallSize") or 0)})
    return out


def detect_programs() -> Programs:
    P = Programs()
    # 1) lojas de jogos: caminhos exatos
    for g in _steam_games():
        p = P.find(g["name"]) or P._new(g["name"], g["kind"], source="Steam")
        p["est"] = max(p["est"], g["est"])
        for i, r in enumerate(g["roots"]):
            P.add_root(p, r, installed=(i == 0))
        p["installed"] = True
    for g in _epic_games():
        p = P.find(g["name"]) or P._new(g["name"], g["kind"], source="Epic Games")
        p["est"] = max(p["est"], g["est"])
        p["kind"] = g["kind"] if p["kind"] == "app" else p["kind"]
        P.add_root(p, g["root"], installed=True)
        p["installed"] = True
    for d in glob.glob(os.path.join(SYSDRIVE, "XboxGames", "*")):
        if os.path.isdir(d):
            name = os.path.basename(d)
            p = P.find(name) or P._new(name, "game", source="Xbox")
            p["kind"] = "game"
            P.add_root(p, d, installed=True)
    # 2) programas conhecidos (juntam várias pastas espalhadas)
    for name, kind, keys, pats in KNOWN:
        p = P.find(name) or P._new(name, kind, keys=set(keys), source="Conhecido")
        p["keys"] |= set(keys)
        for pat in pats:
            for path in _expand(pat):
                installed = not pat.startswith("pkg:") and any(L(path).startswith(x + os.sep) for x in (PF_L, PF86_L, L(os.path.join(LOCAL, "Programs"))))
                P.add_root(p, path, installed=installed)
    P._keys = []
    # 3) registro do Windows
    regs = _registry_entries()
    loc_count = defaultdict(int)
    for r in regs:
        if r["location"]:
            loc_count[L(r["location"])] += 1
    for r in regs:
        p = P.find(r["name"])
        if p is None:
            path_l = L(r["location"])
            game = any(h in path_l for h in GAME_PATH_HINTS) or (
                r["publisher"].lower() in GAME_PUBLISHERS and not re.search(r"launcher|\bapp\b|connect|redist", r["name"], re.I))
            p = P._new(clean_name(r["name"]), "game" if game else "app", source="Windows")
        for k in ("publisher", "version", "uninstall"):
            if not p.get(k):
                p[k] = r[k]
        p["est"] = max(p["est"], r["est"])
        p["installed"] = True
        if r["location"] and loc_count[L(r["location"])] == 1:
            P.add_root(p, r["location"], installed=True)
    P._keys = []
    # 4) pastas de dados espalhadas (AppData, ProgramData, Documentos...) que batem com o nome do programa
    def scan_parent(parent, depth, games_only=False):
        try:
            entries = list(os.scandir(parent))
        except OSError:
            return
        for e in entries:
            try:
                if not e.is_dir(follow_symlinks=False) or e.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    continue
            except (OSError, AttributeError):
                continue
            if L(e.path) in P.roots or L(e.path) in TEMP_DIRS:
                continue
            p = P.match_folder(e.name)
            if p and (not games_only or p["kind"] == "game"):
                P.add_root(p, e.path)
            elif depth > 1 and (norm(e.name) in GENERIC_DIRS or parent in (LOCALLOW,)):
                scan_parent(e.path, depth - 1, games_only)

    for parent, depth, games_only in ((LOCAL, 2, False), (ROAMING, 2, False), (LOCALLOW, 2, False),
                                      (PROGDATA, 2, False), (PF, 1, False), (PF86, 1, False),
                                      (os.path.join(DOCUMENTS, "My Games"), 1, True), (DOCUMENTS, 1, True),
                                      (os.path.join(HOME, "Saved Games"), 1, True),
                                      (os.path.join(PF, "Epic Games"), 1, False), (os.path.join(PF86, "Epic Games"), 1, False)):
        scan_parent(parent, depth, games_only)
    return P


# ---------------------------------------------------------------- varredura
FL_DL, FL_USER, FL_TEMPDIR = 1, 2, 4
DAY = 86400
IS_WIN = sys.platform == "win32"


def _dir_ctx_full(path: str):
    """Contexto inicial para a pasta raiz da varredura (usa prefixos)."""
    pl = L(path)
    under = lambda x: pl == x or pl.startswith(x + os.sep)
    dircat = None
    if under(WINDIR_L) or under(WINOLD_L) or "system volume information" in pl or under(L(os.path.join(SYSDRIVE, "Recovery"))):
        dircat = "sistema"
    elif "$recycle.bin" in pl:
        dircat = "lixeira"
    elif any(under(x) for x in (LOCAL_L, ROAMING_L, LOCALLOW_L, PROGDATA_L)):
        dircat = "appdata"
    elif under(PF_L) or under(PF86_L):
        dircat = "programas"
    flags = 0
    if under(DOWNLOADS_L):
        flags |= FL_DL
    if (under(HOME_L) or any(under(x) for x in USER_FOLDERS_L)) and dircat is None:
        flags |= FL_USER
    if pl in TEMP_DIRS:
        flags |= FL_TEMPDIR
    junk = None
    if any(under(t) and pl != t for t in TEMP_DIRS):
        junk = "temp"
    return dircat, flags, junk


EXACT_DIRCAT = {WINDIR_L: "sistema", WINOLD_L: "sistema", L(os.path.join(SYSDRIVE, "Recovery")): "sistema",
                L(os.path.join(SYSDRIVE, "System Volume Information")): "sistema",
                L(os.path.join(SYSDRIVE, "$WinREAgent")): "sistema", L(os.path.join(SYSDRIVE, "$Recycle.Bin")): "lixeira",
                LOCAL_L: "appdata", ROAMING_L: "appdata", LOCALLOW_L: "appdata", PROGDATA_L: "appdata",
                PF_L: "programas", PF86_L: "programas"}


def scan(root: str, programs: Programs, progress=None, folder_depth: int = 5, cancel=None):
    root = os.path.abspath(root)
    root_l = L(root)
    root_depth = root.rstrip(os.sep).count(os.sep)
    now = time.time()
    prog_of_root = [pid for _, pid in programs.root_list]
    root_size = defaultdict(int)
    root_count = defaultdict(int)
    cat_size = defaultdict(int)
    cat_count = defaultdict(int)
    ext_size = defaultdict(int)
    folder_size = defaultdict(int)
    top_files = []
    top_by_cat = defaultdict(list)
    junk_dirs = defaultdict(lambda: [0, 0])            # (regra, pasta) -> [bytes, arquivos]
    junk_files = defaultdict(list)                     # regra -> heap (bytes, caminho)
    junk_totals = defaultdict(lambda: [0, 0])
    junk_newest = {}                                   # (regra, pasta) -> mtime mais recente lá dentro
    dup_cand = defaultdict(list)
    errors = files = 0
    total_bytes = 0
    t0 = time.time()
    last_report = 0.0

    # contexto de pasta: (índice da raiz de programa, regra de lixo, pasta-raiz do lixo, categoria da pasta, flags)
    dircat, flags, junk = _dir_ctx_full(root)
    rid, best = -1, 0
    for i, (p, _) in enumerate(programs.root_list):
        pl = L(p)
        if (root_l == pl or root_l.startswith(pl + os.sep)) and len(pl) > best:
            rid, best = i, len(pl)
    stack = [(root, (rid, junk, root if junk else None, dircat, flags))]
    roots_map = programs.roots
    is_game = [programs.items[pid]["kind"] == "game" for pid in prog_of_root]

    while stack:
        d, ctx = stack.pop()
        if cancel and cancel():
            break
        rid, junk, junk_root, dircat, flags = ctx
        try:
            it = os.scandir(d)
        except OSError:
            errors += 1
            continue
        parent_depth = d.rstrip(os.sep).count(os.sep) - root_depth
        d_l = L(d)
        with it:
            for e in it:
                try:
                    if e.is_symlink():
                        continue
                    st = e.stat(follow_symlinks=False)
                    if getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        continue
                    if e.is_dir(follow_symlinks=False):
                        pl = L(e.path)
                        nl = e.name.lower()
                        c_rid = roots_map.get(pl, rid)
                        c_dircat = EXACT_DIRCAT.get(pl, dircat)
                        if not os.path.splitdrive(d_l)[1].strip(os.sep):  # pasta na raiz de qualquer disco
                            if nl == "$recycle.bin":
                                c_dircat = "lixeira"
                            elif nl in ("system volume information", "recovery", "$winreagent"):
                                c_dircat = "sistema"
                        c_flags = flags & ~FL_TEMPDIR
                        if pl == DOWNLOADS_L:
                            c_flags |= FL_DL
                        if pl == HOME_L or pl in USER_FOLDERS_L:  # inclui pastas movidas para outro disco
                            c_flags |= FL_USER
                        if nl.startswith(".") and d_l == HOME_L:
                            c_dircat = "appdata"  # pastas ocultas de ferramentas (.cache, .local, .vscode...)
                        if c_dircat in ("appdata", "programas", "sistema") or nl in PROJECT_JUNK:
                            c_flags &= ~FL_USER
                        if pl in TEMP_DIRS:
                            c_flags |= FL_TEMPDIR
                        c_junk, c_jroot = junk, junk_root
                        if c_junk is None:
                            if flags & FL_TEMPDIR:
                                c_junk = "temp"
                            elif pl == WINOLD_L:
                                c_junk = "winold"
                            elif pl == WINUPDATE_L:
                                c_junk = "winupdate"
                            elif pl in DEV_CACHES:
                                c_junk = "devcache"
                            elif (nl in PROJECT_JUNK and (flags & FL_USER) and ".git" not in pl.split(os.sep)
                                  and os.path.exists(os.path.join(d, "package.json"))):
                                c_junk = "node"
                            elif pl in TEMP_DIRS:
                                pass  # o conteúdo da Temp vira item a item, não a pasta inteira
                            elif d_l == DOWNLOADS_L and INSTALLER_RE.search(nl):
                                c_junk = "downloads"  # pasta de instalação baixada (ex.: ..._Installation_Package)
                            elif unsafe_junk(pl):
                                pass
                            elif nl in ALWAYS_CACHE or (nl in CACHE_NAMES and c_dircat == "appdata"):
                                c_junk = "cache"
                            elif nl in CRASH_NAMES and c_dircat == "appdata":
                                c_junk = "logs"
                            elif c_dircat == "lixeira" and dircat != "lixeira":
                                c_junk = "lixeira"
                            if c_junk:
                                c_jroot = e.path
                        stack.append((e.path, (c_rid, c_junk, c_jroot, c_dircat, c_flags)))
                        continue
                except OSError:
                    errors += 1
                    continue

                size = st.st_size
                files += 1
                total_bytes += size
                nl = e.name.lower()
                ext = os.path.splitext(nl)[1]
                f_junk = junk
                # no Windows st_ctime é a data de criação: um arquivo extraído agora pode ter data de modificação antiga
                touched = max(st.st_mtime, getattr(st, "st_birthtime", st.st_ctime) if IS_WIN else st.st_mtime)
                # categoria
                if dircat == "lixeira":
                    cat = "lixeira"
                elif rid >= 0:
                    cat = "jogos" if is_game[rid] else "programas"
                elif nl in SYSTEM_MEM:
                    cat = "memoria"
                elif junk in ("temp", "cache", "devcache", "winupdate") or flags & FL_TEMPDIR:
                    cat = "cache"
                elif junk == "logs" or ext in (".dmp", ".etl") or (ext == ".log" and size >= 1 << 20):
                    cat = "logs"
                elif dircat == "sistema" or junk == "winold":
                    cat = "sistema"
                elif dircat in ("programas", "appdata"):
                    cat = dircat
                else:
                    cat = EXT_TO_CAT.get(ext, "outros")
                cat_size[cat] += size
                cat_count[cat] += 1
                ext_size[ext or "(sem extensão)"] += size
                if rid >= 0:
                    root_size[rid] += size
                    root_count[rid] += 1

                # sugestões de limpeza
                if f_junk:
                    jt = junk_dirs[(f_junk, junk_root)]
                    jt[0] += size
                    jt[1] += 1
                    if touched > junk_newest.get((f_junk, junk_root), 0):
                        junk_newest[(f_junk, junk_root)] = touched
                    junk_totals[f_junk][0] += size
                    junk_totals[f_junk][1] += 1
                else:
                    rule = None
                    age = now - touched
                    if flags & FL_TEMPDIR:
                        rule = "temp" if age > MIN_AGE_DAYS["temp"] * DAY else None
                    elif (dircat in ("appdata", "programas") and not flags & FL_USER
                          and (ext == ".dmp" or (ext in (".log", ".etl") and size >= 5 << 20))
                          and not unsafe_junk(d_l)):
                        rule = "logs"
                    elif (flags & FL_DL and age > MIN_AGE_DAYS["downloads"] * DAY
                          and ((d_l == DOWNLOADS_L and ext in DOWNLOAD_JUNK_EXT)
                               or (ext in INSTALLER_EXT and INSTALLER_RE.search(nl)))):
                        # na raiz de Downloads: instaladores e compactados; em subpastas só o que se chama
                        # "setup/install" (subpastas costumam ser apps portáteis ou projetos)
                        rule = "downloads"
                    elif flags & FL_USER and rid < 0 and size >= 300 << 20 and now - st.st_mtime > 365 * DAY:
                        rule = "antigos"
                    if rule:
                        junk_totals[rule][0] += size
                        junk_totals[rule][1] += 1
                        h = junk_files[rule]
                        item = (size, e.path)
                        if len(h) < 400:
                            heapq.heappush(h, item)
                        elif size > h[0][0]:
                            heapq.heapreplace(h, item)
                    # duplicados só de arquivos "soltos" (fotos, vídeos, documentos...). Texturas, modelos e
                    # código ficam de fora: projetos referenciam a cópia que está em cada pasta.
                    if (flags & FL_USER and rid < 0 and size >= 20 << 20 and cat in DUP_CATS
                            and ".tmp.drive" not in d_l and not unsafe_junk(d_l)):
                        dup_cand[size].append((e.path, st.st_mtime))

                # tamanho das pastas (até folder_depth níveis abaixo da raiz)
                parent = d
                depth = parent_depth
                while depth > folder_depth:
                    parent = os.path.dirname(parent)
                    depth -= 1
                while True:
                    folder_size[parent] += size
                    if len(parent) <= len(root):
                        break
                    parent = os.path.dirname(parent)

                item = (size, e.path, cat, rid)
                if len(top_files) < 300:
                    heapq.heappush(top_files, item)
                elif size > top_files[0][0]:
                    heapq.heapreplace(top_files, item)
                h = top_by_cat[cat]
                if len(h) < 60:
                    heapq.heappush(h, item)
                elif size > h[0][0]:
                    heapq.heapreplace(h, item)

        t = time.time()
        if progress and t - last_report > 0.4:
            last_report = t
            progress(files, total_bytes, d, t - t0)

    return {
        "root": root, "files": files, "errors": errors, "seconds": time.time() - t0, "scanned": total_bytes,
        "cat_size": dict(cat_size), "cat_count": dict(cat_count), "ext_size": dict(ext_size),
        "folder_size": folder_size, "top_files": sorted(top_files, reverse=True),
        "top_by_cat": {c: sorted(h, reverse=True) for c, h in top_by_cat.items()},
        "root_size": dict(root_size), "root_count": dict(root_count),
        "junk_dirs": dict(junk_dirs), "junk_files": {k: sorted(v, reverse=True) for k, v in junk_files.items()},
        "junk_totals": {k: list(v) for k, v in junk_totals.items()}, "junk_newest": junk_newest, "dup_cand": dup_cand,
    }


# ---------------------------------------------------------------- duplicados
def _quick_hash(path, size):
    h = hashlib.blake2b(digest_size=16)
    h.update(str(size).encode())
    with open(path, "rb") as f:
        h.update(f.read(1 << 20))
        if size > 2 << 20:
            f.seek(-(1 << 20), os.SEEK_END)
            h.update(f.read(1 << 20))
    return h.hexdigest()


def _full_hash(path):
    h = hashlib.blake2b(digest_size=20)
    with open(path, "rb") as f:
        for buf in iter(lambda: f.read(8 << 20), b""):
            h.update(buf)
    return h.hexdigest()


def find_duplicates(dup_cand, limit=4000, cancel=None):
    groups = sorted(((s, ps) for s, ps in dup_cand.items() if len(ps) > 1), key=lambda x: -x[0])
    out = []
    hashed = 0
    for size, ps in groups:
        if hashed > limit or (cancel and cancel()):
            break
        buckets = defaultdict(list)
        for p, mt in ps:
            try:
                buckets[_quick_hash(p, size)].append((p, mt))
                hashed += 1
            except OSError:
                pass
        confirmed = defaultdict(list)
        for same in buckets.values():
            if len(same) < 2:
                continue
            for p, mt in same:  # começo e fim iguais: confere o arquivo inteiro antes de chamar de cópia
                if cancel and cancel():
                    break
                try:
                    confirmed[_full_hash(p)].append((p, mt))
                except OSError:
                    pass
        for same in confirmed.values():
            if len(same) < 2:
                continue
            # mantém a cópia que não está em Downloads e é a mais antiga
            same.sort(key=lambda x: (L(x[0]).startswith(DOWNLOADS_L), x[1]))
            keep = same[0][0]
            for p, _ in same[1:]:
                out.append((size, p, keep))
    return out


# ---------------------------------------------------------------- sugestões
RULES = {
    "temp": ("Arquivos temporários", "Pastas Temp do Windows e dos programas, sem uso há mais de 2 dias. Arquivos em uso são pulados.", "seguro", "delete"),
    "cache": ("Cache de aplicativos, navegadores e jogos", "Navegadores, Discord, launchers e drivers de vídeo recriam esses arquivos sozinhos. Feche os programas antes. Depois de limpar o cache de shaders (NVIDIA/AMD), os jogos podem demorar um pouco mais para abrir na primeira vez.", "seguro", "delete"),
    "devcache": ("Cache de ferramentas de programação", "npm, pip, Gradle e afins baixam de novo o que precisarem.", "seguro", "delete"),
    "logs": ("Logs e relatórios de erro", "Despejos de memória (.dmp) e logs grandes de programas que travaram.", "seguro", "delete"),
    "lixeira": ("Lixeira", "Itens que você já apagou e continuam ocupando espaço.", "seguro", "empty"),
    "downloads": ("Instaladores e compactados antigos em Downloads", "Instaladores e compactados na pasta Downloads (e pastas de instalação) sem uso há mais de 30 dias. Confira se não são arquivos seus.", "revisar", "recycle"),
    "dups": ("Arquivos duplicados", "Cópias idênticas (mesmo tamanho e conteúdo). A cópia mais antiga, fora de Downloads, é mantida.", "revisar", "recycle"),
    "restos": ("Restos de programas desinstalados", "Pastas de dados de programas que não estão mais instalados.", "revisar", "recycle"),
    "node": ("Dependências e builds de projetos", "Pastas node_modules, .next e afins. Voltam com 'npm install' ou ao compilar de novo.", "revisar", "delete"),
    "antigos": ("Arquivos grandes esquecidos", "Mais de 300 MB e sem alteração há mais de 1 ano. Bons candidatos para mover ao Google Drive.", "revisar", "drive"),
    "winupdate": ("Arquivos do Windows Update", "Instaladores de atualizações já aplicadas. Limpe pela Limpeza de Disco do Windows.", "sistema", "cleanmgr"),
    "winold": ("Instalação anterior do Windows (Windows.old)", "Só serve para voltar à versão anterior do Windows. Limpe pela Limpeza de Disco.", "sistema", "cleanmgr"),
}


def build_suggestions(r, programs: Programs, dups, root_sizes):
    sug = {k: {"id": k, "title": v[0], "desc": v[1], "risk": v[2], "action": v[3], "total": 0, "count": 0, "items": []}
           for k, v in RULES.items()}
    now = time.time()
    for (rule, path), (size, count) in r["junk_dirs"].items():
        s = sug[rule]
        min_age = MIN_AGE_DAYS.get(rule)
        if min_age and now - r.get("junk_newest", {}).get((rule, path), 0) < min_age * DAY:
            s["total"] -= size   # mexido há pouco: provavelmente em uso (instalação, sessão aberta...)
            s["count"] -= count
            continue
        s["items"].append([path, size, 1, ""])
    for rule, (size, count) in r["junk_totals"].items():
        sug[rule]["total"] += size
        sug[rule]["count"] += count
    for rule, items in r["junk_files"].items():
        sug[rule]["items"] += [[p, s, 0, ""] for s, p in items]
    for size, p, keep in dups:
        sug["dups"]["items"].append([p, size, 0, keep])
        sug["dups"]["total"] += size
        sug["dups"]["count"] += 1
    for i, (path, pid) in enumerate(programs.root_list):
        p = programs.items[pid]
        size = root_sizes.get(i, 0)
        if p["installed"] or p["name"] in NEVER_LEFTOVER or size < 1 << 20:
            continue
        try:
            recent = time.time() - os.stat(path).st_mtime < 60 * DAY
        except OSError:
            recent = True
        if not recent:
            sug["restos"]["items"].append([path, size, 1, p["name"]])
            sug["restos"]["total"] += size
            sug["restos"]["count"] += 1
    out = []
    for s in sug.values():
        s["items"].sort(key=lambda x: -x[1])
        s["items_total"] = len(s["items"])
        s["items"] = s["items"][:400]
        if s["action"] in ("delete", "recycle", "drive"):
            # só os 400 maiores itens são listados e apagados: o total mostrado é o deles
            listed = sum(x[1] for x in s["items"])
            if listed < s["total"]:
                s["total_all"], s["count_all"] = s["total"], s["count"]
                s["total"] = listed
                jd = r["junk_dirs"]
                s["count"] = sum(jd.get((s["id"], x[0]), (0, 1))[1] if x[2] else 1 for x in s["items"])
        if s["total"] > 0 or s["items"]:
            out.append(s)
    order = {"seguro": 0, "revisar": 1, "sistema": 2}
    out.sort(key=lambda s: (order[s["risk"]], -s["total"]))
    return out


# ---------------------------------------------------------------- dados para o dashboard
WEEKDAYS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
MONTHS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def build_data(r, programs: Programs, disk, prev, dups) -> dict:
    scanned = r["scanned"]
    cat_ids = [c for c, _, _ in CATEGORIES if r["cat_size"].get(c)]
    cats_sorted = sorted(cat_ids, key=lambda c: -r["cat_size"][c])
    slot = {c: i + 1 for i, c in enumerate(cats_sorted[:7])}
    cidx = {c: i for i, c in enumerate(cats_sorted)}
    group_of = {c: g for c, _, g in CATEGORIES}
    prev_cats = (prev or {}).get("cats", {})
    cats = [{"id": c, "name": CAT_NAME[c], "group": group_of[c], "size": r["cat_size"][c],
             "count": r["cat_count"].get(c, 0), "slot": slot.get(c, 0),
             "prev": prev_cats.get(c) if prev else None} for c in cats_sorted]

    # programas: soma de todas as pastas de cada programa
    psize = defaultdict(int)
    pcount = defaultdict(int)
    proots = defaultdict(list)
    for i, (path, pid) in enumerate(programs.root_list):
        s = r["root_size"].get(i, 0)
        psize[pid] += s
        pcount[pid] += r["root_count"].get(i, 0)
        proots[pid].append([path, s])
    progs = []
    for p in programs.items:
        size = psize[p["id"]]
        if not size and not p["est"]:
            continue
        if not p["installed"] and size < 1 << 20:
            continue
        roots = sorted(proots[p["id"]], key=lambda x: -x[1])
        progs.append({"id": p["id"], "name": p["name"], "kind": p["kind"], "publisher": p["publisher"],
                      "version": p["version"], "size": size, "count": pcount[p["id"]], "est": p["est"],
                      "installed": p["installed"], "uninstall": bool(p["uninstall"]), "source": p["source"],
                      "roots": roots})
    progs.sort(key=lambda p: -(p["size"] or p["est"]))
    pidx = {p["id"]: i for i, p in enumerate(progs)}

    seen = {}
    for s, p, c, rid in r["top_files"] + [x for h in r["top_by_cat"].values() for x in h]:
        seen[p] = (s, c, rid)
    files = sorted(([p, s, cidx[c], pidx.get(programs.root_list[rid][1], -1) if rid >= 0 else -1]
                    for p, (s, c, rid) in seen.items() if c in cidx), key=lambda x: -x[1])

    root = r["root"]
    top_folders = sorted(((p, s) for p, s in r["folder_size"].items() if p != root and os.path.dirname(p) == root),
                         key=lambda x: -x[1])[:12]
    now = datetime.now()
    data = {
        "root": root, "sep": os.sep,
        "date": f"{WEEKDAYS[now.weekday()]}, {now.day} {MONTHS[now.month - 1]} {now.year} · {now:%H:%M}",
        "seconds": round(r["seconds"]), "errors": r["errors"], "files_count": r["files"], "scanned": scanned,
        "disk": {"total": disk.total, "free": disk.free, "used": disk.total - disk.free} if disk else None,
        "cats": cats, "files": files, "top_folders": top_folders, "progs": progs,
        "exts": sorted(r["ext_size"].items(), key=lambda x: -x[1])[:30],
        "suggestions": build_suggestions(r, programs, dups, r["root_size"]),
        "prev": None,
    }
    if prev:
        d = datetime.fromisoformat(prev["date"])
        data["prev"] = {"date": f"{d:%d/%m %H:%M}", "used": prev.get("used"), "files": prev.get("files")}
    return data


def history_entry(r, disk):
    return {"date": datetime.now().isoformat(timespec="minutes"), "root": r["root"],
            "used": (disk.total - disk.free) if disk else r["scanned"], "scanned": r["scanned"],
            "files": r["files"], "cats": r["cat_size"]}
