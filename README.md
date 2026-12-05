# Analisador de Armazenamento

**Descubra o que está enchendo seu disco no Windows e libere espaço sem medo.**

Programa gratuito e open source que analisa o disco, **soma todas as pastas de cada jogo e programa**, separa o resto por categoria, **sugere o que pode ser apagado com segurança** e funciona como **gerenciador de arquivos** no navegador: apagar, mandar para a lixeira ou mover para o **Google Drive**.

🌐 **Página do projeto:** https://airtondeodato07.github.io/analisador-armazenamento/
👀 **Demonstração (dados fictícios):** https://airtondeodato07.github.io/analisador-armazenamento/demo.html

![Visão geral](docs/img/visao-geral.png)

- Roda **só no seu computador**: nada é enviado para a internet (a não ser o que você mandar para o Drive)
- **Sem dependências**: só Python 3.9+
- Um disco de 370 GB com 590 mil arquivos é analisado em ~25 segundos

---

## Sumário

- [Requisitos](#requisitos)
- [Como usar](#como-usar)
- [O que ele faz](#o-que-ele-faz)
- [Sugestões de limpeza](#sugestões-de-limpeza)
- [Segurança](#segurança)
- [Google Drive](#google-drive)
- [Como funciona](#como-funciona)
- [Perguntas frequentes](#perguntas-frequentes)
- [Contribuindo](#contribuindo)

## Requisitos

| | |
|---|---|
| Sistema | Windows 10 ou 11 (a análise também roda em macOS/Linux, sem as funções do Windows) |
| Python | 3.9 ou mais novo ([python.org](https://www.python.org/downloads/), marque **"Add python.exe to PATH"**) |
| Navegador | Qualquer navegador atual (Chrome, Edge, Firefox) |
| Bibliotecas | Nenhuma: só a biblioteca padrão do Python |

## Como usar

1. [Baixe o .zip](https://github.com/AirtonDeodato07/analisador-armazenamento/archive/refs/heads/main.zip) e extraia, ou:
   ```bash
   git clone https://github.com/AirtonDeodato07/analisador-armazenamento.git
   ```
2. Dê dois cliques em **`Analisar armazenamento.bat`**. Ele analisa o disco onde o Windows está instalado (seja C:, D: ou outro).
3. O painel abre no navegador. **Deixe a janela preta aberta** enquanto usa; fechar a janela encerra o analisador.
4. Para outro disco, escolha-o no seletor do topo do painel e clique em **Reanalisar**, ou arraste o disco/pasta para cima do `.bat`.

Pela linha de comando:

```bash
python analisador.py                          # analisa o disco do sistema
python analisador.py D:\                      # outro disco
python analisador.py "C:\Users\Eu\Downloads"  # uma pasta
python analisador.py --porta 9000 --no-open   # outra porta, sem abrir o navegador
python analisador.py --relatorio r.html       # só gera um relatório HTML estático (sem ações)
```

> Rodar como administrador permite ler mais pastas protegidas do sistema.

## O que ele faz

| Tela | O que tem |
|---|---|
| **Visão geral** | Espaço usado e livre, quanto dá para liberar, espaço por categoria, programas que mais ocupam, comparação com a análise anterior |
| **Programas e jogos** | Cada programa soma **todas** as suas pastas (instalação, AppData, ProgramData, saves, shaders, cache). Clique para ver cada pasta, apagar partes ou desinstalar |
| **Categorias** | Agrupadas em *Programas e jogos*, *Sistema*, *Limpável*, *Seus arquivos* e *Outros*, nos modos Cartões, Tabela ou Extensões |
| **Limpeza** | Sugestões com nível de risco, item por item, com botão de limpar |
| **Gerenciador de arquivos** | Navega pelo disco em Lista ou Mapa (treemap), mostra o programa dono de cada pasta, calcula tamanhos, abre no Explorador |
| **Maiores arquivos** | Busca, filtro por categoria, ordenação, exportar CSV |
| **Google Drive** | Conexão, espaço da conta e acompanhamento dos envios |

Marque itens em qualquer tela e use a barra de baixo: **Mostrar**, **Mover para o Drive**, **Lixeira** ou **Apagar de vez**. Toda ação pede confirmação. Tema escuro e claro.

| Programas | Limpeza |
|---|---|
| ![Programas](docs/img/programa-detalhe.png) | ![Limpeza](docs/img/limpeza.png) |

**Exemplo de agrupamento:** o Fortnite vira um único item com `Program Files\Epic Games\Fortnite` + `AppData\Local\FortniteGame`; a NVIDIA junta driver, app, Broadcast e o cache de shaders.

**Categorias:** Jogos · Programas · Dados de aplicativos · Windows e sistema · Memória virtual e hibernação · Cache e temporários · Logs e relatórios de erro · Lixeira · Vídeos · Imagens · Áudio · Documentos · PDFs · Compactados · Instaladores · Imagens de disco e VMs · Modelos 3D e texturas · Código e projetos · Outros.

## Sugestões de limpeza

| Sugestão | Risco | Ação | O que entra |
|---|---|---|---|
| Cache de aplicativos, navegadores e jogos | Seguro | Apaga | Pastas de cache de navegadores, Discord, launchers e shaders da placa de vídeo |
| Cache de ferramentas de programação | Seguro | Apaga | `npm-cache`, cache do pip, Gradle, Yarn, pnpm, uv |
| Arquivos temporários | Seguro | Apaga | Itens das pastas Temp **sem uso há mais de 2 dias** |
| Logs e relatórios de erro | Seguro | Apaga | Despejos de memória (`.dmp`), pastas de crash e logs grandes |
| Lixeira | Seguro | Esvazia | O que já está na Lixeira |
| Instaladores e compactados em Downloads | Revisar | Lixeira | `.exe`, `.msi`, `.zip`, `.iso`… na raiz de Downloads (ou pastas de instalação) sem uso há 30+ dias |
| Arquivos duplicados | Revisar | Lixeira | Fotos, vídeos, documentos e compactados idênticos; mantém a cópia mais antiga fora de Downloads |
| Dependências e builds de projetos | Revisar | Apaga | `node_modules`, `.next` e afins de projetos com `package.json` |
| Restos de programas desinstalados | Revisar | Lixeira | Pastas de dados de programas que não estão mais instalados (sem mudança há 60+ dias) |
| Arquivos grandes esquecidos | Revisar | Drive | Mais de 300 MB, sem alteração há mais de 1 ano |
| Windows Update / Windows.old | Pelo Windows | Limpeza de Disco | Abre a Limpeza de Disco do Windows |

**O que nunca é sugerido:** pastas com nome "cache" que são código de bibliotecas (`site-packages`, `node_modules`, `_vendor`), histórico do git (`.git`), plugins instalados, `Service Worker` de apps, bancos internos do Windows (`WebCache`, cache de fontes), ativações de launchers, apps portáteis em Downloads e texturas/modelos de projetos.

## Segurança

- O servidor só aceita conexões de `127.0.0.1`, confere o cabeçalho `Host` e exige uma chave aleatória por sessão (vai no link aberto pelo `.bat`).
- **Nunca apaga:** raízes de disco; a pasta do Windows e **tudo dentro dela**; as pastas Program Files, ProgramData, AppData, Temp e suas pastas pessoais (Documentos, Downloads, Desktop, Imagens…) **em si** (o que está dentro delas pode ser apagado item por item); `pagefile.sys`/`hiberfil.sys`; a Lixeira; e a pasta do próprio analisador.
- Arquivos em uso são pulados.
- "Revisar" vai para a Lixeira do Windows (dá para recuperar); só "Seguro" e "Apagar de vez" apagam direto.
- No envio para o Drive, só saem do computador os arquivos que foram copiados e conferidos (tamanho no Drive para computador; MD5 e tamanho pela conta Google). Atalhos de pasta não são seguidos, e arquivos criados durante o envio ficam no computador.

## Google Drive

**Drive para computador (sem configurar nada):** se existir `G:\Meu Drive` (ou outra letra), os arquivos são copiados para `Meu Drive\Analisador de Armazenamento` e o aplicativo do Drive sincroniza. Os originais vão para a **Lixeira** (o Drive ainda leva um tempo para subir tudo para a nuvem): quando ele terminar de sincronizar, esvazie a Lixeira. Use o modo **"transmitir arquivos"**; no modo "espelhar" o Drive guarda uma cópia local e não libera espaço, e o painel avisa.

**Conta Google pela internet (opcional):**

1. Em [console.cloud.google.com](https://console.cloud.google.com) crie um projeto.
2. Em *APIs e serviços › Biblioteca*, ative a **Google Drive API**.
3. Em *Tela de consentimento OAuth*, escolha **Externo** e adicione seu e-mail como usuário de teste.
4. Em *Credenciais › Criar credenciais › ID do cliente OAuth*, escolha **App para computador** e baixe o JSON.
5. Salve como `google_credentials.json` na pasta do analisador e clique em **Conectar conta Google** na tela Google Drive.

Usa só a permissão `drive.file` (o programa enxerga apenas o que ele mesmo enviou). O login fica em `.google_token.json`. Os dois arquivos estão no `.gitignore` — **não compartilhe**.

## Como funciona

```
analisador.py            linha de comando
├── motor.py             varredura, detecção de programas, categorias e sugestões
├── servidor.py          servidor local (http.server) + ações: apagar, lixeira, desinstalar, Drive
├── gdrive.py            Drive para computador e API do Google Drive (OAuth com PKCE, envio retomável)
└── dashboard_template.html   o painel (HTML/CSS/JS puro, sem frameworks)
tools/gerar_demo.py      gera docs/demo.html com dados fictícios
docs/                    página do projeto (GitHub Pages)
```

- **Detecção de programas:** manifestos da Steam (`appmanifest`, `libraryfolders.vdf`), da Epic (`.item`), pasta `XboxGames`, chaves *Uninstall* do registro, lista `KNOWN` com mais de 40 programas e comparação de nomes de pastas no AppData/ProgramData.
- **Agrupamento:** cada pasta herda o dono da pasta acima; a raiz mais próxima ganha.
- **Duplicados:** mesmo tamanho, depois hash do começo e do fim e, por fim, do arquivo inteiro (só é chamado de cópia se o conteúdo for idêntico).
- **Histórico:** cada análise fica em `relatorios/historico.json` para comparar com a próxima.

## Perguntas frequentes

**É seguro limpar o que ele marca como "Seguro"?** Sim: são arquivos que os programas recriam sozinhos. Feche os programas antes. Depois de limpar o cache de shaders, os jogos podem demorar um pouco mais para abrir na primeira vez.

**Meu programa não foi reconhecido.** Acrescente-o à lista `KNOWN` em `motor.py` (nome, tipo, palavras-chave e pastas) ou abra uma *issue*.

**A porta 8777 está ocupada.** Ele escolhe outra automaticamente, ou use `--porta`.

**Funciona em qualquer computador? E se o Windows estiver no D:?** Sim. Nada depende da letra C:: o disco do sistema, Program Files, AppData e Temp vêm das variáveis do Windows (`%SystemDrive%`, `%ProgramFiles%`, `%LOCALAPPDATA%`…), e Downloads, Documentos, Desktop, Imagens, Vídeos e Música são lidos do registro, então funcionam mesmo se você os moveu para outro disco ou para o OneDrive. Jogos da Steam em outras bibliotecas (ex.: `D:\SteamLibrary`) também são encontrados. Se o disco pedido não existir, o analisador avisa em vez de abrir vazio.

**Funciona em outros idiomas do Windows?** Sim, pelos mesmos motivos. A pasta do Google Drive é reconhecida como "Meu Drive", "My Drive", "Mi unidad", "Mon Drive", "Meine Ablage", "Il mio Drive" ou "Mijn Drive". A interface está em português.

## Contribuindo

Sugestões e correções são bem-vindas: abra uma *issue* ou um *pull request*. Ao mexer nas regras de limpeza, prefira errar para o lado de **não** sugerir.

## Licença

[MIT](LICENSE)

---

<sub>**English:** free, open-source Windows storage analyzer. Groups every folder of each game/app, suggests safe cleanups with risk levels, and works as a local browser-based file manager (delete, recycle bin, move to Google Drive). Python 3.9+, no dependencies. UI in Portuguese.</sub>
