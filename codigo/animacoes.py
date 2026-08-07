#!/usr/bin/env python3
"""
Animações a partir das vistas geradas pelo campo_luz.py.

`--lateral`    A lente varre de uma extremidade à outra, com o foco travado no
               plano da âncora. É a animação principal.

`--orbital`    A lente descreve um círculo — baixo, esquerda, cima, direita — em
               ciclo contínuo, com o foco fixo.

`--combinado`  Como a lateral, mas o plano de foco caminha do primeiro plano até
               o fundo durante a varredura. Movimento duplo; sai da interface,
               continua aqui.

`--video`      Mestre sem perdas da lateral: sequência PNG mais um `.mov` em
               QuickTime RLE. Para material que vai para edição ou para um
               upscaler — o GIF injeta 16x mais ruído que o PNG de origem, e um
               upscaler amplifica artefato tanto quanto detalhe. Como os quadros
               são calculados e não capturados, `--passos` é livre: 96 a 24 fps
               dá quatro segundos de movimento realmente amostrado.

Tudo é lido das vistas já gravadas pelo campo_luz.py, então trocar a âncora
custa segundos em vez dos dois minutos da extração — que é o que torna a escolha
por tentativa viável.

Uso: animacoes.py <foto> [--lateral] [--orbital] [--combinado]
                         [--ancora x0,y0,x1,y1]
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import shift as ndshift

# A raiz do projeto, um nível acima de codigo/: é lá que ficam fotos/,
# calib/, campo/ e jpg/. O código mora aqui dentro; os dados, não.
BASE = Path(__file__).resolve().parent.parent
PASSO_H, PASSO_V = 9.98, 8.65
FATOR_VERT = PASSO_H / PASSO_V

# Milissegundos por quadro.
#
# O GIF guarda a duração em centésimos de segundo, então só múltiplos de 10 são
# atingíveis: pedir 28 grava 20. A lateral usa 30 — o mais perto de quatro vezes
# mais rápido que os 110 originais (dá 3,7×). Não desça para 20: além de ser
# 5,5×, é a fronteira onde vários navegadores descartam o valor e impõem 100 ms.
MS_PADRAO = 110
MS_LATERAL = 30


def carregar(pasta):
    vistas = {}
    for f in sorted((pasta / 'vistas').glob('*.png')):
        i, j = (int(v) for v in f.stem.split('_'))
        vistas[(i, j)] = np.asarray(Image.open(f).convert('RGB'), np.float32) / 255
    if not vistas:
        raise SystemExit(f'nenhuma vista em {pasta}/vistas — rode o campo_luz.py antes')
    return vistas


def inclinacao_ancora(vistas, N, box):
    """Quanto a âncora se desloca por passo de vista, nos dois eixos.

    Estimado por correlação entre as vistas extremas. Serve para manter a âncora
    parada: em vez de casar cada quadro por busca (caro e instável em superfície
    lisa), o deslocamento vem do modelo linear, que é o comportamento real da
    paralaxe.
    """
    x0, y0, x1, y1 = box
    C = N // 2

    def desloc(a, b, eixo):
        A = a[y0:y1, x0:x1].mean(axis=2)
        A = A - A.mean()
        melhor = (0.0, -1.0)
        for d in np.arange(-15, 15.01, 0.25):
            v = (d, 0, 0) if eixo == 0 else (0, d, 0)
            B = ndshift(b, v, order=1, mode='nearest')[y0:y1, x0:x1].mean(axis=2)
            B = B - B.mean()
            c = float((A * B).sum() / np.sqrt((A ** 2).sum() * (B ** 2).sum() + 1e-9))
            if c > melhor[1]:
                melhor = (float(d), c)
        return melhor

    dv, cv = desloc(vistas[(0, C)], vistas[(N - 1, C)], 0)
    du, cu = desloc(vistas[(C, 0)], vistas[(C, N - 1)], 1)
    print(f'  âncora: {dv:+.2f} px na vertical (corr {cv:.2f}), '
          f'{du:+.2f} px na horizontal (corr {cu:.2f})')
    return dv / (N - 1), du / (N - 1)


def salvar_gif(quadros, caminho, ms):
    quadros[0].save(caminho, save_all=True, append_images=quadros[1:],
                    duration=ms, loop=0)
    print(f'  -> {caminho}')


def para_imagem(a, margem):
    a = np.clip(a, 0, 1)
    if margem:
        a = a[margem:-margem, margem:-margem]
    return Image.fromarray((a * 255).astype(np.uint8))


def faixa_de_foco(dst, padrao=(0.5, -0.5)):
    """Do primeiro plano ao fundo, lido do mapa de profundidade se existir.

    Fixar a faixa num valor arbitrário desperdiça metade do movimento: na foto
    40 o dedo está em s≈+0,9, então varrer só até +0,5 nunca chega a focá-lo.
    """
    p = dst / 'profundidade.npy'
    if not p.exists():
        return padrao
    d = np.load(p)
    perto, longe = np.percentile(d, 97), np.percentile(d, 3)
    print(f'  faixa de foco vinda do mapa de profundidade: {perto:+.2f} -> {longe:+.2f}')
    return (float(perto), float(longe))


def combinado(vistas, N, dst, ms, quadros_n=24, sigma=1.6, faixa=None):
    faixa = faixa or faixa_de_foco(dst)
    """Paralaxe lateral e varredura de foco no mesmo movimento.

    Uma vista isolada tem tudo em foco — desfoque exige somar várias. Então em
    vez de deslizar por uma vista de cada vez, a soma é feita com peso gaussiano
    centrado numa posição que varre a grade. O centro do peso dá o ponto de
    vista; a largura dele continua produzindo o desfoque.
    """
    C = (N - 1) / 2
    ii = np.array([k[0] for k in vistas])
    jj = np.array([k[1] for k in vistas])
    chaves = list(vistas)
    margem = int(np.ceil(abs(max(faixa, key=abs)) * C * FATOR_VERT)) + 2

    saida = []
    for n in range(quadros_n):
        t = n / (quadros_n - 1)
        jc = 1 + (N - 3) * t                      # centro da abertura varre em x
        s = faixa[0] + (faixa[1] - faixa[0]) * t  # plano de foco caminha
        w = np.exp(-(((jj - jc) ** 2 + (ii - C) ** 2) / (2 * sigma ** 2)))
        w /= w.sum()

        acc = np.zeros_like(vistas[chaves[0]])
        for (i, j), peso in zip(chaves, w):
            acc += peso * ndshift(vistas[(i, j)],
                                  ((i - C) * s * FATOR_VERT, (j - C) * s, 0),
                                  order=1, mode='nearest')
        saida.append(para_imagem(acc, margem))
        print(f'  quadro {n+1}/{quadros_n}  vista x={jc:.2f}  foco s={s:+.2f}')

    ciclo = saida + saida[-2:0:-1]
    salvar_gif(ciclo, dst / 'combinado.gif', ms)


def orbital(vistas, N, dst, ms, box, passos=24, raio=None):
    """A lente percorre um círculo: baixo, esquerda, cima, direita.

    Cada quadro é uma vista isolada (foco fixo, tudo nítido). Todas são alinhadas
    pela âncora, senão a imagem inteira gira junto e a paralaxe some.
    """
    C = N // 2
    raio = raio if raio is not None else C
    incl_v, incl_h = inclinacao_ancora(vistas, N, box)

    saida = []
    vistos = []
    for n in range(passos):
        ang = 2 * np.pi * n / passos          # começa embaixo, gira no sentido horário
        di = raio * np.cos(ang)
        dj = -raio * np.sin(ang)
        i = int(np.clip(round(C + di), 0, N - 1))
        j = int(np.clip(round(C + dj), 0, N - 1))
        vistos.append((i, j))
        # Desfaz o deslocamento que a âncora sofreria nesta posição.
        # O sinal é positivo: `inclinacao_ancora` mede quanto é preciso deslocar
        # a vista extrema para ela casar com a primeira, ou seja, já é o valor
        # que cancela — negá-lo dobrava o movimento em vez de anulá-lo.
        v = ndshift(vistas[(i, j)],
                    ((i - C) * incl_v, (j - C) * incl_h, 0),
                    order=3, mode='nearest')
        saida.append(v)

    margem = int(np.ceil(max(abs(incl_v), abs(incl_h)) * C)) + 2
    quadros = [para_imagem(a, margem) for a in saida]
    print(f'  {len(set(vistos))} vistas distintas no círculo de raio {raio}')
    salvar_gif(quadros, dst / 'orbital.gif', ms)


def quadros_lateral(vistas, N, box, passos, sigma=1.6, ordem=1):
    """Os quadros da varredura lateral, sem decidir como serão gravados.

    O número de passos é livre: cada quadro é uma posição de abertura realmente
    calculada, não um quadro interpolado depois. Para vídeo vale pedir muitos —
    custa tempo de cálculo e nada mais.
    """
    C = (N - 1) / 2
    incl_v, incl_h = inclinacao_ancora(vistas, N, box)
    s = incl_h
    print(f'  foco travado em s={s:+.2f}, o plano da âncora')

    ii = np.array([k[0] for k in vistas])
    jj = np.array([k[1] for k in vistas])
    chaves = list(vistas)
    margem = int(np.ceil(abs(s) * C * FATOR_VERT)) + 2

    # O deslocamento de cada vista depende só de (i, j) e do plano de foco —
    # nada disso muda de quadro para quadro. O que varia é apenas o peso
    # gaussiano. Deslocar uma vez e reusar troca 96x49 interpolações por 49, e é
    # o que torna a interpolação cúbica viável: ela custa 8,8x mais que a
    # linear, mas agora sobre um quinquagésimo do trabalho.
    deslocadas = [ndshift(vistas[(i, j)],
                          ((i - C) * s * FATOR_VERT, (j - C) * s, 0),
                          order=ordem, mode='nearest')
                  for (i, j) in chaves]

    saida = []
    for n in range(passos):
        t = n / (passos - 1)
        jc = 1 + (N - 3) * t                  # centro da abertura varre em x
        w = np.exp(-(((jj - jc) ** 2 + (ii - C) ** 2) / (2 * sigma ** 2)))
        w /= w.sum()

        acc = np.zeros_like(deslocadas[0])
        for d, peso in zip(deslocadas, w):
            acc += peso * d
        saida.append(para_imagem(acc, margem))
    return saida


def lateral(vistas, N, dst, ms, box, quadros_n=24, sigma=1.6):
    """Varredura lateral de ponta a ponta, com o plano de foco parado.

    É a mesma máquina do `combinado` — a abertura varre em passos finos e a soma
    ponderada é o que produz o desfoque —, só que o foco não caminha junto. Uma
    vista isolada tem tudo nítido; é somar várias que dá profundidade de campo,
    então varrer vista a vista renderia um movimento em degraus e sem desfoque.

    O plano de foco sai da âncora, e isso resolve duas coisas de uma vez: no
    refoco, o que está no plano focado é exatamente o que *não* se desloca entre
    as vistas. Travar o foco na âncora, portanto, também é o que a mantém parada
    — não é preciso alinhar nada depois.

    O valor vem da disparidade medida (`inclinacao_ancora`), não de procurar o
    plano mais nítido: nitidez é a métrica que já enganou este projeto três vezes.

    Esta é a saída de *visualização*, para a interface. O GIF degrada bastante o
    que recebe (medido: 16x mais ruído que o PNG de origem), então para material
    que vai virar vídeo use `--video`, que grava sem perdas.
    """
    saida = quadros_lateral(vistas, N, box, quadros_n, sigma, ordem=1)
    ciclo = saida + saida[-2:0:-1]
    salvar_gif(ciclo, dst / 'lateral.gif', ms)


def quadros_orbital_suave(vistas, N, box, passos, sigma=0.9):
    """Órbita com pontos de vista sintetizados, para vídeo.

    A órbita do GIF escolhe, a cada ângulo, a vista real mais próxima — e num
    grid 7x7 de raio 3 existem só 18 posições distintas. Pedir 96 quadros dali
    repetiria cada uma cinco vezes: mais quadros, mesmo tranco.

    Aqui o centro da abertura percorre o círculo em posições fracionárias e a
    soma ponderada sintetiza o ponto de vista intermediário. O sigma é menor que
    o da lateral (0,9 contra 1,6) porque aqui ele serve para interpolar, não
    para desfocar — quanto mais estreito, mais a órbita preserva a nitidez da
    versão em vistas isoladas.
    """
    C = (N - 1) / 2
    incl_v, incl_h = inclinacao_ancora(vistas, N, box)
    s = incl_h
    print(f'  foco travado em s={s:+.2f}, o plano da âncora')

    ii = np.array([k[0] for k in vistas])
    jj = np.array([k[1] for k in vistas])
    chaves = list(vistas)
    raio = C
    margem = int(np.ceil(abs(s) * C * FATOR_VERT)) + 2

    deslocadas = [ndshift(vistas[(i, j)],
                          ((i - C) * s * FATOR_VERT, (j - C) * s, 0),
                          order=3, mode='nearest')
                  for (i, j) in chaves]

    saida = []
    for n in range(passos):
        ang = 2 * np.pi * n / passos          # começa embaixo, sentido horário
        ic = C + raio * np.cos(ang)
        jc = C - raio * np.sin(ang)
        w = np.exp(-(((jj - jc) ** 2 + (ii - ic) ** 2) / (2 * sigma ** 2)))
        w /= w.sum()
        acc = np.zeros_like(deslocadas[0])
        for d, peso in zip(deslocadas, w):
            acc += peso * d
        saida.append(para_imagem(acc, margem))
    return saida


def quadros_foco(vistas, N, dst, passos, faixa=None):
    """Varredura de foco: o plano viaja, o ponto de vista fica parado.

    Os 17 planos que o `campo_luz.py --refoco` grava dariam 0,7 s a 24 fps.
    Aqui o número de passos é livre, e a faixa sai do mapa de profundidade
    quando existe — fixá-la num valor arbitrário desperdiça metade do
    movimento.

    Ao contrário da lateral, aqui `s` muda a cada quadro, então não há
    deslocamento a reaproveitar: são passos x 49 interpolações. Por isso ordem 1
    e não 3 — a diferença medida entre as duas é de 0,64 nível em 255, e ordem 3
    aqui custaria minutos em vez de segundos.
    """
    faixa = faixa or faixa_de_foco(dst)
    C = (N - 1) / 2
    chaves = list(vistas)
    margem = int(np.ceil(abs(max(faixa, key=abs)) * C * FATOR_VERT)) + 2

    saida = []
    for n in range(passos):
        t = n / (passos - 1)
        s = faixa[0] + (faixa[1] - faixa[0]) * t
        acc = np.zeros_like(vistas[chaves[0]])
        for (i, j) in chaves:
            acc += ndshift(vistas[(i, j)],
                           ((i - C) * s * FATOR_VERT, (j - C) * s, 0),
                           order=1, mode='nearest')
        saida.append(para_imagem(acc / len(chaves), margem))
    return saida


def quadros_combinado(vistas, N, dst, passos, sigma=1.6, faixa=None):
    """Paralaxe lateral e varredura de foco no mesmo movimento."""
    faixa = faixa or faixa_de_foco(dst)
    C = (N - 1) / 2
    ii = np.array([k[0] for k in vistas])
    jj = np.array([k[1] for k in vistas])
    chaves = list(vistas)
    margem = int(np.ceil(abs(max(faixa, key=abs)) * C * FATOR_VERT)) + 2

    saida = []
    for n in range(passos):
        t = n / (passos - 1)
        jc = 1 + (N - 3) * t
        s = faixa[0] + (faixa[1] - faixa[0]) * t
        w = np.exp(-(((jj - jc) ** 2 + (ii - C) ** 2) / (2 * sigma ** 2)))
        w /= w.sum()
        acc = np.zeros_like(vistas[chaves[0]])
        for (i, j), peso in zip(chaves, w):
            acc += peso * ndshift(vistas[(i, j)],
                                  ((i - C) * s * FATOR_VERT, (j - C) * s, 0),
                                  order=1, mode='nearest')
        saida.append(para_imagem(acc, margem))
    return saida


def escrever_video(quadros, dst, nome, fps=24, codec='h264', com_mov=False):
    """Sequência PNG (o mestre) mais um vídeo que abre no navegador.

    A sequência PNG é o mestre de verdade: zero perda, aceita por todo editor e
    por todo upscaler. O arquivo de vídeo é para *ver* — H.264 em MP4, que o
    Chrome toca nativamente.

    Não dá para ter as duas coisas num arquivo só: H.264 sem perdas existe, mas
    exige o perfil 4:4:4, que o Chrome não decodifica. Então o vídeo é
    comprimido de propósito e o PNG fica sendo a fonte para o upscaler.
    """
    pasta = dst / f'{nome}_quadros'
    pasta.mkdir(exist_ok=True)
    for antigo in pasta.glob('*.png'):
        antigo.unlink()
    for n, q in enumerate(quadros):
        q.save(pasta / f'{n:04d}.png')
    larg, alt = quadros[0].size
    print(f'  -> {pasta}/  ({len(quadros)} quadros PNG, {larg}x{alt}) — o mestre sem perdas')

    if shutil.which('ffmpeg') is None:
        print('  ffmpeg não encontrado: fica só a sequência PNG. Para o vídeo: '
              'brew install ffmpeg')
        return

    # H.264 em 4:2:0 exige lados pares; corto até um pixel em vez de preencher,
    # porque uma faixa preta é mais visível que a falta de uma coluna
    escala = 'crop=trunc(iw/2)*2:trunc(ih/2)*2'
    perfis = {
        'h264': (['-c:v', 'libx264', '-crf', '14', '-preset', 'slow',
                  '-pix_fmt', 'yuv420p', '-movflags', '+faststart'], '.mp4'),
        'hevc': (['-c:v', 'libx265', '-crf', '18', '-preset', 'slow',
                  '-pix_fmt', 'yuv420p', '-tag:v', 'hvc1'], '.mp4'),
    }
    if codec not in perfis:
        print(f'  codec desconhecido: {codec}')
        return
    args, ext = perfis[codec]

    alvo = dst / f'{nome}{ext}'
    cmd = ['ffmpeg', '-y', '-loglevel', 'error',
           '-framerate', str(fps), '-i', str(pasta / '%04d.png'),
           '-vf', escala, *args, str(alvo)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        print(f'  ffmpeg falhou: {p.stderr.strip()[:200]}')
    else:
        mb = alvo.stat().st_size / 1e6
        print(f'  -> {alvo}  ({fps} fps, {len(quadros)/fps:.1f} s, {mb:.1f} MB, {codec})')

    if com_mov:
        mov = dst / f'{nome}.mov'
        cmd = ['ffmpeg', '-y', '-loglevel', 'error',
               '-framerate', str(fps), '-i', str(pasta / '%04d.png'),
               '-c:v', 'qtrle', '-pix_fmt', 'rgb24', str(mov)]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode == 0:
            print(f'  -> {mov}  (QuickTime RLE, sem perdas, {mov.stat().st_size/1e6:.1f} MB)')
        else:
            print(f'  ffmpeg (mov) falhou: {p.stderr.strip()[:200]}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('foto', type=int)
    ap.add_argument('--combinado', action='store_true')
    ap.add_argument('--orbital', action='store_true')
    ap.add_argument('--lateral', action='store_true')
    ap.add_argument('--foco', action='store_true',
                    help='varredura de foco: o plano viaja, a vista fica parada')
    ap.add_argument('--video', action='store_true',
                    help='gera vídeo em vez de GIF, para o modo escolhido')
    ap.add_argument('--passos', type=int, default=96,
                    help='quadros da varredura no modo vídeo (padrão 96)')
    ap.add_argument('--fps', type=int, default=24)
    ap.add_argument('--codec', default='h264', choices=['h264', 'hevc'])
    ap.add_argument('--mov', action='store_true',
                    help='também grava um .mov QuickTime RLE sem perdas')
    ap.add_argument('--ancora', default=None, help='x0,y0,x1,y1 (padrão: centro)')
    ap.add_argument('--ms', type=int, default=None,
                    help=f'ms por quadro (padrão {MS_LATERAL} na lateral, {MS_PADRAO} nas outras)')
    ap.add_argument('--entrada', default='campo')
    args = ap.parse_args()

    dst = BASE / args.entrada / f'foto_{args.foto:03d}'
    vistas = carregar(dst)
    N = max(k[0] for k in vistas) + 1
    h, w = vistas[(0, 0)].shape[:2]
    print(f'{len(vistas)} vistas ({N}x{N}), {h}x{w}')

    if args.ancora:
        box = tuple(int(v) for v in args.ancora.split(','))
    else:
        box = (w // 3, h // 3, 2 * w // 3, 2 * h // 3)
        print(f'sem âncora informada, usando o centro: {box}')

    if not (args.combinado or args.orbital or args.lateral or args.foco):
        args.lateral = args.orbital = True

    def saida(nome, gera_quadros, gera_gif):
        if args.video:
            print(f'{nome} — vídeo ({args.passos} passos a {args.fps} fps):')
            escrever_video(gera_quadros(), dst, nome, args.fps, args.codec, args.mov)
        else:
            print(f'{nome}:')
            gera_gif()

    if args.lateral:
        saida('lateral',
              lambda: quadros_lateral(vistas, N, box, args.passos, ordem=3),
              lambda: lateral(vistas, N, dst, args.ms or MS_LATERAL, box))
    if args.orbital:
        saida('orbital',
              lambda: quadros_orbital_suave(vistas, N, box, args.passos),
              lambda: orbital(vistas, N, dst, args.ms or MS_PADRAO, box))
    if args.foco:
        saida('foco',
              lambda: quadros_foco(vistas, N, dst, args.passos),
              lambda: salvar_gif(quadros_foco(vistas, N, dst, 24),
                                 dst / 'foco.gif', args.ms or MS_PADRAO))
    if args.combinado:
        saida('combinado',
              lambda: quadros_combinado(vistas, N, dst, args.passos),
              lambda: combinado(vistas, N, dst, args.ms or MS_PADRAO))
    return 0


if __name__ == '__main__':
    sys.exit(main())
