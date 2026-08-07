# Estado do projeto — o pipeline e a interface

Resumo do que existe hoje. Detalhes de uso e justificativas técnicas estão no
`COMO_USAR.md`; o histórico das correções no PlenoptiCam, no `PATCHES.md`.

## Onde estamos

45 fotos extraídas de uma Lytro F01 (o software oficial não roda em Apple
Silicon). Pipeline próprio, do sensor até refoco, paralaxe e profundidade.

Processadas pelo caminho novo até agora: fotos 13, 38 e 40. As outras 42 têm os
dados brutos prontos.

A interface existe: `.venv/bin/python codigo/interface.py` abre em `localhost:8765`.
Servidor de stdlib, sem dependência nova — o `.venv` continua com as versões
fixadas intactas. Ela chama os mesmos executáveis descritos abaixo, então tudo
o que vale para eles vale para ela.

## Os executáveis

Todos rodam com `./.venv/bin/python`. O `.venv` é isolado e
tem versões fixadas (NumPy <2, SciPy <1.12) — não troque sem testar.

### 1. `importar_novas.sh` — câmera → disco

```
sudo ./importar_novas.sh
```

Precisa de `sudo` (o macOS bloqueia acesso direto ao USB) e da câmera ligada.
**Não dá para automatizar sem interação**: a senha é digitada no terminal.

Sai em `fotos/foto_NNN_IMG_MMMM.{RAW,TXT,128}`.

Para a UI: este é o único passo que exige privilégio e presença física. Vale
tratá-lo como uma ação separada, não parte do fluxo de processamento.

### 2. `codigo/converter.py` — revelar em JPEG

```
python codigo/converter.py            # processa tudo que falta em fotos/
```

Sai em `jpg/`, duas versões por foto. Idempotente: pula o que já existe.
~3 s por foto.

### 3. `codigo/campo_luz.py` — o núcleo

```
python codigo/campo_luz.py <n> [--refoco] [--paralaxe] [--ancora x0,y0,x1,y1]
                        [--abertura 3] [--sem-flat] [--saida campo]
```

~2 min por foto (mais ~4 min na primeira de cada calibração, que fica em cache).

Sai em `campo/foto_NNN/`:

| | |
|---|---|
| `vistas/NN_MM.png` | 49 sub-aberturas, grade 7×7, 370×325 px |
| `refoco/refoco_±X.X.png` | 17 planos de foco |
| `refoco.gif`, `paralaxe.gif` | animações |

As `vistas/` são o insumo de tudo que vem depois.

### 4. `codigo/profundidade.py` e `codigo/animacoes.py` — derivados

```
python codigo/profundidade.py <n> [--passo 0.05] [--alcance 1.5] [--mediana 25]
python codigo/animacoes.py <n> [--lateral] [--orbital] [--combinado] [--ancora ...]
```

Ambos leem `campo/foto_NNN/vistas/`. Profundidade leva ~10 s; animações ~30 s.
Saem `profundidade{,_cor}.png`, `profundidade.npy`, `confianca.png`,
`combinado.gif`, `orbital.gif`.

### 5. `codigo/interface.py` — a página local

```
./ABRIR-lytro-f01-toolkit              # o jeito normal: reinicia e abre
.venv/bin/python codigo/interface.py [--porta 8765] [--sem-navegador]
```

Prefira o `ABRIR-lytro-f01-toolkit`. Os arquivos da página são lidos do disco a cada
requisição, mas as rotas vivem na memória do processo — então um servidor antigo
servindo a página nova falha parecendo bug de botão: a tela monta inteira e a
ação devolve 404. Já custou uma sessão de depuração.

Servidor de stdlib (numpy, PIL e scipy vêm do venv, que já os tinha). Os
arquivos da página estão em `interface/`. Uma tarefa por vez: todas as etapas
são limitadas por CPU e rodar duas juntas só faria as duas demorarem o dobro.

O que ela resolve:

**A âncora, que era o parâmetro mais chato de acertar.** Era digitada como
`x0,y0,x1,y1` em coordenadas da vista — algo que ninguém acerta sem tentativa e
erro. Agora é arrastada com o mouse sobre a vista central.

