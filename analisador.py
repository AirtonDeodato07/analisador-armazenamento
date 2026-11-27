"""
Analisador de Armazenamento
---------------------------
Varre um disco (ou pasta), classifica os arquivos por categoria
(Programas, Documentos, PDFs, Imagens, Vídeos...), mostra onde estão os
maiores arquivos/pastas e lista os programas instalados com seus tamanhos.
Gera um relatório HTML e abre no navegador.

Uso:
    python analisador.py                 # analisa C:\\
    python analisador.py D:\\            # analisa outro disco
    python analisador.py "C:\\Users\\Eu" # analisa uma pasta
    python analisador.py --no-open       # não abre o navegador
"""
from __future__ import annotations

import argparse
import heapq
import html
import json
import os
import shutil
import stat
import sys
import time
import webbrowser
from collections import defaultdict
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------- categorias
CATEGORIES = {
    "PDFs": {".pdf"},
    "Documentos": {
        ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".xls", ".xlsx", ".xlsm",
        ".ods", ".csv", ".ppt", ".pptx", ".odp", ".pages", ".numbers", ".key",
        ".epub", ".mobi", ".one", ".pub", ".xps",
    },
    "Imagens": {
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".heic",
        ".heif", ".raw", ".cr2", ".nef", ".arw", ".dng", ".svg", ".ico", ".psd",
        ".ai", ".xcf", ".avif",
    },
    "Vídeos": {
        ".mp4", ".mkv", ".mov", ".avi", ".wmv", ".flv", ".webm", ".m4v", ".mpg",
        ".mpeg", ".3gp", ".ts", ".mts", ".m2ts",
    },
    "Áudio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma", ".opus", ".aiff"},
    "Compactados e instaladores": {
        ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso", ".img",
        ".msi", ".msix", ".appx", ".cab",
    },
    "Executáveis e bibliotecas": {".exe", ".dll", ".sys", ".so", ".dylib", ".bin", ".pak", ".ocx"},
    "Código e projetos": {
        ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".html", ".css", ".java",
        ".c", ".cpp", ".h", ".hpp", ".cs", ".go", ".rs", ".php", ".rb", ".lua",
        ".luau", ".sql", ".sh", ".ps1", ".bat", ".yml", ".yaml", ".xml", ".uasset",
        ".umap", ".blend", ".rbxl", ".rbxlx", ".unity", ".prefab",
    },
}
EXT_TO_CAT = {ext: cat for cat, exts in CATEGORIES.items() for ext in exts}

# Pastas classificadas pelo LOCAL, antes da extensão
WIN = os.environ.get("SystemRoot", r"C:\Windows").lower()
PATH_RULES = [
    ("Sistema (Windows)", [WIN, r"c:\$recycle.bin", r"c:\system volume information",
                           r"c:\recovery", r"c:\pagefile.sys", r"c:\hiberfil.sys",
                           r"c:\swapfile.sys", r"c:\$winreagent"]),
    ("Programas e aplicativos", [
        os.environ.get("ProgramFiles", r"C:\Program Files").lower(),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)").lower(),
        os.environ.get("ProgramData", r"C:\ProgramData").lower(),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "programs").lower(),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "microsoft", "windowsapps").lower(),
    ]),
    ("Cache e temporários", [
        os.environ.get("TEMP", "~").lower(),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "temp").lower(),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "packages").lower(),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "npm-cache").lower(),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "pip", "cache").lower(),
    ]),
    ("Dados de aplicativos (AppData)", [
        os.environ.get("LOCALAPPDATA", "~").lower(),
        os.environ.get("APPDATA", "~").lower(),
    ]),
]
SYSTEM_FILES = {"pagefile.sys", "hiberfil.sys", "swapfile.sys", "dumpstack.log.tmp"}

