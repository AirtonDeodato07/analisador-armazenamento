# Analisador de Armazenamento

Mostra o que ocupa espaço no computador, junta todas as pastas de cada programa/jogo, sugere o que pode ser apagado e funciona como **gerenciador de arquivos** no navegador: apagar, mandar para a lixeira ou mover para o Google Drive.

Sem dependências — só Python 3.9+ (Windows).

## Como usar

Dê dois cliques em `Analisar disco C.bat`. Ele analisa o disco C: e abre o dashboard no navegador.
**Deixe a janela preta aberta** enquanto usa; fechar a janela encerra o analisador.

```bash
python analisador.py                       # disco do sistema
python analisador.py D:\                   # outro disco
python analisador.py "C:\Users\Eu\Downloads"   # uma pasta
python analisador.py --relatorio r.html    # só um HTML estático, sem ações
python analisador.py --porta 9000 --no-open
```

> Rodar como administrador permite ler mais pastas protegidas do sistema.

## Telas

| Tela | O que tem |
|---|---|
| Visão geral | Espaço usado, quanto dá para liberar, gráfico por categoria, programas que mais ocupam, composição |
| Programas e jogos | Cada programa soma **todas** as suas pastas (instalação, AppData, ProgramData, saves, shaders). Ex.: Fortnite = `Program Files\Epic Games\Fortnite` + `AppData\Local\FortniteGame`. Clique para ver cada pasta, apagar partes ou desinstalar |
| Categorias | Agrupadas (Programas e jogos, Sistema, Limpável, Seus arquivos, Outros) em Cartões, Tabela ou Extensões |
| Limpeza | Sugestões com risco marcado: **Seguro** (cache, temporários, logs, lixeira), **Revisar** (instaladores antigos em Downloads, duplicados, node_modules/.next, sobras de programas desinstalados, arquivos esquecidos) e **Pelo Windows** (Windows Update, Windows.old) |
| Gerenciador de arquivos | Navega pelo disco em Lista ou Mapa, mostra o programa dono de cada pasta, calcula tamanhos, abre no Explorador |
| Maiores arquivos | Busca, filtro por categoria, exportar CSV |
| Google Drive | Status, conta conectada e acompanhamento dos envios |

Marque itens em qualquer tela e use a barra de baixo: **Mostrar**, **Mover para o Drive**, **Lixeira** ou **Apagar de vez**. Toda ação pede confirmação.

Programas são detectados pela Steam, Epic, Xbox, registro do Windows e uma lista de programas conhecidos (`KNOWN` em `motor.py` — dá para acrescentar os seus).

## Segurança

- O servidor só aceita conexões do próprio computador (127.0.0.1) e exige uma chave que vai no link aberto pelo `.bat`.
- Nunca apaga: raízes de disco, a pasta do Windows, Program Files, as pastas do usuário (Documentos, Downloads, Desktop…), pagefile/hiberfil, a Lixeira e a pasta do próprio analisador.
- Arquivos em uso são pulados.
- No envio para o Drive, o original só é apagado depois que a cópia é conferida (tamanho no Drive para computador, MD5 pela conta Google).

## Google Drive

**Drive para computador (sem configurar nada):** se `G:\Meu Drive` existir, os arquivos são copiados para `Meu Drive\Analisador de Armazenamento` e o aplicativo do Drive sincroniza. Use o modo **"transmitir arquivos"** no Drive; no modo "espelhar" ele mantém uma cópia local e não libera espaço.

**Conta Google pela internet (opcional):**

1. Em [console.cloud.google.com](https://console.cloud.google.com) crie um projeto.
2. Em *APIs e serviços › Biblioteca*, ative a **Google Drive API**.
3. Em *Tela de consentimento OAuth*, escolha **Externo** e adicione seu e-mail como usuário de teste.
4. Em *Credenciais › Criar credenciais › ID do cliente OAuth*, escolha **App para computador** e baixe o JSON.
5. Salve como `google_credentials.json` nesta pasta e clique em **Conectar conta Google** na tela Google Drive.

O programa usa só a permissão `drive.file` (enxerga apenas o que ele mesmo enviou). O login fica em `.google_token.json`; ambos os arquivos estão no `.gitignore`.

## Arquivos

- `motor.py` — varredura, detecção de programas, categorias e sugestões
- `servidor.py` — servidor local e ações (apagar, lixeira, Drive)
- `gdrive.py` — Google Drive
- `dashboard_template.html` — o dashboard
- `relatorios/historico.json` — histórico para comparar análises
