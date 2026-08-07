#!/usr/bin/env python3
"""
Gera a pilha de refoco com passos sub-pixel, a partir das 49 vistas.

O refocador do PlenoptiCam trabalha em passos de 1 pixel por vista, mas a faixa
útil desta câmera inteira cabe em menos de meio pixel — então ele pula por cima
dela e só produz borrão. Aqui deslocamos cada vista por uma fração de pixel e
somamos, que é a mesma operação, só que na escala certa.

Uso: refoco_fino.py <pasta-lf> [passo] [alcance]
Ex.: refoco_fino.py lightfield/foto_043/lf
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import shift as ndshift

N = 7
C = (N - 1) / 2


def carregar_vistas(base):
    vistas = {}
    for i in range(N):
        for j in range(N):
            f = base / "viewpoints_7px" / f"{i:02d}_{j:02d}.png"
            vistas[(i, j)] = np.asarray(Image.open(f).convert("RGB"), dtype=np.float32)
    return vistas


def refocar(vistas, s, fator_vertical=0.0):
    """Desloca cada vista proporcionalmente à sua posição e soma.

    Só o eixo horizontal por padrão. A grade de microlentes é hexagonal (passo
    8,0 px na vertical contra 9,3 na horizontal), e ao reamostrá-la para uma
    grade quadrada de vistas o eixo vertical quase não carrega disparidade —
    medido nas árvores da foto 43: +2,25 px na horizontal contra +0,25 na
    vertical. Deslocar os dois por igual anula o refoco em vez de produzi-lo.
    """
    acc = np.zeros_like(vistas[(0, 0)])
    for (i, j), v in vistas.items():
        acc += ndshift(v, ((i - C) * s * fator_vertical, (j - C) * s, 0),
                       order=3, mode="nearest")
    return np.clip(acc / len(vistas), 0, 255).astype(np.uint8)


def main():
    base = Path(sys.argv[1])
    passo = float(sys.argv[2]) if len(sys.argv) > 2 else 0.125
    alcance = float(sys.argv[3]) if len(sys.argv) > 3 else 0.75

    dst = base / "refoco_fino"
    dst.mkdir(exist_ok=True)

    vistas = carregar_vistas(base)
    passos = np.arange(-alcance, alcance + passo / 2, passo)

    quadros = []
    for s in passos:
        img = Image.fromarray(refocar(vistas, float(s)))
        nome = f"{s:+.3f}".replace(".", "p")
        img.save(dst / f"refoco_{nome}.png")
        quadros.append(img)
        print(f"  {s:+.3f} px/vista")

    # animação de ida e volta, para o efeito ficar contínuo
    ciclo = quadros + quadros[-2:0:-1]
    ciclo[0].save(dst / "refoco_animacao.gif", save_all=True,
                  append_images=ciclo[1:], duration=140, loop=0)

    print(f"\n{len(quadros)} planos + animação em {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