CAT_COLORS = {
    "Programas e aplicativos": "#4f7cff",
    "Sistema (Windows)": "#8a8f98",
    "Dados de aplicativos (AppData)": "#9b6bff",
    "Cache e temporários": "#c9a227",
    "Documentos": "#2fa36b",
    "PDFs": "#e0524d",
    "Imagens": "#e08a2e",
    "Vídeos": "#d64f9c",
    "Áudio": "#2bb3c0",
    "Compactados e instaladores": "#8c6d3f",
    "Executáveis e bibliotecas": "#5a6ccf",
    "Código e projetos": "#3c9d9b",
    "Outros": "#b0b4bb",
}


def classify(path_lower: str, name_lower: str) -> str:
    if name_lower in SYSTEM_FILES:
        return "Sistema (Windows)"
    for cat, prefixes in PATH_RULES:
        for p in prefixes:
            if p and (path_lower == p or path_lower.startswith(p + os.sep)):
                # Documentos/PDFs dentro de AppData continuam contando como AppData
                return cat
    ext = os.path.splitext(name_lower)[1]
    return EXT_TO_CAT.get(ext, "Outros")


# ---------------------------------------------------------------- varredura
def scan(root: str, folder_depth: int = 4):
    root = os.path.abspath(root)
    root_depth = root.rstrip(os.sep).count(os.sep)
    cat_size = defaultdict(int)
    cat_count = defaultdict(int)
    folder_size = defaultdict(int)          # pasta (até folder_depth níveis) -> bytes
    top_files = []                          # heap (size, path, cat)
    top_by_cat = defaultdict(list)
    ext_size = defaultdict(int)
    errors = 0
    files = 0
    next_report = 200000
    t0 = time.time()

    stack = [root]
    while stack:
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            errors += 1
            continue
        with it:
            for e in it:
                try:
                    if e.is_symlink():
                        continue
                    st = e.stat(follow_symlinks=False)
                    attrs = getattr(st, "st_file_attributes", 0)
                    if attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        continue  # junctions / OneDrive placeholders etc.
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                        continue
                except OSError:
                    errors += 1
                    continue

                size = st.st_size
                files += 1
                pl = e.path.lower()
                nl = e.name.lower()
                cat = classify(os.path.dirname(pl), nl)
                cat_size[cat] += size
                cat_count[cat] += 1
                ext_size[os.path.splitext(nl)[1] or "(sem extensão)"] += size

                # soma o tamanho em cada pasta ancestral até a profundidade limite
                parent = os.path.dirname(e.path)
                parts_depth = parent.rstrip(os.sep).count(os.sep) - root_depth
                while parts_depth > folder_depth:
                    parent = os.path.dirname(parent)
                    parts_depth -= 1
                while True:
                    folder_size[parent] += size
                    if len(parent) <= len(root):
                        break
                    parent = os.path.dirname(parent)

                item = (size, e.path, cat)
                if len(top_files) < 60:
                    heapq.heappush(top_files, item)
                elif size > top_files[0][0]:
                    heapq.heapreplace(top_files, item)
                h = top_by_cat[cat]
                if len(h) < 25:
                    heapq.heappush(h, item)
                elif size > h[0][0]:
                    heapq.heapreplace(h, item)

        if files >= next_report:
            print(f"  ... {num(files)} arquivos lidos ({time.time() - t0:.0f}s)", flush=True)
            next_report += 200000

    return {
        "root": root,
        "files": files,
        "errors": errors,
        "seconds": time.time() - t0,
        "cat_size": dict(cat_size),
        "cat_count": dict(cat_count),
        "folder_size": folder_size,
        "top_files": sorted(top_files, reverse=True),
        "top_by_cat": {c: sorted(h, reverse=True) for c, h in top_by_cat.items()},
        "ext_size": dict(ext_size),
    }


# ---------------------------------------------------------------- programas instalados
def installed_programs():
    if sys.platform != "win32":
        return []
    import winreg

    keys = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    progs = {}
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
            size_kb = val("EstimatedSize") or 0
            progs[name] = {
                "name": name,
                "publisher": (val("Publisher") or "").strip(),
                "version": str(val("DisplayVersion") or ""),
                "location": (val("InstallLocation") or "").strip().strip('"'),
                "size": int(size_kb) * 1024 if isinstance(size_kb, int) else 0,
            }
    return list(progs.values())


