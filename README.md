# Analisador de Armazenamento

Mostra o que está ocupando espaço no computador e onde está:

- **Categorias**: Programas e aplicativos, Sistema (Windows), Dados de aplicativos (AppData), Cache e temporários, Documentos, PDFs, Imagens, Vídeos, Áudio, Compactados e instaladores, Executáveis, Código e projetos, Outros.
- **Maiores arquivos** de cada categoria, com o caminho completo.
- **Maiores pastas** do disco.
- **Programas instalados** (lidos do registro do Windows) com tamanho medido.
- **Extensões** que mais pesam.

Sem dependências — só Python 3.9+.

## Como usar

Dê dois cliques em `Analisar disco C.bat`, ou:

```bash
python analisador.py              # disco atual
python analisador.py D:\          # outro disco
python analisador.py "C:\Users\Airton\Downloads"   # uma pasta
python analisador.py --json --no-open              # salva também um resumo JSON
```

O relatório é salvo em `relatorios/` e abre no navegador.

> Rodar como administrador permite ler mais pastas protegidas do sistema; sem isso, elas aparecem como "pastas sem permissão".

## Projetos prontos parecidos (open source)

- [WinDirStat](https://github.com/windirstat/windirstat) — mapa visual do disco por pasta e extensão.
- [Czkawka](https://github.com/qarmin/czkawka) — acha duplicados, arquivos grandes e lixo.
