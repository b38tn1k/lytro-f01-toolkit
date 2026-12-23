#!/usr/bin/env python3
"""
Extrai o campo de luz da Lytro direto do sensor, com calibração própria.

Por que não usar o PlenoptiCam para isto: os centros de microlente que ele
calcula erram 3,76 px em média (medido na foto 40), e a microlente tem só 10 px
de diâmetro. A amostragem cai fora do centro, muitas vezes já dentro da
microlente vizinha, e a informação angular se perde logo na primeira etapa.
Aqui os centros são detectados da imagem branca por máximos locais com refino
sub-pixel — o que leva o contraste do perfil da abertura de 1,83 para 2,67, com
o pico centrado em (0,0) em vez de deslocado.

Uso: campo_luz.py <numero-da-foto> [--refoco] [--paralaxe]
Ex.: campo_luz.py 40 --refoco --paralaxe
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import tifffile
from PIL import Image
from scipy.ndimage import (gaussian_filter, map_coordinates, maximum_filter,
                           shift as ndshift)

# A raiz do projeto, um nível acima de codigo/: é lá que ficam fotos/,
# calib/, campo/ e jpg/. O código mora aqui dentro; os dados, não.
BASE = Path(__file__).resolve().parent.parent
W = H = 3280
PRETO, BRANCO = 168, 4095
# Deslocamento angular máximo, em px, dentro da microlente.
#
# NÃO AUMENTE PARA 5. O passo entre microlentes é ~10 px, então ±5 cai na
# fronteira com a vizinha: a vista em du=-5 vira a de du=+5 deslocada de uma
# coluna, e toda a informação angular se perde por aliasing. Medido na foto 40,
# disparidade entre as vistas extremas:
#
#   ±3  ->  dedo +5,50 px, livros -2,50 px   (8,0 px de separação)
#   ±5  ->  dedo +1,00 px, livros +1,00 px   (zero — vistas idênticas, corr 0,998)
#
# O contraste de nitidez do refoco *sobe* com ±5, o que me fez adotá-lo por
# engano. Ele sobe porque somar vistas quase idênticas preserva nitidez, não
# porque o refoco melhorou. Valide sempre por disparidade, não por nitidez.
ABERTURA = 3
PASSO_H, PASSO_V = 9.98, 8.65      # espaçamento das microlentes, em px de sensor
FATOR_VERT = PASSO_H / PASSO_V     # 1,154 — confirmado por varredura empírica


# ---------------------------------------------------------------- leitura ---

def unpack12(dados):
    """Desempacota 12 bits big endian: 2 pixels a cada 3 bytes."""
    b = np.frombuffer(dados[:W * H * 3 // 2], dtype=np.uint8).astype(np.uint16)
    out = np.empty(W * H, np.uint16)
    out[0::2] = (b[0::3] << 4) | (b[1::3] >> 4)
    out[1::2] = ((b[1::3] & 0x0F) << 8) | b[2::3]
    return out.reshape(H, W).astype(np.float32)


def normalizar(raw):
    return np.clip((raw - PRETO) / (BRANCO - PRETO), 0, 1)


def planos_bayer(img):
    """Os 4 planos do mosaico BGGR, com o deslocamento de cada um."""
    return [(img[0::2, 0::2], 0, 0, 'b'), (img[0::2, 1::2], 0, 1, 'gb'),
            (img[1::2, 0::2], 1, 0, 'gr'), (img[1::2, 1::2], 1, 1, 'r')]


def ler_meta(txt):
    """Alguns .TXT têm preenchimento depois do JSON; lê só o primeiro objeto."""
    t = Path(txt).read_text(errors='replace')
    return json.JSONDecoder().raw_decode(t[t.index('{'):])[0]


def revelacao(txt):
    img = ler_meta(txt)['master']['picture']['frameArray'][0]['frame']['metadata']['image']
    return (img['color']['whiteBalanceGain'],
            np.array(img['color']['ccmRgbToSrgbArray']).reshape(3, 3),
            img['color']['gamma'])


def lente(txt):
    d = ler_meta(txt)['master']['picture']['frameArray'][0]['frame']['metadata']['devices']['lens']
    return d['zoomStep'], d['focusStep']


# ------------------------------------------------------------ calibração ---

def escolher_calibracao(txt_foto):
    """MOD com zoom/foco mais próximos. MOD_0000/0001 são quadros escuros."""
    zoom, foco = lente(txt_foto)
    melhor, dist = None, None
    for t in sorted((BASE / 'calib').glob('MOD_*.TXT')):
        if t.stem in ('MOD_0000', 'MOD_0001'):
            continue
        z, f = lente(t)
        d = ((z - zoom) / 100) ** 2 + ((f - foco) / 400) ** 2
        if dist is None or d < dist:
            melhor, dist = t.with_suffix('.RAW'), d
    return melhor


def detectar_centros(mod_raw):
    """Máximos locais na imagem branca, refinados por centroide ponderado."""
    cache = BASE / 'calib' / f'centros_{mod_raw.stem}.npy'
    if cache.exists():
        return np.load(cache)

    w = normalizar(unpack12(mod_raw.read_bytes()))
    s = gaussian_filter(w, 1.2)
    picos = np.argwhere((s == maximum_filter(s, size=7)) & (s > 0.25 * s.max()))

    K = 3
    yy, xx = np.mgrid[-K:K + 1, -K:K + 1]
    dentro = ((picos[:, 0] >= K) & (picos[:, 1] >= K) &
              (picos[:, 0] < H - K) & (picos[:, 1] < W - K))
    cy, cx = [], []
    for py, px in picos[dentro]:
        win = s[py - K:py + K + 1, px - K:px + K + 1]
        win = np.clip(win - win.min(), 0, None)
        t = win.sum()
        if t > 0:
            cy.append(py + (win * yy).sum() / t)
            cx.append(px + (win * xx).sum() / t)
    centros = np.stack([np.array(cy), np.array(cx)], 1)
    np.save(cache, centros)
    return centros


def indexar(centros):
    """Índices de linha/coluna resolvendo o reticulado hexagonal pela inversa.

    A grade é cisalhada: o y varia ~8,5 px ao longo de uma linha, quase um passo
    vertical inteiro. Agrupar por y erra as linhas na borda direita — por isso o
    ajuste é feito nas duas dimensões de uma vez.
    """
    cy, cx = centros[:, 0], centros[:, 1]
    i0 = np.argmin(cy + cx)
    y0, x0 = cy[i0], cx[i0]

    def vizinho(dy, dx, tol=3.0):
        d = np.hypot(cy - (y0 + dy), cx - (x0 + dx))
        k = d.argmin()
        return (cy[k] - y0, cx[k] - x0) if d[k] < tol else (dy, dx)

    v_col, v_lin = vizinho(0, 9.98), vizinho(8.65, -4.99)
    M = np.array([[v_lin[0], v_col[0]], [v_lin[1], v_col[1]]])
    rc = np.linalg.solve(M, np.stack([cy - y0, cx - x0]))
    r, c = np.round(rc[0]).astype(int), np.round(rc[1]).astype(int)

    # refina por mínimos quadrados e recalcula
    A = np.stack([r, c, np.ones(len(r))], 1).astype(float)
    ky = np.linalg.lstsq(A, cy, rcond=None)[0]
    kx = np.linalg.lstsq(A, cx, rcond=None)[0]
    M2 = np.array([[ky[0], ky[1]], [kx[0], kx[1]]])
    rc = np.linalg.solve(M2, np.stack([cy - ky[2], cx - kx[2]]))
    r, c = np.round(rc[0]).astype(int), np.round(rc[1]).astype(int)
    resid = np.hypot(rc[0] - r, rc[1] - c)

    # desenviesa: 2 passos de linha equivalem a 1 coluna na grade hexagonal
    c = c - r // 2
    r, c = r - r.min(), c - c.min()

    # apara as bordas: as linhas e colunas extremas ficam com poucas microlentes
    # (a última linha da foto 38 tinha 39 de 333) e entram na imagem como faixa
    # escura, com salto de brilho 20x maior que o normal entre linhas vizinhas
    manter = np.ones(len(r), bool)
    for idx, lim in ((r, 0.8), (c, 0.8)):
        cont = np.bincount(idx)
        bons = np.where(cont >= lim * np.median(cont[cont > 0]))[0]
        manter &= (idx >= bons.min()) & (idx <= bons.max())
    r, c, resid = r[manter], c[manter], resid[manter]
    r, c = r - r.min(), c - c.min()
    return r, c, resid, manter


# ------------------------------------------------------------- extração ---

def montar(valores, r, c, resid, forma):
    """Coloca um valor por microlente na grade, resolvendo colisões e buracos."""
    R, C = forma
    img = np.full((R, C), np.nan, np.float32)
    # em colisão fica a microlente que melhor encaixa no reticulado
    ordem = np.argsort(-resid)
    img[r[ordem], c[ordem]] = valores[ordem]
    # buracos: média dos vizinhos válidos
    faltando = np.isnan(img)
    if faltando.any():
        preenchido = img.copy()
        preenchido[faltando] = 0
        peso = (~faltando).astype(np.float32)
        k = np.ones((3, 3), np.float32)
        from scipy.signal import convolve2d
        soma = convolve2d(preenchido, k, mode='same')
        n = convolve2d(peso, k, mode='same')
        img[faltando] = np.where(n[faltando] > 0, soma[faltando] / np.maximum(n[faltando], 1), 0)
    return img


def sub_abertura(planos, centros, r, c, resid, forma, du, dv, wb, ccm, gama,
                 planos_brancos=None, piso=0.05):
    """Amostra cada microlente no deslocamento angular (du,dv) do seu centro.

    Com `planos_brancos`, divide pela imagem branca amostrada nas mesmas
    posições — campo plano de verdade, que corrige de uma vez a vinheta da
    microlente (as bordas da abertura chegam a 63% do centro), a vinheta da
    lente principal e a variação de sensibilidade entre microlentes.
    """
    Y, X = centros[:, 0] + dv, centros[:, 1] + du
    canais = {}
    for k, (plano, oy, ox, nome) in enumerate(planos):
        v = map_coordinates(plano, [(Y - oy) / 2, (X - ox) / 2], order=1, mode='nearest')
        if planos_brancos is not None:
            b = map_coordinates(planos_brancos[k][0], [(Y - oy) / 2, (X - ox) / 2],
                                order=1, mode='nearest')
            # o piso evita estourar onde a branca é escura demais para informar
            v = v / np.maximum(b, piso)
        canais[nome] = montar(v * wb[nome], r, c, resid, forma)

    rgb = np.stack([canais['r'], (canais['gr'] + canais['gb']) / 2, canais['b']], -1)
    rgb = np.clip(np.clip(rgb, 0, 1) @ ccm.T, 0, 1) ** gama
    # linhas ímpares ficam meio passo deslocadas na grade hexagonal
    rgb[1::2] = ndshift(rgb[1::2], (0, 0.5, 0), order=1, mode='nearest')
    return rgb


# ------------------------------------------------------------------ main ---

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('foto', type=int)
    ap.add_argument('--refoco', action='store_true')
    ap.add_argument('--paralaxe', action='store_true')
    ap.add_argument('--ancora', default=None, help='x0,y0,x1,y1 para a paralaxe')
    ap.add_argument('--abertura', type=int, default=ABERTURA,
                    help='deslocamento angular máximo em px (padrão 3; o disco vai até ~5)')
    ap.add_argument('--saida', default='campo', help='pasta de saída')
    ap.add_argument('--sem-flat', action='store_true',
                    help='desliga a correção por campo plano (para comparar)')
    args = ap.parse_args()

    raws = sorted((BASE / 'fotos').glob(f'foto_{args.foto:03d}_*.RAW'))
    if not raws:
        print(f'Photo {args.foto} not found')
        return 1
    raw_path = raws[0]
    txt = raw_path.with_suffix('.TXT')

    mod = escolher_calibracao(txt)
    print(f'Photo:      {raw_path.name}')
    print(f'Calibration: {mod.name}')

    centros = detectar_centros(mod)
    r, c, resid, manter = indexar(centros)
    centros = centros[manter]
    forma = (r.max() + 1, c.max() + 1)
    print(f'Microlenses: {len(centros)}  ->  grid {forma[0]}x{forma[1]}')

    wb, ccm, gama = revelacao(txt)
    planos = planos_bayer(normalizar(unpack12(raw_path.read_bytes())))

    planos_brancos = None
    if not args.sem_flat:
        branco = normalizar(unpack12(mod.read_bytes()))
        branco = branco / np.median(branco[branco > 0.05])   # correção fica ~1 na média
        planos_brancos = planos_bayer(branco)
        print('Flat-field correction enabled')

    dst = BASE / args.saida / f'foto_{args.foto:03d}'
    (dst / 'vistas').mkdir(parents=True, exist_ok=True)

    offs = np.arange(-args.abertura, args.abertura + 1)
    print(f'Extracting {len(offs)**2} views...')
    vistas = {}
    for i, dv in enumerate(offs):
        for j, du in enumerate(offs):
            v = sub_abertura(planos, centros, r, c, resid, forma, du, dv, wb, ccm,
                             gama, planos_brancos)
            vistas[(i, j)] = v
            Image.fromarray((v * 255).astype(np.uint8)).save(dst / 'vistas' / f'{i:02d}_{j:02d}.png')
    print(f'Views in {dst}/vistas')

    N = len(offs)
    Cc = (N - 1) / 2

    if args.refoco:
        pasta = dst / 'refoco'
        pasta.mkdir(exist_ok=True)
        quadros = []
        for s in np.arange(-0.8, 0.81, 0.1):
            acc = np.zeros_like(vistas[(0, 0)])
            for (i, j), v in vistas.items():
                # o fator vertical vem da geometria: uma coluna de saída vale
                # 9,98 px de sensor e uma linha vale 8,65, então o mesmo
                # deslocamento angular rende mais disparidade na vertical
                acc += ndshift(v, ((i - Cc) * s * FATOR_VERT, (j - Cc) * s, 0),
                               order=3, mode='nearest')
            im = Image.fromarray((np.clip(acc / len(vistas), 0, 1) * 255).astype(np.uint8))
            im.save(pasta / f'refoco_{s:+.1f}.png')
            quadros.append(im)
            print(f'  Focus {s:+.1f}')
        ciclo = quadros + quadros[-2:0:-1]
        ciclo[0].save(dst / 'refoco.gif', save_all=True, append_images=ciclo[1:],
                      duration=130, loop=0)
        print(f'-> {dst}/refoco.gif')

    if args.paralaxe:
        linha = [vistas[(int(Cc), j)] for j in range(N)]
        if args.ancora:
            x0, y0, x1, y1 = (int(v) for v in args.ancora.split(','))
        else:
            hh, ww = linha[0].shape[:2]
            x0, y0, x1, y1 = ww // 3, hh // 3, 2 * ww // 3, 2 * hh // 3
        ref = linha[int(Cc)][y0:y1, x0:x1].mean(axis=2)
        ref = ref - ref.mean()
        alinhadas, desl = [], []
        for v in linha:
            g = v.mean(axis=2)
            melhor = (0.0, -1.0)
            for d in np.arange(-25, 25.01, 0.25):
                B = ndshift(g, (0, d), order=1, mode='nearest')[y0:y1, x0:x1]
                B = B - B.mean()
                cc = float((ref * B).sum() / np.sqrt((ref ** 2).sum() * (B ** 2).sum() + 1e-9))
                if cc > melhor[1]:
                    melhor = (float(d), cc)
            desl.append(melhor[0])
            alinhadas.append(ndshift(v, (0, melhor[0], 0), order=1, mode='nearest'))
        m = int(np.ceil(max(abs(min(desl)), abs(max(desl))))) + 1
        quadros = [Image.fromarray((np.clip(a[:, m:-m], 0, 1) * 255).astype(np.uint8))
                   for a in alinhadas]
        ciclo = quadros + quadros[-2:0:-1]
        ciclo[0].save(dst / 'paralaxe.gif', save_all=True, append_images=ciclo[1:],
                      duration=110, loop=0)
        print(f'-> {dst}/paralaxe.gif  (anchor displacement: {max(desl)-min(desl):.2f} px)')

    return 0


if __name__ == '__main__':
    sys.exit(main())
