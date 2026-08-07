#!/usr/bin/env python3
"""
Nuvem de pontos 3D a partir do mapa de profundidade.

Sai um `.ply` colorido, que abre em MeshLab, CloudCompare ou Blender, e uma
órbita renderizada da nuvem, para conferir a forma sem sair daqui.

A geometria vem dos metadados da própria foto, não de chute:

    focalLength   6,65 mm     lente principal
    lensPitch     14 µm       passo das microlentes
    pixelPitch    1,4 µm      passo do sensor
    fNumber       1,92

O passo dividido pelo do sensor dá 10 px por microlente, que confere com os
9,98 px medidos empiricamente pelo campo_luz.py — as duas rotas concordam.

**O que os metadados não dão é a distância do plano em foco.** Existe
`focusStep` e `infinityLambda`, mas não o mapeamento entre eles e metros. Esse é
o único parâmetro livre, e ele estica ou comprime a profundidade inteira: veja
`--plano-focal`. A física limita a escolha, e o script verifica isso.

Uso: nuvem.py <foto> [--plano-focal 0.40] [--confianca 0.05] [--orbita]
"""

import argparse
import struct
import subprocess
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

# A raiz do projeto, um nível acima de codigo/: é lá que ficam fotos/,
# calib/, campo/ e jpg/. O código mora aqui dentro; os dados, não.
BASE = Path(__file__).resolve().parent.parent
PASSO_H, PASSO_V = 9.98, 8.65     # microlentes, em px de sensor


def optica(txt):
    """Parâmetros ópticos medidos, direto do metadado da foto."""
    sys.path.insert(0, str(BASE))
    from campo_luz import ler_meta
    d = ler_meta(txt)['master']['picture']['frameArray'][0]['frame']['metadata']['devices']
    return {
        'f': d['lens']['focalLength'],          # m
        'passo_ml': d['mla']['lensPitch'],      # m, horizontal
        'passo_px': d['sensor']['pixelPitch'],  # m
        'fnum': d['lens']['fNumber'],
    }


def geometria(s, op, plano_focal):
    """Disparidade -> distância, e coordenadas de mundo.

    As sub-aberturas formam um arranjo de câmeras: a base entre vistas vizinhas
    é a abertura da lente principal dividida pelo número de pixels que cabem sob
    uma microlente. A disparidade em "pixels espaciais" por passo de vista se
    relaciona com a distância pela expressão de paralaxe:

        s = (base * f / passo_ml) * (1/Z - 1/Z_foco)

    de onde 1/Z = 1/Z_foco + s * passo_ml / (base * f). Como a disparidade é
    medida por passo de vista e o plano em foco é o de disparidade zero, tudo
    fica determinado assim que Z_foco é escolhido.
    """
    D = op['f'] / op['fnum']                       # abertura da lente principal
    px_por_ml = op['passo_ml'] / op['passo_px']    # ~10
    base = D / px_por_ml                           # deslocamento por passo de vista
    k = op['passo_ml'] / (base * op['f'])          # 1/m por unidade de s

    inv_z = 1.0 / plano_focal + k * s
    return inv_z, k, base