**E é medida antes de processar.** Ao soltar o mouse, a página corre a mesma
busca de correlação que o alinhamento vai usar, sobre as quatro vistas extremas
da cruz — uns dois segundos — e diz se a região segura o alinhamento. Medido na
foto 40: a borda dos livros dá 0,95 e o interior do dedo dá 0,58. O aviso
aparece antes de gastar os 40 s da animação, que era quando o erro se revelava.
Os limiares estão em `CORR_BOA`/`CORR_RUIM` no `codigo/interface.py`.

**Trocar a âncora não reextrai nada.** A paralaxe lateral da página é o
`codigo/animacoes.py --lateral`, que lê as vistas já gravadas em vez de refazer os 2 min
da extração para mudar quatro números.

Ela varre a abertura em 24 passos com peso gaussiano, e é a soma ponderada que
produz o desfoque — varrer vista a vista daria sete degraus com tudo nítido. O
plano de foco fica travado no da âncora, o que resolve duas coisas de uma vez:
no refoco, o que está no plano focado é exatamente o que não se desloca entre as
vistas, então travar o foco na âncora também é o que a mantém parada. O valor sai
da disparidade medida pela `inclinacao_ancora`, não de procurar o plano mais
nítido.

Medido na foto 40 com a âncora nos livros: foco em s=−0,42, âncora se deslocando
0,50 px entre os extremos enquanto o dedo varre 3,50 px, e a nitidez da âncora
constante em 0,129. Leva ~20 s.

**O GIF é só visualização.** Medido no mesmo quadro: PNG de origem 1,95e-3 de
ruído, GIF gravado pelo pipeline 31,52e-3 — dezesseis vezes mais. O dano
acontece dentro do `Image.save('GIF')` quando ele recebe RGB e converte
sozinho; converter para paleta antes já derruba para 3,59e-3. Não consegui
atribuir o mecanismo ao dithering nem a paleta global — as duas hipóteses
falharam no teste.

Para material que vai virar vídeo existe o botão **Mestre de vídeo**, com um
seletor ao lado para escolher qual animação vira vídeo: lateral, órbita,
varredura de foco ou paralaxe + foco. Sai `<modo>_quadros/` com 96 PNG e
`<modo>.mp4` em H.264, que a página reproduz com `<video>`.

Os PNG são o mestre; o MP4 é para ver. H.264 sem perdas exigiria o perfil 4:4:4,
que o Chrome não decodifica — então quem alimenta um upscaler é a sequência PNG,
já que ele amplifica artefato tanto quanto detalhe.

**O refoco fica interativo de graça.** Os 17 planos já estão gravados em disco,
então a página só troca a imagem: o controle deslizante percorre a faixa de
profundidade da cena instantaneamente.

Vale lembrar, ao experimentar: ancorar no fundo em vez do primeiro plano inverte
a sensação e parece que a câmera orbita o objeto distante. É efeito legítimo, e
agora custa segundos testar.

### 6. `codigo/ponte_camera.py` — o privilégio, isolado

```
sudo .venv/bin/python codigo/ponte_camera.py
```

O `lyli` precisa de root para falar com o USB e o servidor da interface roda sem
privilégio. Em vez de subir o servidor HTTP como root, o privilégio fica neste
processo à parte: ele atende num soquete em `/tmp/lytro-ponte.sock`, com dono e
permissão do usuário do sudo, e aceita só quatro operações — listar, sondar,
miniatura, baixar. Nenhum caminho vem de quem pede; o `-f` do lyli é descrito
pelo próprio autor como "potentialy dangerous".

Sem a ponte de pé, a interface funciona igual para tudo que não é a câmera, e o
painel mostra o comando em vez de tratar a ausência como erro.

**O que derruba a câmera é a cadência, não o comando.** Cada invocação do `lyli`
abre e fecha a sessão USB, e esta não sobrevive a open/close encadeados: as
mesmas buscas digitadas à mão, com segundos entre elas, passaram quatro vezes
limpas, enquanto três seguidas pela ponte derrubaram o aparelho com
`Usbpp::DeviceTransferException`. O `importar_novas.sh` já tinha um `sleep 1`
entre downloads pelo mesmo motivo. A ponte impõe 1,5 s entre quaisquer duas
chamadas (`PAUSA`) — é por isso que puxar quatro miniaturas leva uns 15 s, e
diminuir esse número é economia falsa.

Modo avulso, sem interface: `--listar` e `--sondar`.

