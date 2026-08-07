# Lytro no Mac — como usar

Recuperação e processamento das fotos de uma Lytro de 1ª geração (F01) num Mac
Apple Silicon, onde o software oficial não roda.

Para instalar do zero, comece pelo `README.md` — este documento assume o
ambiente já preparado pelo `./INSTALACAO-lytro-f01-toolkit`.

O fluxo completo: **extrair da câmera** → **revelar em JPEG** → **campo de luz**
(refoco e paralaxe).

## Pelo navegador

Tudo abaixo, fora a importação da câmera, também roda por uma página local:

```
./ABRIR-lytro-f01-toolkit
```

Derruba a instância anterior, sobe a nova e abre o navegador. Use sempre este
script em vez de chamar o `codigo/interface.py` direto: os arquivos da página são lidos
do disco a cada requisição, mas as rotas vivem na memória do processo, então um
servidor antigo servindo a página nova falha de um jeito que parece bug de botão
— a tela aparece inteira e a ação devolve 404. Se houver tarefa em andamento, o
script avisa e não derruba nada.

Abre em `localhost:8765` com a galeria das fotos, a âncora selecionável com o
mouse e as ações do pipeline. Vale principalmente pela âncora: em vez de
adivinhar quatro números, a região é arrastada sobre a vista central e medida
antes de processar. O resto deste documento continua valendo — a página só
chama estes mesmos scripts.

Para importar da câmera pela página, suba também a ponte, que é o único
processo que roda como root:

```
sudo .venv/bin/python codigo/ponte_camera.py
```

Ou faça tudo de uma vez — ponte, interface e Chrome:

```
./CONECTAR-lytro-f01-toolkit
```

Pede a senha do sudo uma vez no início, espera a ponte responder, sobe a
interface e abre o navegador. `ctrl-c` encerra os dois. Se a ponte não subir,
ele avisa e segue com a interface assim mesmo — só o painel da câmera fica
indisponível.

---

## 1. Extrair da câmera

Com a câmera ligada e conectada por USB:

```
sudo ./importar_novas.sh
```

Compara a lista da câmera com o que já está em `fotos/` (por id **e** nome, já que
os nomes se repetem entre as pastas internas da câmera), baixa só o que falta,
devolve a posse dos arquivos para você e já converte em JPEG.

Se mais de 5 fotos aparecerem como novas, ele para e pede confirmação — isso
costuma significar que a ordem da lista mudou, não que há 5 fotos novas.
Para seguir mesmo assim: `FORCAR=1 sudo -E ./importar_novas.sh`.

**Se o download falhar**, o script para na hora. Não é desistência: uma falha de
transferência trava o estado USB da câmera, que passa a não responder nem ao
handshake — insistir só gasta tempo. Desconecte o cabo, desligue e ligue a
câmera, reconecte e rode de novo. Ele retoma de onde parou.

Para baixar tudo do zero: `sudo ./extract_all.sh`.

### Calibração de fábrica (só uma vez)

```
sudo ./lyli -t ./calib
```

