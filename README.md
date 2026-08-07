# lytro-extract

Recupera e processa fotos de uma **Lytro de 1ª geração (F01)** sem o software
oficial, que não roda em Mac Apple Silicon — o instalador dele falha ao carregar
uma extensão de kernel só-Intel, e kexts não passam por Rosetta.

Do sensor até refoco, paralaxe, mapa de profundidade e nuvem de pontos 3D, com
uma interface no navegador.

## O que roda onde

Duas metades com exigências bem diferentes:

| | precisa de | roda em |
|---|---|---|
| **Processar** fotos já baixadas | Python e quatro bibliotecas | qualquer macOS ou Linux |
| **Importar** da câmera | o binário `lyli`, nativo | só macOS Apple Silicon |

O `lyli` é compilado para arm64 e depende do OpenCV do Homebrew. Sem ele o
projeto continua fazendo tudo, exceto falar com a câmera — dá para receber os
`.RAW` de outra pessoa e processar em qualquer máquina.

**O binário não vem no repositório.** É um fork compilado de terceiros e só
serve a uma plataforma. Para tê-lo, compile
[martin-pr/lyli](https://github.com/martin-pr/lyli) e coloque o executável e
suas bibliotecas na raiz do projeto e em `lib/`. O `instalar.sh` detecta a
ausência e segue sem interromper.

## Instalar

```
./instalar.sh
```

Cria o ambiente virtual, instala as dependências e confere o resto. Pode rodar
quantas vezes quiser; não apaga nada.

Ele avisa, sem interromper, sobre o que é opcional:

- **ffmpeg** — só para as saídas em vídeo (`brew install ffmpeg`)
- **lyli** — só para importar da câmera
- **calibração** — veja abaixo

O projeto funciona de qualquer pasta. Não há caminho fixo em lugar nenhum: tudo
se resolve a partir de onde os arquivos estão.

## A calibração é da sua câmera

Antes do primeiro campo de luz, com a câmera conectada:

```
sudo ./lyli -t ./calib
```

São ~1 GB de imagens brancas gravadas na fábrica, que descrevem as microlentes
**daquela unidade**. Não dá para usar as de outra câmera: os centros de
microlente diferem, e é justamente a precisão deles que faz o refoco funcionar.

## Usar

```
./iniciar.sh        # ponte com a câmera + interface + navegador
./abrir.sh          # só a interface, sem câmera e sem senha
```

A interface abre em `localhost:8765`. De lá dá para importar da câmera,
pré-visualizar antes de transferir, extrair o campo de luz, escolher a âncora
com o mouse e gerar animações, profundidade e nuvem de pontos.

O `iniciar.sh` pede a senha do sudo uma vez: o `lyli` precisa de root para falar
com o USB. Só a ponte roda com privilégio; o servidor da página, não.

Tudo também funciona por linha de comando — veja o `COMO_USAR.md`.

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

## Créditos

Este projeto foi construído sobre o trabalho de **Christopher Hahne**
([hahne.website](https://hahne.website/)) e do **PlenoptiCam**
([github.com/hahnec/plenopticam](https://github.com/hahnec/plenopticam)).

O PlenoptiCam foi o ponto de partida: foi por ele que este projeto entendeu o
formato bruto da Lytro, a estrutura das microlentes e o que significa extrair um
campo de luz. As primeiras animações que saíram desta câmera vieram dele.

O pipeline atual (`campo_luz.py`) acabou reescrito, por um motivo específico e
não por mérito: na Lytro de 1ª geração os centros de microlente calculados pelo
PlenoptiCam erram 3,76 px em média, numa microlente de 10 px, e a informação
angular se perde logo na primeira etapa. O `PATCHES.md` registra as correções
que foram aplicadas antes dessa conclusão, e o `COMO_USAR.md` traz a comparação
medida entre os dois caminhos.

Nada disso diminui a dívida: sem o PlenoptiCam este projeto não teria começado,
e a decisão de reescrever só foi possível porque havia com o que comparar.

O extrator USB `lyli` é um fork de
[martin-pr/lyli](https://github.com/martin-pr/lyli), que é o que torna possível
falar com a câmera sem o software oficial.

## Licença

GPL v3.0 — veja `LICENSE`. É a mesma licença do PlenoptiCam e do lyli. Nenhum
código deste projeto deriva deles, mas a escolha é deliberada: mantém as
melhorias disponíveis para a comunidade que tornou este trabalho possível.

## Documentação

- **`README.en.md`** — resumo em inglês
- **`COMO_USAR.md`** — cada etapa, os parâmetros e o que foi medido
- **`PARA_INTERFACE.md`** — o desenho da interface e as decisões dela
- **`PATCHES.md`** — correções no PlenoptiCam, hoje legado

Os dois primeiros registram bastante coisa medida, incluindo armadilhas que
custaram tempo. Vale ler antes de mudar parâmetros: várias escolhas que parecem
arbitrárias têm número por trás.