**A pré-visualização antes de transferir** sai do `.128` que acompanha cada foto:
128×128 em YUYV, 32 KB contra os 16 MB do RAW — 500 vezes mais barato. As fotos
já importadas têm o `.128` em disco e aparecem de graça; as novas custam uma
passagem pelo USB cada.

**O nome não identifica uma foto.** O contador da câmera reiniciou: nesta, 14
dos 45 nomes se repetem — `IMG_0001` é tanto a foto 0 quanto a 31, e assim por
diante até `IMG_0014` (13 e 44). Identidade é sempre o par (id, nome), no
soquete, na rota HTTP, no cache e na página. Usar só o nome mostraria a imagem
errada em quase um terço da galeria. E como duas fotos de mesmo nome não cabem
na mesma pasta, existe mais de uma pasta na câmera: para uma foto de nome
repetido que ainda não está em disco, a ponte recusa a miniatura em vez de
arriscar trazer a outra.

**O caminho interno do `.128`** não aparece em lugar nenhum: o `lyli -d` trabalha
por id, a listagem não mostra caminho e o binário não carrega o gabarito
(procurei nas strings). Só o `-f` busca por caminho, então a ponte tenta uma
lista de candidatos, um por vez, conferindo entre as tentativas se a câmera
ainda responde.

Medido na câmera em 5 de agosto de 2026, cada um conferido byte a byte contra a
cópia em disco:

| caminho | devolve |
|---|---|
| `I:\DCIM\100PHOTO\{nome}.128` | a foto da primeira faixa (0 para `IMG_0001`) |
| `I:\DCIM\101PHOTO\{nome}.128` | a homônima da segunda faixa (31 para `IMG_0001`) |

São duas pastas no mesmo drive — não dois drives, embora a câmera tenha mais de
um (a calibração de fábrica sai de `C:\T1CALIB\`). A ponte já nasce sabendo
destas duas, então a pré-visualização funciona sem sondar nada.

A sonda continua existindo para quando o contador reiniciar outra vez. Ela usa de
propósito um nome **repetido** com todas as cópias em disco: nome único acha uma
pasta e mais nenhuma, e é a repetição que revela as outras. Cada caminho que
responde é identificado pelo conteúdo — assim "respondeu" vira "respondeu com a
foto 31".

Para uma homônima que ainda não está em disco, a miniatura sai por eliminação:
busca em cada pasta conhecida e descarta o que bater com a cópia local de uma
irmã. Sobrando uma, é esta. Só vale se *todas* as irmãs estiverem em disco —
senão a ponte recusa, porque o que sobrou pode ser qualquer uma delas.

O que a interface **não** resolve:

**Escolher fotos que rendem.** Cena sem separação de profundidade não tem
paralaxe nem refoco a mostrar (fotos 17, 23 e 27 são assim), e continua não
havendo como saber antes de extrair o campo — o pré-voo da âncora precisa das
vistas, que são justamente o que custa 2 min. O que a página faz é mostrar a
separação de profundidade depois, no cabeçalho da foto, o que ao menos deixa o
julgamento registrado em vez de refeito a cada visita.

## Limites que a UI não pode contornar

- **Resolução 370×325.** Uma microlente vira um pixel. Limite físico do sensor.
- **Superfície lisa não tem profundidade medível.** No interior dos dedos da
  foto 40 a estimativa oscila entre +0,30 e +0,75 conforme detalhes triviais do
  processamento. Não é ajuste faltando, é ausência de sinal.
- **Refoco só alcança a faixa de profundidade da cena.** Objeto a centímetros
  contra fundo a metros (foto 39) tem disparidade além do limite de amostragem e
  o fundo não volta ao foco.

## Três armadilhas registradas

Custaram tempo e não são óbvias:

**Validar por disparidade, nunca por nitidez.** A variância do Laplaciano me
enganou três vezes — sobe com ruído e com contraste, não só com detalhe.

**Abertura tem que ser ±3.** Com ±5 as vistas extremas viram cópias uma da outra
por aliasing (o passo entre microlentes é ~10 px) e a paralaxe some. O contraste
de nitidez *sobe*, o que torna o erro convincente.

**Mais processamento nem sempre é melhor.** No mapa de profundidade, mediana
simples bateu o pipeline elaborado por quase o dobro.
