r"""
Gera docs/demo.html: o dashboard em modo estático com dados FICTÍCIOS,
para a página do projeto e os prints do README.

    python tools/gerar_demo.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import motor  # noqa: E402

G, M = 1024 ** 3, 1024 ** 2
rnd = random.Random(7)
U = r"C:\Users\Usuario"
LOC, ROA = U + r"\AppData\Local", U + r"\AppData\Roaming"

CAT_SIZES = {  # GB
    "jogos": 118.4, "programas": 73.9, "videos": 38.2, "sistema": 31.0, "memoria": 16.0, "cache": 12.4,
    "appdata": 9.6, "compactados": 6.2, "imagens": 5.6, "instaladores": 4.8, "modelos3d": 3.1, "codigo": 2.1,
    "outros": 2.0, "audio": 1.3, "lixeira": 1.2, "documentos": 0.6, "logs": 0.5, "pdfs": 0.4,
}
PREV_DELTA = {"jogos": -6.1, "cache": 2.3, "videos": 1.4, "programas": 0.8, "instaladores": 0.6}

# (nome, tipo, editora, versão, fonte, instalado, [(pasta, GB)])
PROGS = [
    ("Fortnite", "game", "Epic Games", "", "Epic Games", True,
     [(r"C:\Program Files\Epic Games\Fortnite", 37.1), (LOC + r"\FortniteGame", 3.3)]),
    ("Forza Horizon 5", "game", "Microsoft", "", "Xbox", True, [(r"C:\XboxGames\Forza Horizon 5", 31.8)]),
    ("Counter-Strike 2", "game", "Valve", "", "Steam", True,
     [(r"C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Global Offensive", 33.6),
      (r"C:\Program Files (x86)\Steam\steamapps\shadercache\730", 0.9)]),
    ("Adobe (apps e dados)", "app", "Adobe", "", "Programas conhecidos", True,
     [(r"C:\Program Files\Adobe", 21.4), (ROA + r"\Adobe", 3.2), (LOC + r"\Adobe", 1.9),
      (r"C:\ProgramData\Adobe", 1.1), (r"C:\Program Files\Common Files\Adobe", 2.6)]),
    ("NVIDIA", "app", "NVIDIA Corporation", "", "Programas conhecidos", True,
     [(r"C:\Program Files\NVIDIA Corporation", 2.4), (LOC + r"\NVIDIA", 8.7),
      (r"C:\ProgramData\NVIDIA Corporation", 1.8), (r"C:\Windows\System32\DriverStore\FileRepository\nv_dispi.inf_amd64", 1.6)]),
    ("Minecraft", "game", "Mojang", "", "Programas conhecidos", True,
     [(ROA + r"\.minecraft", 4.6), (r"C:\XboxGames\Minecraft Launcher", 0.4)]),
    ("Roblox", "game", "Roblox Corporation", "", "Programas conhecidos", True,
     [(LOC + r"\Roblox", 3.9), (ROA + r"\Roblox", 0.2)]),
    ("Microsoft Office", "app", "Microsoft", "16.0", "Registro do Windows", True,
     [(r"C:\Program Files\Microsoft Office", 4.1), (LOC + r"\Microsoft\Office", 0.6)]),
    ("Google Chrome", "app", "Google LLC", "131.0", "Registro do Windows", True,
     [(r"C:\Program Files\Google\Chrome", 0.6), (LOC + r"\Google\Chrome", 3.4)]),
    ("Microsoft Edge", "app", "Microsoft", "131.0", "Registro do Windows", True,
     [(r"C:\Program Files (x86)\Microsoft\Edge", 0.7), (LOC + r"\Microsoft\Edge", 2.1),
      (r"C:\Program Files (x86)\Microsoft\EdgeWebView", 0.6)]),
    ("Blender", "app", "Blender Foundation", "4.3", "Registro do Windows", True,
     [(r"C:\Program Files\Blender Foundation", 1.4), (ROA + r"\Blender Foundation", 0.3)]),
    ("Discord", "app", "Discord Inc.", "", "Programas conhecidos", True,
     [(LOC + r"\Discord", 0.5), (ROA + r"\discord", 0.9)]),
    ("Steam", "app", "Valve", "", "Steam", True, [(r"C:\Program Files (x86)\Steam", 1.3)]),
    ("Visual Studio Code", "app", "Microsoft", "1.96", "Registro do Windows", True,
     [(LOC + r"\Programs\Microsoft VS Code", 0.4), (ROA + r"\Code", 0.6), (U + r"\.vscode", 0.3)]),
    ("Spotify", "app", "Spotify AB", "", "Programas conhecidos", True,
     [(ROA + r"\Spotify", 0.4), (LOC + r"\Spotify", 0.8)]),
    ("OBS Studio", "app", "OBS Project", "31.0", "Registro do Windows", True,
     [(r"C:\Program Files\obs-studio", 0.5), (ROA + r"\obs-studio", 0.1)]),
    ("WhatsApp", "app", "WhatsApp Inc.", "", "Programas conhecidos", True,
     [(LOC + r"\Packages\5319275A.WhatsAppDesktop_cv1g1gvanyjgm", 1.1)]),
    ("Valorant", "game", "Riot Games", "", "Registro do Windows", False,
     [(r"C:\ProgramData\Riot Games", 0.7), (LOC + r"\VALORANT", 0.4)]),
]

FILES = [  # (caminho, MB, categoria, programa ou None)
    (U + r"\Videos\Gravação de tela 2026-11-07.mp4", 13600, "videos", None),
    (r"C:\pagefile.sys", 10752, "memoria", None),
    (r"C:\hiberfil.sys", 6340, "memoria", None),
    (U + r"\Videos\Viagem praia 4K.mp4", 4610, "videos", None),
    (r"C:\Program Files\Epic Games\Fortnite\FortniteGame\Content\Paks\pakchunk10-WindowsClient.ucas", 4120, "jogos", "Fortnite"),
    (r"C:\XboxGames\Forza Horizon 5\Content\media\Stripped\Cars.zip", 3870, "jogos", "Forza Horizon 5"),
    (U + r"\Downloads\Windows11_23H2.iso", 6200, "instaladores", None),
    (U + r"\Videos\Aniversário.mov", 2900, "videos", None),
    (r"C:\Program Files\Adobe\Adobe Premiere Pro 2025\Adobe Premiere Pro.exe", 1100, "programas", "Adobe (apps e dados)"),
    (U + r"\Documents\Backup celular 2024.zip", 2700, "compactados", None),
    (U + r"\Desktop\Projeto final\render_v3.mp4", 2100, "videos", None),
    (LOC + r"\NVIDIA\DXCache\shaders_9a1f.bin", 820, "cache", None),
    (U + r"\Pictures\Fotos 2025\IMG_4510.HEIC", 41, "imagens", None),
    (U + r"\Music\Playlist festa.flac", 64, "audio", None),
    (U + r"\Documents\Contrato aluguel.pdf", 12, "pdfs", None),
    (U + r"\Documents\Planilha gastos 2026.xlsx", 3, "documentos", None),
    (U + r"\Desktop\Cenário\casa.blend", 640, "modelos3d", None),
    (U + r"\Projetos\site\node_modules\@next\swc-win32-x64-msvc\next-swc.node", 120, "codigo", None),
]


def gb(x):
    return int(x * G)


def build():
    cats_sorted = sorted(CAT_SIZES, key=lambda c: -CAT_SIZES[c])
    group = {c: g for c, _, g in motor.CATEGORIES}
    cats = [{"id": c, "name": motor.CAT_NAME[c], "group": group[c], "size": gb(CAT_SIZES[c]),
             "count": int(CAT_SIZES[c] * rnd.randint(900, 4000)), "slot": i + 1 if i < 7 else 0,
             "prev": gb(CAT_SIZES[c] - PREV_DELTA.get(c, 0))} for i, c in enumerate(cats_sorted)]
    cidx = {c: i for i, c in enumerate(cats_sorted)}

    progs = []
    for name, kind, pub, ver, src, inst, roots in PROGS:
        roots = sorted(([p, gb(s)] for p, s in roots), key=lambda x: -x[1])
        size = sum(s for _, s in roots)
        progs.append({"id": len(progs), "name": name, "kind": kind, "publisher": pub, "version": ver,
                      "size": size, "count": size // (3 * M), "est": 0, "installed": inst, "uninstall": inst,
                      "source": src, "roots": roots})
    progs.sort(key=lambda p: -p["size"])
    for i, p in enumerate(progs):
        p["id"] = i
    pidx = {p["name"]: i for i, p in enumerate(progs)}

    files = [[p, mb * M, cidx[c], pidx.get(prog, -1)] for p, mb, c, prog in FILES]
    for c in cats_sorted:  # completa cada categoria com arquivos menores
        for k in range(6):
            files.append([rf"{U}\Documents\Arquivos\{motor.CAT_NAME[c]} {k + 1}.dat", rnd.randint(30, 400) * M, cidx[c], -1])
    files.sort(key=lambda x: -x[1])

    def rule(rid, items, count):
        title, desc, risk, action = motor.RULES[rid]
        items = sorted(([p, int(mb * M), d, note] for p, mb, d, note in items), key=lambda x: -x[1])
        return {"id": rid, "title": title, "desc": desc, "risk": risk, "action": action,
                "total": sum(i[1] for i in items), "count": count, "items": items, "items_total": len(items)}

    sug = [
        rule("cache", [(LOC + r"\NVIDIA\DXCache", 8100, 1, ""),
                       (LOC + r"\Google\Chrome\User Data\Default\Cache", 1240, 1, ""),
                       (LOC + r"\Google\Chrome\User Data\Default\Code Cache", 520, 1, ""),
                       (ROA + r"\discord\Cache", 610, 1, ""),
                       (LOC + r"\Microsoft\Edge\User Data\Default\Cache", 430, 1, ""),
                       (LOC + r"\EpicGamesLauncher\Saved\webcache_4430\Cache", 210, 1, ""),
                       (LOC + r"\Steam\htmlcache\Default\Cache", 180, 1, ""),
                       (ROA + r"\Spotify\Data", 640, 1, "")], 41230),
        rule("devcache", [(LOC + r"\npm-cache", 1900, 1, ""), (LOC + r"\pip\cache", 380, 1, "")], 9120),
        rule("temp", [(LOC + r"\Temp\NVIDIA Corporation", 410, 1, ""), (LOC + r"\Temp\chrome_installer", 160, 1, ""),
                      (LOC + r"\Temp\setup_log.txt", 2, 0, "")], 980),
        rule("logs", [(LOC + r"\CrashDumps", 310, 1, ""), (r"C:\ProgramData\NVIDIA Corporation\NVIDIA App\Logs", 90, 1, ""),
                      (LOC + r"\FortniteGame\Saved\Logs", 40, 1, "")], 512),
        rule("lixeira", [(r"C:\$Recycle.Bin", 1230, 1, "")], 84),
        rule("downloads", [(U + r"\Downloads\Windows11_23H2.iso", 6200, 0, ""),
                           (U + r"\Downloads\DiscordSetup.exe", 139, 0, ""),
                           (U + r"\Downloads\OBS-Studio-31.0-Windows-Installer.exe", 178, 0, ""),
                           (U + r"\Downloads\fotos-casamento.zip", 860, 0, ""),
                           (U + r"\Downloads\ChromeSetup.exe", 13, 0, "")], 5),
        rule("dups", [(U + r"\Downloads\Aniversário.mov", 2900, 0, U + r"\Videos\Aniversário.mov"),
                      (U + r"\Desktop\Backup celular 2024 (1).zip", 2700, 0, U + r"\Documents\Backup celular 2024.zip")], 2),
        rule("node", [(U + r"\Projetos\site\node_modules", 620, 1, ""), (U + r"\Projetos\site\.next", 340, 1, "")], 38110),
        rule("restos", [(r"C:\ProgramData\Riot Games", 700, 1, "Valorant"), (LOC + r"\VALORANT", 400, 1, "Valorant")], 2210),
        rule("antigos", [(U + r"\Videos\Gravação de tela 2025-01-12.mp4", 3400, 0, ""),
                         (U + r"\Documents\Backup HD antigo.zip", 2100, 0, "")], 2),
        rule("winupdate", [(r"C:\Windows\SoftwareDistribution\Download", 1100, 1, "")], 310),
    ]
    order = {"seguro": 0, "revisar": 1, "sistema": 2}
    sug.sort(key=lambda s: (order[s["risk"]], -s["total"]))

    scanned = sum(c["size"] for c in cats)
    total = 476 * G
    used = scanned + 9 * G
    exts = [[".ucas", gb(52)], [".pak", gb(41)], [".mp4", gb(31)], [".dll", gb(18)], [".sys", gb(16.3)],
            [".exe", gb(9.8)], [".bin", gb(8.4)], [".zip", gb(6.1)], [".mov", gb(5.2)], [".iso", gb(6.2)],
            [".jpg", gb(3.1)], [".heic", gb(1.9)], [".blend", gb(1.7)], [".js", gb(0.9)], [".mp3", gb(0.8)],
            [".pdf", gb(0.4)]]
    exts.sort(key=lambda x: -x[1])
    return {
        "root": "C:\\", "sep": "\\", "date": "ter, 1 dez 2026 · 20:15", "seconds": 24, "errors": 212,
        "files_count": 612437, "scanned": scanned, "disk": {"total": total, "free": total - used, "used": used},
        "cats": cats, "files": files, "top_folders": [], "progs": progs, "exts": exts, "suggestions": sug,
        "prev": {"date": "24/11 19:40", "used": used - int(2.6 * G), "files": 598210},
    }


BANNER = ('<style>.demo-bar{background:#2f6bff;color:#fff;font:500 13px Outfit,system-ui,sans-serif;text-align:center;'
          'padding:8px 12px;line-height:1.4}.demo-bar a{color:#fff}'
          '@media (max-width:760px){.demo-bar{font-size:12px;padding:7px 10px}.demo-bar .long{display:none}}</style>'
          '<div class="demo-bar">Demonstração com dados fictícios<span class="long"> · no seu PC dá para apagar, '
          'limpar e mover para o Google Drive</span> · <a href="./">página do projeto</a></div>')


def main():
    data = json.dumps(build(), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = (HERE / "dashboard_template.html").read_text(encoding="utf-8")
    html = html.replace("__DATA__", data).replace("__LIVE__", "false")
    html = html.replace("<body>", "<body>" + BANNER, 1)
    html = html.replace("<title>Analisador de Armazenamento</title>",
                        "<title>Demonstração · Analisador de Armazenamento</title>", 1)
    out = HERE / "docs" / "demo.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print("Gerado:", out)


if __name__ == "__main__":
    main()