def nuvem(foto, plano_focal, conf_min, entrada='campo'):
    dst = BASE / entrada / f'foto_{foto:03d}'
    s = np.load(dst / 'profundidade.npy')
    lado = int(round(len(list((dst / 'vistas').glob('*.png'))) ** 0.5))
    cor = np.asarray(Image.open(dst / 'vistas' / f'{lado//2:02d}_{lado//2:02d}.png')
                     .convert('RGB'), np.uint8)
    conf = np.asarray(Image.open(dst / 'confianca.png').convert('L'), np.float32) / 255

    txt = next((BASE / 'fotos').glob(f'foto_{foto:03d}_*.TXT'))
    op = optica(txt)
    inv_z, k, base = geometria(s, op, plano_focal)

    print(f'base entre vistas vizinhas: {base*1e3:.3f} mm')
    print(f'constante de disparidade:   {k:.3f} 1/m por unidade de s')

    # Um ponto com 1/Z <= 0 estaria além do infinito: sinal de que o plano focal
    # escolhido é longe demais para esta cena. Vale avisar em vez de gerar
    # coordenadas absurdas silenciosamente.
    invalidos = inv_z <= 1e-6
    if invalidos.any():
        limite = 1.0 / (k * max(-s.min(), 1e-9))
        print(f'AVISO: {invalidos.mean()*100:.1f}% dos pontos ficariam além do '
              f'infinito. Para esta cena o plano focal precisa ser menor que '
              f'{limite:.2f} m.')

    Z = np.where(invalidos, np.nan, 1.0 / np.maximum(inv_z, 1e-6))

    # X e Y: cada pixel é uma microlente. O passo vertical é o horizontal vezes
    # sen(60°) — a grade é hexagonal —, o que dá os 8,65 px medidos.
    alt, larg = s.shape
    yy, xx = np.mgrid[0:alt, 0:larg].astype(np.float32)
    passo_v = op['passo_ml'] * (PASSO_V / PASSO_H)
    X = (xx - larg / 2) * op['passo_ml'] * Z / op['f']
    Y = -(yy - alt / 2) * passo_v * Z / op['f']       # y para cima no mundo

    bons = np.isfinite(Z) & (conf > conf_min)
    pts = np.stack([X[bons], Y[bons], Z[bons]], 1).astype(np.float32)
    rgb = cor[bons]

    print(f'{bons.sum()} pontos de {bons.size} '
          f'({bons.mean()*100:.0f}%, confiança > {conf_min})')
    if len(pts):
        print(f'distâncias: {np.percentile(pts[:,2],2)*100:.1f} cm (perto) a '
              f'{np.percentile(pts[:,2],98)*100:.1f} cm (longe)')
        print(f'extensão:   X {np.ptp(pts[:,0])*100:.1f} cm, Y {np.ptp(pts[:,1])*100:.1f} cm')
    return pts, rgb, dst


def salvar_ply(pts, rgb, caminho):
    """PLY binário little-endian, que é o que as ferramentas de fato leem bem."""
    cab = (f'ply\nformat binary_little_endian 1.0\n'
           f'comment gerado por nuvem.py a partir de campo de luz Lytro F01\n'
           f'element vertex {len(pts)}\n'
           f'property float x\nproperty float y\nproperty float z\n'
           f'property uchar red\nproperty uchar green\nproperty uchar blue\n'
           f'end_header\n').encode()
    with open(caminho, 'wb') as f:
        f.write(cab)
        for (x, y, z), (r, g, b) in zip(pts, rgb):
            f.write(struct.pack('<fffBBB', x, y, z, r, g, b))
    print(f'-> {caminho}  ({caminho.stat().st_size/1e6:.1f} MB)')


