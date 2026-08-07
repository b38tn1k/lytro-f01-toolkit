# lytro-f01-toolkit

Importa e processa fotos de uma **Lytro de 1ª geração (F01)** sem o software
oficial, que não roda em Mac Apple Silicon

Refoco, paralaxe, mapa de profundidade e nuvem de pontos 3D, com interface HTML no navegador.

## Instalação

```bash
git clone https://github.com/grmisiti/lytro-f01-toolkit.git
cd lytro-f01-toolkit
./instalar.sh
```

Não é preciso `chmod`: o bit de execução vem no repositório.

O `instalar.sh` cria o ambiente virtual, instala as quatro dependências
(numpy, scipy, Pillow, tifffile) e confere o resto. Pode rodar quantas vezes
quiser sem apaga nada, e funciona de qualquer pasta.

Ele avisa, sem interromper, sobre o que é opcional:

- **ffmpeg** — só para as saídas em vídeo (`brew install ffmpeg`)
- **lyli** — só para importar da câmera
- **calibração** — veja abaixo

Precisa de Python 3.9 a 3.12. No macOS: `brew install python@3.11`.

## Calibração

Antes de gerar o primeiro processamento de campo de luz, rode o comando com a câmera conectada:

```
sudo ./lyli -t ./calib
```

São ~1 GB de imagens brancas gravadas na fábrica, que descrevem as microlentes
**da unidade específica**. Os centros de microlente diferem, e é justamente
a precisão deles que faz o refoco funcionar.

## Uso prático

Todos os comandos rodam de dentro da pasta do projeto:

```bash
./instalar.sh       # uma vez, na instalação (e sempre que quiser conferir)
./iniciar.sh        # ponte com a câmera + interface no navegador
./abrir.sh          # só abre a interface, sem necessidade de câmera e ponte
```

A interface abre em `localhost:8765`. De lá, é possível importar da câmera,
pré-visualizar antes de transferir, extrair o campo de luz, escolher a âncora
com o mouse e gerar animações, profundidade e nuvem de pontos.

O `iniciar.sh` exige a senha do sudo (sistema) uma vez: o `lyli` precisa de root
para falar com o USB e se comunicar com a câmera. Só a ponte roda com
privilégio — o servidor da página, não.

Sem câmera à mão, o `abrir.sh` é o suficiente: ele não pede senha e serve para
processar `.RAW` que já estejam em `fotos/`.

Cada etapa também funciona por linha de comando, para automatizar ou processar
em lote — veja o `COMO_USAR.md`.

## Estrutura

| | |
|---|---|
| `instalar.sh` | prepara o ambiente e confere as dependências |
| `iniciar.sh`, `abrir.sh` | sobem a interface |
| `interface.py`, `interface/` | o servidor e a página |
| `ponte_camera.py` | o único processo que roda como root |
| `campo_luz.py` | sensor → 49 sub-aberturas + refoco |
| `profundidade.py`, `animacoes.py`, `nuvem.py` | derivados, leem as vistas |
| `converter.py` | revela os `.RAW` em JPEG |
| `lyli`, `lib/` | extrator USB e suas bibliotecas |

Os dados ficam em `fotos/` (bruto), `jpg/` (revelado), `calib/` (calibração) e
`campo/` (saídas), todos criados na primeira execução.

## O que roda e onde

Duas metades com exigências bem diferentes:

| | precisa de | roda em |
|---|---|---|
| **Processar** fotos já baixadas | Python e quatro bibliotecas | qualquer macOS ou Linux |
| **Importar** da câmera | o binário `lyli`, nativo | só macOS Apple Silicon |

O `lyli` é compilado para arm64 e depende do OpenCV do Homebrew. Sem ele o
projeto continua fazendo tudo, exceto falar com a câmera — É possível receber os
`.RAW` de outra pessoa e processar em qualquer máquina.

**O binário não vem no repositório.** É um fork compilado de terceiros e só
serve a uma plataforma. Para tê-lo, compile
[martin-pr/lyli](https://github.com/martin-pr/lyli) e coloque o executável e
suas bibliotecas na raiz do projeto e em `lib/`. O `instalar.sh` detecta a
ausência e segue sem interromper.

## Créditos

Este projeto foi construído sobre o trabalho de **Christopher Hahne**
([hahne.website](https://hahne.website/)) e do **PlenoptiCam**
([github.com/hahnec/plenopticam](https://github.com/hahnec/plenopticam)).

O PlenoptiCam foi o ponto de partida. Por ele, este projeto entendeu o
formato bruto da Lytro, a estrutura das microlentes e o que significa extrair um
campo de luz. As primeiras animações que saíram desta câmera vieram dele.

O pipeline atual (`campo_luz.py`) acabou sendo reescrito específicamente por limitações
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
