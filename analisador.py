r"""
Analisador de Armazenamento
---------------------------
Varre um disco (ou pasta), junta todas as pastas de cada programa/jogo, separa o
resto por categoria, sugere o que pode ser limpo e abre um dashboard no navegador
que funciona como gerenciador de arquivos (apagar, mandar para a lixeira, mover
para o Google Drive).

Uso:
    python analisador.py                  # analisa o disco do sistema e abre o dashboard
    python analisador.py D:\             # outro disco
    python analisador.py "C:\Users\Eu"  # uma pasta
    python analisador.py --relatorio r.html   # só gera um relatório HTML estático (sem ações)
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

import motor

HERE = Path(__file__).resolve().parent


def static_report(root: str, out: Path):
    print(f"Analisando {root} ... (pode levar alguns minutos)")
    P = motor.detect_programs()
    r = motor.scan(root, P, progress=lambda f, b, d, s: None)
    dups = motor.find_duplicates(r.pop("dup_cand"))
    try:
        disk = shutil.disk_usage(root)
    except OSError:
        disk = None
    data = motor.build_data(r, P, disk, None, dups)
    js = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = (HERE / "dashboard_template.html").read_text(encoding="utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html.replace("__DATA__", js).replace("__LIVE__", "false"), encoding="utf-8")
    print(f"Relatório salvo em: {out}")


def main():
    default = os.path.splitdrive(os.getcwd())[0] + os.sep if sys.platform == "win32" else "/"
    ap = argparse.ArgumentParser(description="Analisa o armazenamento e abre um dashboard/gerenciador de arquivos.")
    ap.add_argument("caminho", nargs="?", default=os.environ.get("SystemDrive", default.rstrip(os.sep)) + os.sep)
    ap.add_argument("--porta", type=int, default=8777)
    ap.add_argument("--no-open", action="store_true", help="não abrir o navegador")
    ap.add_argument("--relatorio", metavar="ARQUIVO", help="gera só um HTML estático, sem servidor")
    a = ap.parse_args()
    root = os.path.abspath(a.caminho)
    if not os.path.isdir(root):
        sys.exit(f"Erro: o disco ou a pasta {root} não existe. Exemplos: D:\\  ou  \"C:\\Users\\Eu\\Downloads\"")
    if a.relatorio:
        static_report(root, Path(a.relatorio))
        return
    import servidor
    servidor.serve(root, a.porta, not a.no_open)


if __name__ == "__main__":
    main()
