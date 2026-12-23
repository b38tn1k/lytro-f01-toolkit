#!/usr/bin/env python3
"""
Mapa de profundidade a partir das sub-aberturas geradas pelo campo_luz.py.

Método: correspondência. Para cada deslocamento `s`, as vistas são alinhadas
proporcionalmente à sua posição na abertura e comparadas pixel a pixel. No `s`
que corresponde à profundidade real daquele ponto, todas as vistas enxergam a
mesma coisa e a variância entre elas despenca.

Duas escolhas que importam:

O deslocamento é feito por Fourier, não por interpolação. Interpolar suaviza a
imagem, e a suavização reduz a variância — o que enviesa a medida a favor de
deslocamentos não-nulos. Com interpolação linear a curva ficava com uma cova
espúria perto de s=0; com Fourier o deslocamento é exato e o viés some.

A limpeza é só um filtro de mediana. Tentei algo mais elaborado — mascarar os
pixels sem textura e preencher por difusão guiada pela cor — e o resultado
piorou pela metade: a máscara descartava pixels bons e a difusão os substituía
por valores do fundo. Ver o comentário no meio do código.

Uso: profundidade.py <numero-da-foto> [--passo 0.05] [--alcance 1.5] [--mediana 15]
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import (distance_transform_edt, fourier_shift,
                           gaussian_filter, median_filter, sobel, uniform_filter)

# A raiz do projeto, um nível acima de codigo/: é lá que ficam fotos/,
# calib/, campo/ e jpg/. O código mora aqui dentro; os dados, não.
BASE = Path(__file__).resolve().parent.parent
PASSO_H, PASSO_V = 9.98, 8.65
FATOR_VERT = PASSO_H / PASSO_V


def filtro_guiado(alvo, guia, raio=8, eps=1e-3):
    """Suaviza `alvo` seguindo as bordas de `guia` (filtro guiado clássico).

    Um borrão comum arredondaria as bordas de profundidade junto com o ruído.
    Aqui a suavização é forte dentro de regiões uniformes da imagem e fraca onde
    a imagem tem borda — que é justamente onde a profundidade costuma saltar.
    """
    m = lambda a: uniform_filter(a, raio)
    mg, ma = m(guia), m(alvo)
    cov = m(guia * alvo) - mg * ma
    var = m(guia * guia) - mg * mg
    a = cov / (var + eps)
    b = ma - a * mg
    return m(a) * guia + m(b)


def carregar(pasta):
    vistas, cor = {}, {}
    for f in sorted((pasta / 'vistas').glob('*.png')):
        i, j = (int(v) for v in f.stem.split('_'))
        im = np.asarray(Image.open(f).convert('RGB'), np.float32) / 255
        cor[(i, j)] = im
        vistas[(i, j)] = np.fft.fftn(im.mean(axis=2))
    if not vistas:
        raise SystemExit(f'No views in {pasta}/vistas — extract the light field first')
    return vistas, cor


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('foto', type=int)
    ap.add_argument('--passo', type=float, default=0.05)
    ap.add_argument('--alcance', type=float, default=1.5)
    ap.add_argument('--entrada', default='campo')
    ap.add_argument('--mediana', type=int, default=25,
                    help='tamanho do filtro de mediana que limpa os salpicos')
    args = ap.parse_args()

    pasta = BASE / args.entrada / f'foto_{args.foto:03d}'
    fft, cor = carregar(pasta)
    N = max(k[0] for k in fft) + 1
    C = (N - 1) / 2
    forma = cor[(0, 0)].shape[:2]
    print(f'{len(fft)} views ({N}x{N}), {forma[0]}x{forma[1]}')

    esses = np.arange(-args.alcance, args.alcance + args.passo / 2, args.passo)
    custos = np.empty((len(esses),) + forma, np.float32)

    for k, s in enumerate(esses):
        soma = soma2 = None
        for (i, j), V in fft.items():
            d = np.real(np.fft.ifftn(fourier_shift(V, ((i - C) * s * FATOR_VERT,
                                                       (j - C) * s))))
            soma = d if soma is None else soma + d
            soma2 = d * d if soma2 is None else soma2 + d * d
        n = len(fft)
        var = np.maximum(soma2 / n - (soma / n) ** 2, 0)
        custos[k] = gaussian_filter(var, 1.2)
    print('Matching costs calculated')

    melhor = custos.argmin(axis=0)

    # refino sub-pixel: parábola pelos três pontos ao redor do mínimo
    k = np.clip(melhor, 1, len(esses) - 2)
    y0 = np.take_along_axis(custos, (k - 1)[None], 0)[0]
    y1 = np.take_along_axis(custos, k[None], 0)[0]
    y2 = np.take_along_axis(custos, (k + 1)[None], 0)[0]
    den = y0 - 2 * y1 + y2
    delta = np.clip(np.where(np.abs(den) > 1e-12, 0.5 * (y0 - y2) / np.where(den == 0, 1, den), 0), -1, 1)
    s_mapa = esses[k] + delta * args.passo

    # confiança combina três coisas
    central = cor[(N // 2, N // 2)].mean(axis=2)
    textura = gaussian_filter(np.hypot(sobel(central, 0), sobel(central, 1)), 2.0)
    destaque = np.clip(1 - y1 / np.maximum(np.median(custos, axis=0), 1e-9), 0, 1)
    # mínimo na borda da faixa não é mínimo, é extrapolação
    dentro = (melhor > 0) & (melhor < len(esses) - 1)
    conf = destaque * np.clip(textura / (np.percentile(textura, 90) + 1e-9), 0, 1) * dentro

    # Mediana sobre o valor medido, e só isso.
    #
    # Aqui houve uma lição. A primeira versão mascarava os pixels de baixa
    # confiança e preenchia o vazio por difusão anisotrópica guiada pela cor.
    # Parecia mais correto — superfície lisa não tem profundidade medível, o
    # valor deveria vir de fora. Mas destruía o resultado: o interior do dedo
    # saía em +0,31 quando a medição crua já dava +0,75 (o real é ~+0,92).
    # A máscara descartava justamente os pixels bons, e a difusão os substituía
    # por valores vindos do fundo.
    #
    # A mediana simples preserva o sinal e ainda limpa melhor: separação
    # dedo/fundo de 1,05 contra 0,62 do pipeline elaborado. A confiança continua
    # sendo gravada, mas como diagnóstico — não filtra mais nada.
    preenchido = median_filter(s_mapa.astype(np.float64), size=args.mediana)
    preenchido = filtro_guiado(preenchido, central.astype(np.float64), raio=4, eps=1e-4)

    def salvar(nome, a, cor_mapa=False):
        lo, hi = np.percentile(a, [2, 98])
        n = np.clip((a - lo) / max(hi - lo, 1e-9), 0, 1)
        if cor_mapa:                       # perto = quente, longe = frio
            rgb = np.stack([np.clip(2.0 * n - 0.5, 0, 1),
                            np.clip(1.3 - 2.2 * np.abs(n - 0.5), 0, 1),
                            np.clip(1.5 - 2.0 * n, 0, 1)], -1)
            Image.fromarray((rgb * 255).astype(np.uint8)).save(pasta / nome)
        else:
            Image.fromarray((n * 255).astype(np.uint8)).save(pasta / nome)

    salvar('profundidade.png', preenchido)
    salvar('profundidade_cor.png', preenchido, cor_mapa=True)
    salvar('confianca.png', conf)
    np.save(pasta / 'profundidade.npy', preenchido)

    print(f'Focus range: {np.percentile(preenchido,2):+.3f} to {np.percentile(preenchido,98):+.3f}')
    print(f'Reliable pixels: {(conf > 0.05).mean()*100:.0f}%')
    print(f'-> {pasta}/profundidade_cor.png')
    return 0


if __name__ == '__main__':
    sys.exit(main())
