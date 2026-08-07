#!/usr/bin/env python3
"""
Gera um GIF de paralaxe: a lente varre da esquerda para a direita e volta,
com o foco fixo (cada vista já tem tudo em foco — não há refoco envolvido).

O truque para o efeito ficar evidente é ancorar: alinhamos todas as vistas por
uma região escolhida, que fica cravada no lugar enquanto o resto da cena varre.
Sem isso, a imagem inteira desliza junto e a paralaxe quase não aparece.

Uso: paralaxe.py <pasta-lf> [x0,y0,x1,y1] [ms-por-quadro]
Ex.: paralaxe.py lightfield/foto_039/lf 40,150,200,340
     (sem a âncora, usa o centro da imagem)
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import shift as ndshift

LINHA = 3          # linha central da grade 7x7 = varredura puramente horizontal
COLUNAS = range(7)


def carregar(base, j):
    f = base / "viewpoints_7px" / f"{LINHA:02d}_{j:02d}.png"
    return np.asarray(Image.open(f).convert("RGB"), dtype=np.float32)


def deslocamento(ref, img, box, busca=25.0):
    """Quanto a região da âncora se moveu, com precisão de 1/4 de pixel."""
    x0, y0, x1, y1 = box
    A = ref[y0:y1, x0:x1].mean(axis=2)
    A = A - A.mean()
    melhor = (0.0, -1.0)
    g = img.mean(axis=2)
    for d in np.arange(-busca, busca + 0.01, 0.25):
        B = ndshift(g, (0, d), order=1, mode="nearest")[y0:y1, x0:x1]
        B = B - B.mean()
        c = float((A * B).sum() / np.sqrt((A ** 2).sum() * (B ** 2).sum() + 1e-9))
        if c > melhor[1]:
            melhor = (float(d), c)
    return melhor


def main():
    base = Path(sys.argv[1])
    if len(sys.argv) > 2 and "," in sys.argv[2]:
        box = tuple(int(v) for v in sys.argv[2].split(","))
    else:
        h, w, _ = carregar(base, 3).shape
        box = (w // 3, h // 3, 2 * w // 3, 2 * h // 3)
        print(f"sem âncora informada, usando o centro: {box}")
    ms = int(sys.argv[3]) if len(sys.argv) > 3 else 110

    vistas = [carregar(base, j) for j in COLUNAS]
    ref = vistas[LINHA]

    print("alinhando pela âncora:")
    alinhadas, deslocs = [], []
    for j, v in zip(COLUNAS, vistas):
        d, c = deslocamento(ref, v, box)
        deslocs.append(d)
        alinhadas.append(ndshift(v, (0, d, 0), order=3, mode="nearest"))
        print(f"  coluna {j}: {d:+5.2f} px (corr {c:.2f})")

    # corta as bordas que ficaram sem dado após o alinhamento
    m = int(np.ceil(max(abs(min(deslocs)), abs(max(deslocs))))) + 1
    quadros = [Image.fromarray(np.clip(a[:, m:-m], 0, 255).astype(np.uint8))
               for a in alinhadas]

    # esquerda -> direita -> esquerda, sem repetir os extremos
    ciclo = quadros + quadros[-2:0:-1]

    saida = base / "paralaxe.gif"
    ciclo[0].save(saida, save_all=True, append_images=ciclo[1:],
                  duration=ms, loop=0)
    print(f"\n{len(ciclo)} quadros -> {saida}")
    print(f"varredura total da âncora: {max(deslocs) - min(deslocs):.2f} px")
    return 0


if __name__ == "__main__":
    sys.exit(main())