def render(pts, rgb, larg=640, alt=640, ang=0.0, elev=0.0, dist=None):
    """Projeção em perspectiva com z-buffer. Sem dependência nova.

    Cada ponto vira um quadrado de 2x2 para a nuvem não parecer poeira; o
    z-buffer resolve quem fica na frente.
    """
    centro = pts.mean(axis=0)
    p = pts - centro
    ca, sa = np.cos(ang), np.sin(ang)
    p = np.stack([p[:, 0] * ca + p[:, 2] * sa, p[:, 1],
                  -p[:, 0] * sa + p[:, 2] * ca], 1)
    ce, se = np.cos(elev), np.sin(elev)
    p = np.stack([p[:, 0], p[:, 1] * ce - p[:, 2] * se,
                  p[:, 1] * se + p[:, 2] * ce], 1)

    # A câmera fica atrás da nuvem por uma fração da própria extensão em Z. Usar
    # o raio até o centroide não serve: a cena vai de 13 cm a 2,5 m, então o
    # centroide fica perto e o percentil 98 é puxado pelo fundo, jogando a
    # câmera longe demais e encolhendo tudo.
    profundidade = float(np.percentile(p[:, 2], 98) - np.percentile(p[:, 2], 2))
    dist = dist if dist is not None else profundidade * 0.9 - float(p[:, 2].min())
    z = p[:, 2] + dist
    ok = z > 1e-4
    p, cores, z = p[ok], rgb[ok], z[ok]

    # escala escolhida para a nuvem preencher o quadro, medida na projeção
    au = np.percentile(np.abs(p[:, 0] / z), 98)
    av = np.percentile(np.abs(p[:, 1] / z), 98)
    fpx = 0.46 * min(larg, alt) / max(au, av, 1e-6)
    u = (p[:, 0] / z * fpx + larg / 2).astype(np.int32)
    v = (-p[:, 1] / z * fpx + alt / 2).astype(np.int32)

    img = np.zeros((alt, larg, 3), np.uint8)
    zbuf = np.full((alt, larg), np.inf, np.float32)
    ordem = np.argsort(-z)                    # do fundo para a frente
    u, v, z, cores = u[ordem], v[ordem], z[ordem], cores[ordem]
    for dy in (0, 1):
        for dx in (0, 1):
            uu, vv = u + dx, v + dy
            dentro = (uu >= 0) & (uu < larg) & (vv >= 0) & (vv < alt)
            iu, iv, iz, ic = uu[dentro], vv[dentro], z[dentro], cores[dentro]
            frente = iz < zbuf[iv, iu]
            zbuf[iv[frente], iu[frente]] = iz[frente]
            img[iv[frente], iu[frente]] = ic[frente]
    return Image.fromarray(img)


def orbita(pts, rgb, dst, passos=96, fps=24, elev=0.18):
    pasta = dst / 'nuvem_quadros'
    pasta.mkdir(exist_ok=True)
    for antigo in pasta.glob('*.png'):
        antigo.unlink()
    for n in range(passos):
        ang = 2 * np.pi * n / passos
        render(pts, rgb, ang=ang * 0.35 - 0.17, elev=elev * np.sin(ang)).save(
            pasta / f'{n:04d}.png')
    print(f'-> {pasta}/  ({passos} quadros)')

    if shutil.which('ffmpeg') is None:
        print('   ffmpeg não encontrado: fica a sequência PNG')
        return
    alvo = dst / 'nuvem.mp4'
    p = subprocess.run(['ffmpeg', '-y', '-loglevel', 'error',
                        '-framerate', str(fps), '-i', str(pasta / '%04d.png'),
                        '-c:v', 'libx264', '-crf', '16', '-preset', 'slow',
                        '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
                        str(alvo)], capture_output=True, text=True)
    if p.returncode:
        print(f'   ffmpeg falhou: {p.stderr.strip()[:200]}')
    else:
        print(f'-> {alvo}  ({alvo.stat().st_size/1e6:.1f} MB)')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('foto', type=int)
    ap.add_argument('--plano-focal', type=float, default=0.40,
                    help='distância em metros do plano em foco (o parâmetro '
                         'que os metadados não fornecem; padrão 0,40)')
    ap.add_argument('--confianca', type=float, default=0.05)
    ap.add_argument('--orbita', action='store_true', help='renderiza a nuvem girando')
    ap.add_argument('--passos', type=int, default=96)
    ap.add_argument('--entrada', default='campo')
    args = ap.parse_args()

    pts, rgb, dst = nuvem(args.foto, args.plano_focal, args.confianca, args.entrada)
    if not len(pts):
        print('nenhum ponto sobrou — baixe o limiar de confiança')
        return 1
    salvar_ply(pts, rgb, dst / 'nuvem.ply')
    # Ângulo modesto de propósito. A nuvem é 2,5D — vem de um ponto de vista só,
    # então não há dados atrás dos objetos e de lado ela vira um leque de raios.
    # Uns 10° bastam para a profundidade se ler sem expor o vazio.
    render(pts, rgb, ang=-0.17, elev=0.12).save(dst / 'nuvem.png')
    print(f'-> {dst}/nuvem.png')
    if args.orbita:
        orbita(pts, rgb, dst, args.passos)
    return 0


if __name__ == '__main__':
    sys.exit(main())