def fill_program_sizes(progs, folder_size):
    """Usa o tamanho real medido na varredura quando a pasta do programa foi analisada."""
    lower_map = {k.lower().rstrip(os.sep): v for k, v in folder_size.items()}
    locs = [p["location"].lower().rstrip(os.sep) for p in progs]
    shared = {l for l in locs if l and locs.count(l) > 1}  # ex.: vários Adobe em "C:\Program Files\Adobe"
    generic = {os.environ.get(v, "").lower().rstrip(os.sep) for v in ("ProgramFiles", "ProgramFiles(x86)", "ProgramData", "LOCALAPPDATA", "APPDATA")}
    for p in progs:
        loc = p["location"].lower().rstrip(os.sep)
        if loc and loc in lower_map and loc not in shared and loc not in generic and loc.count(os.sep) >= 2:
            p["size"] = lower_map[loc]
            p["measured"] = True
    return sorted(progs, key=lambda p: p["size"], reverse=True)


# ---------------------------------------------------------------- relatório
def fmt(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:,.1f} {unit}".replace(",", "X").replace(".", ",").replace("X", ".")
        n /= 1024
    return str(n)


def num(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def esc(s) -> str:
    return html.escape(str(s))


def build_html(r, progs, disk) -> str:
    total = sum(r["cat_size"].values()) or 1
    cats = sorted(r["cat_size"].items(), key=lambda x: x[1], reverse=True)

    # barra empilhada + legenda
    stacked = "".join(
        f'<span style="width:{s / total * 100:.3f}%;background:{CAT_COLORS.get(c, "#999")}" title="{esc(c)}: {fmt(s)}"></span>'
        for c, s in cats
    )
    cat_rows = "".join(
        f'<tr><td><i class="dot" style="background:{CAT_COLORS.get(c, "#999")}"></i>{esc(c)}</td>'
        f'<td class="n">{fmt(s)}</td><td class="n">{s / total * 100:.1f}%</td>'
        f'<td class="n">{num(r["cat_count"].get(c, 0))}</td>'
        f'<td class="bar"><b style="width:{s / cats[0][1] * 100:.2f}%;background:{CAT_COLORS.get(c, "#999")}"></b></td></tr>'
        for c, s in cats
    )

    # maiores pastas: mostra 1º e 2º nível abaixo da raiz + top geral
    root = r["root"].rstrip(os.sep)
    rd = root.count(os.sep)
    fs = r["folder_size"]
    folders = sorted(
        ((p, s) for p, s in fs.items() if 1 <= p.rstrip(os.sep).count(os.sep) - rd <= 4 and p.rstrip(os.sep) != root),
        key=lambda x: x[1], reverse=True,
    )
    # remove pastas cujo pai já está na lista com quase o mesmo tamanho (evita repetição)
    shown, seen = [], {}
    for p, s in folders:
        parent = os.path.dirname(p)
        if parent in seen and seen[parent] - s < seen[parent] * 0.1:
            seen[p] = s
            continue
        seen[p] = s
        shown.append((p, s))
        if len(shown) >= 40:
            break
    max_f = shown[0][1] if shown else 1
    folder_rows = "".join(
        f'<tr><td class="path">{esc(p)}</td><td class="n">{fmt(s)}</td>'
        f'<td class="bar"><b style="width:{s / max_f * 100:.2f}%"></b></td></tr>'
        for p, s in shown
    )

    def file_rows(items):
        return "".join(
            f'<tr><td class="path">{esc(p)}</td><td><i class="dot" style="background:{CAT_COLORS.get(c, "#999")}"></i>{esc(c)}</td>'
            f'<td class="n">{fmt(s)}</td></tr>'
            for s, p, c in items
        )

    top_rows = file_rows(r["top_files"][:40])

    tabs, panels = [], []
    for i, (c, _) in enumerate(cats):
        items = r["top_by_cat"].get(c, [])
        if not items:
            continue
        cid = f"c{i}"
        tabs.append(f'<button data-t="{cid}" class="{"on" if not tabs else ""}">{esc(c)}</button>')
        panels.append(
            f'<div class="panel" id="{cid}" {"" if len(panels) == 0 else "hidden"}><table>'
            f'<thead><tr><th>Arquivo</th><th>Categoria</th><th class="n">Tamanho</th></tr></thead>'
            f'<tbody>{file_rows(items)}</tbody></table></div>'
        )

    prog_rows = "".join(
        f'<tr><td>{esc(p["name"])}<div class="sub">{esc(p["publisher"])} {esc(p["version"])}</div></td>'
        f'<td class="path">{esc(p["location"]) or "<span class=sub>—</span>"}</td>'
        f'<td class="n">{fmt(p["size"]) if p["size"] else "—"}{"" if p.get("measured") else " <span class=sub>*</span>" if p["size"] else ""}</td></tr>'
        for p in progs
    )

    exts = sorted(r["ext_size"].items(), key=lambda x: x[1], reverse=True)[:20]
    ext_rows = "".join(f'<tr><td>{esc(e)}</td><td class="n">{fmt(s)}</td></tr>' for e, s in exts)

    disk_html = ""
    if disk:
        used = disk.total - disk.free
        disk_html = (
            f'<div class="kpis">'
            f'<div><span>Tamanho do disco</span><strong>{fmt(disk.total)}</strong></div>'
            f'<div><span>Usado</span><strong>{fmt(used)}</strong></div>'
            f'<div><span>Livre</span><strong>{fmt(disk.free)}</strong></div>'
            f'<div><span>Arquivos analisados</span><strong>{num(r["files"])}</strong></div>'
            f'</div><div class="meter"><b style="width:{used / disk.total * 100:.1f}%"></b></div>'
            f'<p class="sub">{used / disk.total * 100:.1f}% do disco em uso · '
            f'{fmt(total)} encontrados nesta varredura (o resto é de pastas protegidas do sistema)</p>'
        )

    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Analisador de Armazenamento</title>
<style>
:root{{--bg:#f6f7f9;--card:#fff;--fg:#1d2128;--mut:#6b7280;--line:#e5e7eb;--acc:#4f7cff;--track:#eef0f3}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111318;--card:#1a1d24;--fg:#e8eaee;--mut:#9aa1ad;--line:#2a2e37;--acc:#7c9bff;--track:#252932}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 "Segoe UI",system-ui,sans-serif}}
main{{max-width:1150px;margin:0 auto;padding:24px 16px 60px}}h1{{font-size:24px;margin:0 0 4px}}
h2{{font-size:17px;margin:0 0 12px}}.sub{{color:var(--mut);font-size:12px}}
section{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;margin-top:16px;overflow-x:auto}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:12px}}
.kpis div{{display:flex;flex-direction:column}}.kpis span{{color:var(--mut);font-size:12px}}.kpis strong{{font-size:22px}}
.meter,.stack{{height:14px;border-radius:7px;background:var(--track);overflow:hidden;display:flex}}
.meter b{{background:var(--acc)}}.stack span{{height:100%}}
table{{width:100%;border-collapse:collapse}}th,td{{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{color:var(--mut);font-weight:600;font-size:12px}}.n{{text-align:right;white-space:nowrap}}
.path{{word-break:break-all;font-family:Consolas,monospace;font-size:12.5px}}
.bar{{width:28%;min-width:90px}}.bar b{{display:block;height:9px;border-radius:5px;background:var(--acc);margin-top:5px}}
.dot{{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:7px;vertical-align:-1px}}
.tabs{{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}}
.tabs button{{border:1px solid var(--line);background:transparent;color:var(--fg);border-radius:16px;padding:5px 11px;cursor:pointer;font:inherit;font-size:12.5px}}
.tabs button.on{{background:var(--acc);border-color:var(--acc);color:#fff}}
.grid2{{display:grid;grid-template-columns:2fr 1fr;gap:16px}}@media (max-width:800px){{.grid2{{grid-template-columns:1fr}}}}
.grid2 section{{margin-top:16px}}
</style></head><body><main>
<h1>Analisador de Armazenamento</h1>
<p class="sub">Local analisado: <b>{esc(r["root"])}</b> · {datetime.now():%d/%m/%Y %H:%M} · varredura em {r["seconds"]:.0f}s · {num(r["errors"])} pastas sem permissão de leitura</p>
<section>{disk_html}<h2 style="margin-top:14px">O que ocupa espaço</h2><div class="stack">{stacked}</div>
<table style="margin-top:12px"><thead><tr><th>Categoria</th><th class="n">Tamanho</th><th class="n">%</th><th class="n">Arquivos</th><th></th></tr></thead><tbody>{cat_rows}</tbody></table></section>

<section><h2>Maiores arquivos por categoria</h2><div class="tabs">{"".join(tabs)}</div>{"".join(panels)}</section>

<div class="grid2">
<section><h2>Onde estão — maiores pastas</h2><table><thead><tr><th>Pasta</th><th class="n">Tamanho</th><th></th></tr></thead><tbody>{folder_rows}</tbody></table></section>
<section><h2>Tipos de arquivo que mais pesam</h2><table><thead><tr><th>Extensão</th><th class="n">Tamanho</th></tr></thead><tbody>{ext_rows}</tbody></table></section>
</div>

<section><h2>Programas e aplicativos instalados ({len(progs)})</h2>
<p class="sub">* tamanho informado pelo próprio instalador (não medido). Para desinstalar: Configurações › Aplicativos › Aplicativos instalados.</p>
<table><thead><tr><th>Programa</th><th>Pasta</th><th class="n">Tamanho</th></tr></thead><tbody>{prog_rows}</tbody></table></section>

<section><h2>40 maiores arquivos do disco</h2><table><thead><tr><th>Arquivo</th><th>Categoria</th><th class="n">Tamanho</th></tr></thead><tbody>{top_rows}</tbody></table></section>
</main>
<script>
document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{{
  document.querySelectorAll('.tabs button').forEach(x=>x.classList.toggle('on',x===b));
  document.querySelectorAll('.panel').forEach(p=>p.hidden=p.id!==b.dataset.t);
}});
</script></body></html>"""


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Analisa o uso de armazenamento e gera um relatório HTML.")
    ap.add_argument("caminho", nargs="?", default=os.path.splitdrive(os.getcwd())[0] + os.sep if sys.platform == "win32" else "/")
    ap.add_argument("-o", "--saida", default=None, help="arquivo HTML de saída")
    ap.add_argument("--no-open", action="store_true", help="não abrir o navegador")
    ap.add_argument("--json", action="store_true", help="também salvar um resumo em JSON")
    a = ap.parse_args()

    root = os.path.abspath(a.caminho)
    print(f"Analisando {root} ... (pode levar alguns minutos)")
    r = scan(root)
    print(f"{r['files']:,} arquivos em {r['seconds']:.0f}s. Lendo programas instalados...")
    progs = fill_program_sizes(installed_programs(), r["folder_size"])
    try:
        disk = shutil.disk_usage(root)
    except OSError:
        disk = None

    out = Path(a.saida) if a.saida else Path(__file__).with_name("relatorios") / f"relatorio-{datetime.now():%Y%m%d-%H%M}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_html(r, progs, disk), encoding="utf-8")
    print(f"Relatório salvo em: {out}")

    if a.json:
        summary = {
            "root": root, "files": r["files"],
            "categories": {c: {"bytes": s, "files": r["cat_count"].get(c, 0)} for c, s in r["cat_size"].items()},
            "top_files": [{"path": p, "bytes": s, "category": c} for s, p, c in r["top_files"]],
            "programs": progs,
        }
        out.with_suffix(".json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    if not a.no_open:
        webbrowser.open(out.resolve().as_uri())


if __name__ == "__main__":
    main()
