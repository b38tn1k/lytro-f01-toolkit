# Lytro F01 Toolkit · English Linux fork

Refocus first-generation Lytro photos, animate parallax and explore depth maps in a local browser. This fork adds a responsive English editor and an experimental 8 GB F01 USB importer for x86-64 Linux.

**[Linux setup and first photo](linux/README.md)** · [Original project](https://github.com/grmisiti/lytro-f01-toolkit) · [License](LICENSE)

The upstream notes below describe the original macOS camera workflow. This fork uses terminal commands for Linux imports.

---

# lytro-f01-toolkit

Importa e processa fotos de uma **Lytro de 1ª geração (F01)** sem o software
oficial, que não roda em Mac Apple Silicon

Cria refoco, paralaxe, mapa de profundidade e nuvem de pontos 3D, com interface HTML no navegador.

## Instalação

```bash
git clone https://github.com/grmisiti/lytro-f01-toolkit.git
cd lytro-f01-toolkit
./INSTALACAO-lytro-f01-toolkit
```

A instalação não necessita de `chmod`: o bit de execução vem no repositório.

O arquivo `INSTALACAO-lytro-f01-toolkit` cria um ambiente virtual, instala as quatro dependências e
(numpy, scipy, Pillow, tifffile). Pode rodar quantas vezes
quiser sem apaga nada original da câmera, e funciona de qualquer pasta raiz.

Ele avisa, sem interromper, sobre o pontos opcionalis:

- **ffmpeg** — só para as saídas em vídeo (`brew install ffmpeg`)
- **lyli** — só para importar da câmera
- **calibração** — veja abaixo

**Necessita de Python 3.9 a 3.12.**
Instalação no macOS: `brew install python@3.11`.

## Processamento de imagens que já estão no disco:

Para processar `.RAW` de um backup, de outra pessoa ou de uma pasta antiga, sem
passar pela câmera, rode:

```bash
./.venv/bin/python codigo/importar_disco.py ~/caminho/das/fotos --simular
./.venv/bin/python codigo/importar_disco.py ~/caminho/das/fotos --converter
```

O `--simular` mostra o que faria sem tocar em nada. Ele procura recursivamente,
copia (nunca move, salvo `--mover`), numera continuando de onde `fotos/` parou e
não reimporta o que já entrou.

**Cada `.RAW` precisa do seu `.TXT` ao lado.** Dele saem o balanço de branco, a
matriz de cor e a gama da revelação, além do zoom e foco que escolhem a
calibração. Um arquivo `.RAW` sozinho é recusado, e o script diz por quê. O `.128`.
A criação de miniaturas é opcional.

Arquivos `.lfp` do Lytro Desktop são um formato empacotado diferente, que este
script não consegue rodar ainda.

## Calibração

Antes de gerar o primeiro processamento de campo de luz, rode o comando com a câmera conectada:

```
sudo ./codigo/lyli -t ./calib
```

São ~1 GB de imagens brancas gravadas na fábrica, que descrevem as microlentes
**da unidade específica**. Os centros de microlente diferem, e é justamente
a precisão deles que faz o refoco funcionar.

## Uso prático

Todos os comandos rodam de dentro da pasta do projeto:

```bash
./INSTALACAO-lytro-f01-toolkit       # uma vez, na instalação (e sempre que quiser conferir)
./CONECTAR-lytro-f01-toolkit        # ponte com a câmera + interface no navegador
./ABRIR-lytro-f01-toolkit          # só abre a interface, sem necessidade de câmera e ponte
```

A interface abre em `localhost:8765`. De lá, é possível importar da câmera,
pré-visualizar antes de transferir, extrair o campo de luz, escolher a âncora
com o mouse e gerar animações, profundidade e nuvem de pontos.

O `CONECTAR-lytro-f01-toolkit` exige a senha do sudo (sistema) uma vez: o `lyli` precisa de root
para falar com o USB e se comunicar com a câmera. Só a ponte roda com
privilégio — o servidor da página, não.

Sem câmera à mão, o `ABRIR-lytro-f01-toolkit` é suficiente!
Não é necessário senha, e serve para
processar arquivos `.RAW` que já estejam em `fotos/`.

Cada etapa também funciona por linha de comando, para automatizar ou processar
em lote — veja o `COMO_USAR.md`.

## Estrutura

Na pasta raiz estão os comandos essenciais para instalação/atualização e uso.
Demais comandos individuais estão divididos em pastas específicas.

| na raiz | |
|---|---|
| `INSTALACAO-lytro-f01-toolkit` | prepara o ambiente e confere as dependências |
| `CONECTAR-lytro-f01-toolkit` | ponte com a câmera + interface |
| `ABRIR-lytro-f01-toolkit` | só a interface |

Os três são executáveis **sem extensão** de propósito. Assim, pelo finder,
podem ser executadas pelo Terminal apenmas com um duplo clique.

| pastas | |
|---|---|
| `codigo/` | o pipeline em Python, a página web, o `lyli` e suas bibliotecas |
| `docs/` | documentação detalhada |
| `legado/` | scripts do caminho antigo, mantidos para referência |
| `.venv/` | o ambiente, criado na instalação (oculto) |

Os arquivods importados são guardados em `fotos/` (bruto),
arquivos processados em `jpg/` (revelado),
arquivos internos de calibraçãi em `calib/` (calibração)
e arquivos processados em `campo/` (saídas), todos criados na primeira execução.

Dentro de `codigo/`: `interface.py` e `interface/` são o servidor e a página;
`ponte_camera.py` é o único processo que roda como root; `campo_luz.py` vai do
sensor às 49 sub-aberturas; `profundidade.py`, `animacoes.py` e `nuvem.py` são
derivados que leem as vistas; `converter.py` revela os `.RAW` em JPEG.

## O que roda e onde

Duas metades do processo com exigências e autorizaçõa diferentes:

| | precisa de | roda em |
|---|---|---|
| **Processar** fotos já baixadas | Python e quatro bibliotecas | qualquer macOS ou Linux |
| **Importar** da câmera | o binário `lyli`, nativo | só macOS Apple Silicon |

O `lyli` é compilado para arm64 e depende do OpenCV do Homebrew. Sem ele o
projeto continua fazendo tudo, exceto se comunicar com a câmera — É possível receber os
`.RAW` de outra pessoa e processar em qualquer máquina.

**O binário não vem no repositório.** É um fork compilado de terceiros e só
serve a uma plataforma. Para tê-lo, compile
[martin-pr/lyli](https://github.com/martin-pr/lyli) e coloque o executável e
suas bibliotecas na raiz do projeto e em `lib/`.
O `INSTALACAO-lytro-f01-toolkit` detecta a ausência e segue sem interromper.

## Créditos

Este projeto foi construído sobre o trabalho de **Christopher Hahne**
([hahne.website](https://hahne.website/)) e do **PlenoptiCam**
([github.com/hahnec/plenopticam](https://github.com/hahnec/plenopticam)).

O PlenoptiCam foi o ponto de partida. Por ele, este projeto entendeu o
formato bruto da Lytro, a estrutura das microlentes e o que significa extrair um
campo de luz. As primeiras animações que saíram desta câmera vieram dele.

O pipeline atual (`codigo/campo_luz.py`) acabou sendo reescrito específicamente por limitações
na Lytro de 1ª geração, onde os centros de microlente calculados pelo
PlenoptiCam diferem 3,76 px em média, numa microlente de 10 px, e a informação
angular se perde logo na primeira etapa.
O `PATCHES.md` registra as correções que foram aplicadas antes dessa conclusão,
e o `COMO_USAR.md` traz a comparação medida entre os dois caminhos.

O extrator USB `lyli` é um fork de [martin-pr/lyli](https://github.com/martin-pr/lyli),
que é o que torna possível falar com a câmera sem o software oficial.

## Licença

GPL v3.0 — veja `LICENSE`. É a mesma licença do PlenoptiCam e do lyli. Nenhum
código deste projeto deriva deles, mas a escolha é deliberada: mantém as
melhorias disponíveis para a comunidade que tornou este trabalho possível.

## Documentação

- **`README.en.md`** — resumo em inglês
- **`COMO_USAR.md`** — cada etapa, os parâmetros e o que foi medido
- **`PARA_INTERFACE.md`** — o desenho da interface e as decisões dela
- **`PATCHES.md`** — correções no PlenoptiCam, hoje legado