Baixa as 62 imagens brancas gravadas na fábrica em `C:\T1CALIB\` da câmera
(~1 GB). Elas descrevem as microlentes daquela unidade e são indispensáveis para
o campo de luz. Não é preciso fotografar nada — já vêm prontas.

## 2. Revelar em JPEG

```
./.venv/bin/python codigo/converter.py
```

Gera `jpg/` com duas versões de cada foto: resolução máxima (1640×1640, mostra a
textura das microlentes) e uma suavizada em 820 px. Pula o que já está feito.

## 3. Campo de luz — refoco e paralaxe

```
./.venv/bin/python codigo/campo_luz.py <foto> [--refoco] [--paralaxe] [--ancora x0,y0,x1,y1]
```

Ex.: `codigo/campo_luz.py 40 --refoco --paralaxe --ancora 20,235,148,352`

Leva ~2 min por foto. A primeira de cada calibração demora uns 4 min a mais,
detectando os centros de microlente; depois fica em cache em
`calib/centros_MOD_XXXX.npy` e as fotos seguintes com o mesmo zoom/foco reusam.

Saída em `campo/foto_XXX/`:

| | |
|---|---|
| `vistas/` | 49 sub-aberturas (grade 7×7) |
| `refoco/` | 17 planos de foco |
| `refoco.gif` | o foco viajando pela cena |
| `paralaxe.gif` | a lente varrendo de lado a lado |

## 4. Mapa de profundidade

```
./.venv/bin/python codigo/profundidade.py <foto>
```

Precisa das vistas já geradas pelo passo 3. Leva ~10 s.

Gera `profundidade_cor.png` (vermelho = perto, azul = longe), `profundidade.png`
em cinza, `confianca.png` e `profundidade.npy` com os valores crus.

Método: **correspondência**. Para cada deslocamento, as vistas são alinhadas e
comparadas pixel a pixel; onde o deslocamento corresponde à profundidade real,
todas concordam e a variância despenca.

Duas escolhas que importaram:

**Deslocamento por Fourier**, não por interpolação. Interpolar suaviza, e a
suavização reduz a variância — o que enviesa a medida a favor de deslocamentos
não-nulos. Com interpolação linear a curva ganhava uma cova espúria perto de
s=0; com Fourier o deslocamento é exato e o viés some.

**Limpeza mínima: só mediana.** Cheguei a montar máscara de confiança +
difusão anisotrópica guiada pela cor + filtro guiado. Piorou pela metade — a
máscara descartava pixels bons e a difusão os substituía por valores do fundo.
A mediana sobre o valor cru dá separação dedo/fundo de 1,05 contra 0,62 do
pipeline elaborado. A `confianca.png` continua sendo gravada, mas só como
diagnóstico: não filtra mais nada.

**A faixa de busca precisa conter a cena.** Comecei com ±0,8 e o dedo da foto 40
está em s≈0,92 — fora dela. A curva de custo caía até o limite sem atingir
mínimo, e o próprio teste de "mínimo na borda" descartava esses pixels. Com
±1,5 os pixels confiáveis foram de 59% para 85%.

Validação (mediana por região, tem que ordenar pela distância):

| foto | perto | meio | longe |
|------|-------|------|-------|
| 38 | planta −0,012 | garrafa −0,060 | cadeira −0,326 |
| 40 | dedo +0,243 | — | cão −0,246, livros −0,317 |

A qualidade depende da separação de profundidade da cena: a foto 40 (dedo a
centímetros, cômodo a metros) sai com a silhueta dos dedos bem definida; a 38
(tudo entre 0,4 e 2 m) sai mais ruidosa.

## 5. Nuvem de pontos 3D

```
./.venv/bin/python codigo/nuvem.py <foto> [--plano-focal 0.40] [--orbita]
```

Precisa do mapa de profundidade (passo 4). Gera `nuvem.ply` colorido,
`nuvem.png` e, com `--orbita`, `nuvem_quadros/` mais `nuvem.mp4`.

A geometria vem dos metadados da foto, não de estimativa:

| | |
|---|---|
| `focalLength` | 6,65 mm |
| `lensPitch` | 14 µm |
| `pixelPitch` | 1,4 µm |
| `fNumber` | 1,92 |

O passo da microlente dividido pelo do sensor dá **10 px por microlente**, que
confere com os 9,98 px que o `codigo/campo_luz.py` mede da imagem branca — metadado e
medição concordam.

Daí sai a base entre vistas vizinhas (0,346 mm) e a relação entre disparidade e
distância: `1/Z = 1/Z_foco + 6,078·s`.

**O plano focal é o único parâmetro livre.** Os metadados trazem `focusStep` e
`infinityLambda`, mas não o mapeamento deles para metros. `--plano-focal` define
`Z_foco`, e ele estica ou comprime a profundidade inteira. A física limita a
escolha: se o plano for longe demais, os pontos de disparidade mais negativa
cairiam além do infinito, e o script avisa qual é o teto para aquela cena.

Com 0,40 m na foto 40 o dedo sai a 12,9 cm e o cômodo a 2,50 m — coerente com a
cena, que é o teste que importa.

**A nuvem é 2,5D.** Vem de um ponto de vista só: não há dados atrás dos objetos,
e de lado ela vira um leque de raios saindo da câmera. As estrias radiais são
erro de profundidade esticado ao longo desses raios. Por isso a órbita varre uns
20°, não uma volta inteira.

## 6. Animações extras

```
./.venv/bin/python codigo/animacoes.py <foto> [--lateral] [--orbital] [--combinado] [--ancora x0,y0,x1,y1]
```

Sem nenhuma opção, gera a lateral e a orbital. Usa as vistas do passo 3.

**`lateral.gif`** — a lente varre de uma extremidade à outra com o foco travado
no plano da âncora. É a animação principal, e a que a interface gera.

A abertura varre em 24 passos com peso gaussiano: é a soma ponderada que produz
o desfoque, já que uma vista isolada tem tudo em foco. Varrer vista a vista
daria sete degraus e nenhuma profundidade de campo.

Travar o foco na âncora não é escolha estética. No refoco, o que está no plano
focado é justamente o que não se desloca entre as vistas — então o mesmo `s` que
põe a âncora em foco é o que a mantém parada, e não é preciso alinhar nada
depois. O valor vem da disparidade medida (`inclinacao_ancora`), nunca de
procurar o plano mais nítido.

Medido na foto 40, âncora nos livros: foco em s=−0,42, âncora deslocando 0,50 px
entre os extremos contra 3,50 px do dedo, nitidez da âncora constante.

Roda a 30 ms por quadro (1,38 s o ciclo), contra os 110 ms das outras. O GIF
guarda a duração em centésimos de segundo, então 30 é o valor atingível mais
próximo de quatro vezes mais rápido — dá 3,7×. Não desça para 20: além de virar
5,5×, é a fronteira onde vários navegadores descartam o valor e impõem 100 ms.

### `--video` — o mestre

```
codigo/animacoes.py <foto> --video --lateral [--passos 96] [--fps 24] --ancora x0,y0,x1,y1
```

`--video` é um modificador: vale para o modo escolhido — `--lateral`,
`--orbital`, `--foco` ou `--combinado`. Grava `<modo>_quadros/0000.png…` e
`<modo>.mp4`.

**A sequência PNG é o mestre; o MP4 é para ver.** Não dá para ter os dois num
arquivo só: H.264 sem perdas existe, mas exige o perfil 4:4:4, que o Chrome não
decodifica. Então o vídeo é comprimido de propósito (H.264 crf 14) e os PNG
ficam sendo a fonte para editor e upscaler. Com `--mov` sai também um QuickTime
RLE sem perdas — verificado: os quadros voltam dele bit a bit idênticos.

`--codec hevc` existe, mas o suporte a H.265 no Chrome depende de hardware e
sistema; H.264 é o que toca em todo lugar.

Lados ímpares são cortados em até um pixel, porque o 4:2:0 exige dimensões
pares e uma faixa preta seria mais visível que a falta de uma coluna.

**Use isto, não o GIF, para qualquer coisa que vá para edição ou para um
upscaler.** Medido no mesmo quadro: o PNG de origem tem ruído 1,95e-3 e o GIF
que o pipeline grava, 31,52e-3 — dezesseis vezes mais. Um upscaler de IA não
distingue artefato de detalhe e amplifica os dois.

Sem ida-e-volta: em vídeo o laço, a inversão e a velocidade se resolvem na linha
de tempo, e quadros duplicados só dariam trabalho a mais ao upscaler.

Os quadros são calculados, não capturados, então `--passos` é livre — 96 a
24 fps dá quatro segundos de movimento realmente amostrado, sem interpolação.

Tempos medidos com 96 passos, na foto 40:

| modo | tempo | por quê |
|---|---|---|
| `--lateral` | ~14 s | o deslocamento não muda entre quadros: 49 interpolações no total |
| `--orbital` | ~13 s | idem |
| `--foco` | ~50 s | `s` muda a cada quadro, então são 96×49 interpolações |
| `--combinado` | ~67 s | idem, mais o peso gaussiano |

A lateral já levou 12 min. O laço redeslocava as 49 vistas a cada quadro, quando
o deslocamento depende só de `(i,j)` e do plano de foco — nenhum dos dois muda
entre quadros. Deslocar uma vez e reusar cortou 70×, e tornou a interpolação
cúbica barata o bastante para ser o padrão onde ela cabe (a diferença para a
linear é de 0,64 nível em 255, na mesma ordem do ruído). No foco e no combinado
não há o que reusar, então lá é ordem 1.

**A órbita em vídeo não é a mesma do GIF.** No GIF cada quadro é uma vista real,
e num grid 7×7 de raio 3 existem só 18 posições distintas — pedir 96 quadros
dali repetiria cada uma cinco vezes. No vídeo o centro da abertura percorre o
círculo em posições fracionárias e a soma ponderada sintetiza o ponto de vista
intermediário, com sigma 0,9 em vez de 1,6: estreito o bastante para interpolar
sem borrar como a lateral.

**`combinado.gif`** — a mesma varredura, mas com o foco caminhando do primeiro
plano até o fundo durante o percurso. Movimento duplo: saiu da interface por ser
carregado demais, e continua disponível aqui.

Paralaxe vem de mudar o ponto de vista; desfoque vem de somar várias vistas. Uma
vista isolada tem tudo em foco, então não dá para deslizar por uma de cada vez e
refocar junto. A solução é mover a **abertura**: a soma é feita com peso
gaussiano centrado numa posição que varre a grade. O centro dá o ponto de vista,
a largura continua produzindo o desfoque.

A faixa de foco vem do `profundidade.npy`, se existir — na foto 40 isso dá
+0,83 → −0,33, contra os ±0,5 que eu havia fixado, que nem chegavam a focar o
dedo. Medido: o fundo dobra de nitidez (+99%) ao longo do movimento.

**`orbital.gif`** — a lente descreve um círculo (baixo, esquerda, cima, direita)
em ciclo contínuo, com o foco fixo. 18 vistas distintas num raio de 3.

Cada quadro é uma vista isolada, alinhada pela âncora usando o modelo linear da
paralaxe (deslocamento por passo de vista, estimado das vistas extremas) em vez
de casar quadro a quadro por busca. Medido na foto 40: âncora fica em 0,71 px
enquanto o fundo orbita 4,91 px.

### A âncora da paralaxe

O segundo argumento (`--ancora`) é a região que fica **cravada** no lugar
enquanto o resto varre. É isso que torna o efeito evidente — sem ancorar, a
imagem inteira desliza junto e a paralaxe some visualmente.

**Ancore em textura ou borda, nunca em superfície lisa.** Na foto 40 a primeira
tentativa, ancorando na área grande dos dedos (desfocada e sem textura), deixou a
âncora varrendo 2,5 px em vez de ficar parada — a correlação fica mal
condicionada. A borda do dedo (contraste 48 contra 22) segurou corretamente.

### Parâmetros

**Abertura** (`--abertura`, padrão 3): deslocamento angular máximo em px dentro
da microlente.

**Não aumente para 5.** O passo entre microlentes é ~10 px, então ±5 cai na
fronteira com a vizinha: a vista em du=−5 vira a de du=+5 deslocada de uma
coluna, e a informação angular se perde inteira por aliasing.

| disparidade entre vistas extremas (foto 40) | ±3 | ±5 |
|---|---|---|
| dedo (perto) | +5,50 px | +1,00 px |
| livros (longe) | −2,50 px | +1,00 px |
| **separação** | **8,0 px** | **zero** |

Cheguei a adotar ±5 porque o *contraste de nitidez* do refoco subia. Ele sobe
porque somar vistas quase idênticas preserva nitidez — não porque o refoco
melhorou. **Valide sempre por disparidade, nunca por nitidez.**

**Campo plano** (ligado; `--sem-flat` desliga): cada amostra da foto é dividida
pela imagem branca amostrada na *mesma* posição angular. Corrige de uma vez a
vinheta da microlente, a da lente principal e a variação de sensibilidade entre
microlentes. Recupera detalhe nas sombras e sobe o contraste de foco ~10%.

**Fator vertical** do refoco: 9,98/8,65 = 1,154, a razão entre os passos
horizontal e vertical das microlentes. Está no código, não é ajustável.

---

## Por que não usar o PlenoptiCam

Foi o caminho tentado primeiro, e ele **não produz refoco** nesta câmera. A causa
é a calibração: os centros de microlente que ele calcula erram **3,76 px em
média** (medido contra os discos reais da imagem branca), numa microlente de
10 px de diâmetro. A amostragem cai fora do centro, muitas vezes já dentro da
vizinha, e a informação angular se perde logo na primeira etapa.

| | PlenoptiCam | codigo/campo_luz.py |
|---|---|---|
| contraste do perfil da abertura | 1,83 | **2,67** |
| pico do perfil | deslocado (+2,+2) | **centrado (0,0)** |
| disparidade dedo / cão (foto 40) | +1,50 / +1,50 | **+0,25 / −2,50** |
| refoco seletivo | não | **sim** |

Dedo e cão davam disparidade **idêntica** pelo caminho antigo — impossível para
objetos a centímetros e a metros.

**Como verificar se uma calibração está boa**: amostre a imagem branca em cada
deslocamento angular e olhe o perfil. Tem que dar um disco centrado em (0,0).
Errado dá contraste 1,83 com o pico deslocado; certo dá 2,67 centrado.

Os scripts do caminho antigo (`lightfield.sh`, `prep_lightfield.py`,
`refoco_fino.py`, `paralaxe.py`) continuam no diretório e funcionam, mas não há
mais motivo para usá-los: refoco, paralaxe e profundidade saem melhores pelo
caminho novo. As saídas antigas foram apagadas (eram 1,8 GB); os GIFs que
valiam estão em `resultados/`, sem o sufixo `_NOVO`. As correções aplicadas no
PlenoptiCam estão no `PATCHES.md` — só importam se alguém reinstalar o pacote.

---

## Resultados medidos

**Disparidade** entre as vistas extremas — a medida que vale, porque é direta:

| foto | perto | longe | separação |
|------|-------|-------|-----------|
| 38 | planta −0,50 px | cadeira −2,75 px | 2,25 px |
| 40 | dedo +5,50 px | livros −2,50 px | 8,0 px |

**Paralaxe ancorada** (foto 40, `codigo/campo_luz.py`): âncora fica em 0,71 px enquanto
o fundo orbita 4,91 px.

As fotos 3, 13, 27, 39, 43 e 44 só foram processadas pelo caminho antigo. Os
GIFs de paralaxe delas estão em `resultados/` e são bons, mas os números de
disparidade que medi na época estão comprimidos pelo erro de calibração — não
sirvam de referência. Reprocessar com `codigo/campo_luz.py` dá valores corretos.

---

## Limitações

- **Resolução 370×325 px.** Uma microlente vira um pixel — é o limite físico do
  sensor plenóptico, e foi o que enterrou a Lytro comercialmente.
- **A cena precisa ter profundidade.** Fotos onde tudo está a distâncias
  parecidas (17, 23, 27) não têm o que refocar nem paralaxe para mostrar. O ideal
  é objeto próximo a ~30-50 cm e fundo a 1-2 m.
- **Superfície lisa não tem profundidade medível.** Sem textura, as vistas não
  têm como discordar. No interior dos dedos da foto 40 a curva de custo é plana
  (contraste 1,3 contra 6,5 nas bordas) e a estimativa oscila com escolhas
  triviais — mudar a conversão RGB→cinza move o valor de +0,30 para +0,75.
  Preencher essas áreas de forma convincente é problema de segmentação, não de
  campo de luz. Tentei quatro abordagens de difusão; todas pioraram.
- **Fotos escuras rendem mapas ruidosos** (a foto 0 foi a ISO 3200).

## Estrutura do diretório

| | |
|---|---|
| `fotos/` | dados brutos do sensor (.RAW + .TXT + .128) |
| `jpg/` | fotos reveladas |
| `calib/` | 62 imagens brancas de fábrica + centros detectados em cache |
| `campo/` | saídas do `codigo/campo_luz.py` |
| `resultados/` | todos os GIFs gerados, reunidos num lugar só |
| `.venv/` | Python isolado, criado pelo `INSTALACAO-lytro-f01-toolkit` |
| `lyli` | extrator USB compilado (fork martin-pr/lyli + libusbpp) |
| `lib/` | `liblyli.dylib` e `libusbpp.dylib`, achadas por `@executable_path/lib` |
| `CONECTAR-lytro-f01-toolkit` | ponte + interface + Chrome, num comando só |
| `ABRIR-lytro-f01-toolkit` | só a interface, derrubando a instância anterior |
| `interface/` | página local (HTML, CSS e JS servidos pelo `codigo/interface.py`) |

## Lições que custaram tempo

**A métrica de nitidez engana — três vezes neste projeto.** A variância do
Laplaciano sobe com ruído e com contraste, não só com detalhe. Ela me fez
concluir que o refoco era impossível, depois que a abertura ±5 era melhor
(quando destruía a paralaxe por aliasing), e mais tarde que certos planos
focavam quando só estavam ruidosos. **Para campo de luz, valide por
disparidade** — é direta e não se deixa enganar. Para nitidez, confira a olho
num alvo com texto.

**Concordância não é confirmação.** Cheguei a concluir "é limitação física da
câmera" apoiado em duas medições que concordavam — mas ambas partiam das mesmas
vistas defeituosas. Medidas que compartilham a origem não se confirmam.

**Mais processamento nem sempre é melhor.** No mapa de profundidade montei
máscara de confiança + difusão anisotrópica + filtro guiado. A mediana simples
sobre o valor cru deu quase o dobro de separação (1,05 contra 0,62): o pipeline
elaborado descartava pixels bons e os substituía por valores do fundo.
