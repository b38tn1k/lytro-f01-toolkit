#!/usr/bin/env python3
"""
Converte os arquivos .RAW da câmera Lytro (1a geração) em imagens visualizáveis.

O .RAW é o despejo bruto do sensor: 3280x3280 pixels, 12 bits empacotados
(big endian), com mosaico de Bayer. Os parâmetros de revelação (nível de preto,
balanço de branco, matriz de cor, gama) vêm do .TXT que acompanha cada foto.
"""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

W = H = 3280


def unpack12(data):
    """Desempacota 12 bits big endian: 2 pixels a cada 3 bytes."""
    b = np.frombuffer(data[: W * H * 3 // 2], dtype=np.uint8).astype(np.uint16)
    b0, b1, b2 = b[0::3], b[1::3], b[2::3]
    p0 = (b0 << 4) | (b1 >> 4)
    p1 = ((b1 & 0x0F) << 8) | b2
    out = np.empty(W * H, dtype=np.uint16)
    out[0::2] = p0
    out[1::2] = p1
    return out.reshape(H, W)


def params(meta_path):
    """Lê os parâmetros de revelação do .TXT.

    Alguns arquivos têm preenchimento depois do JSON, então lemos só o
    primeiro objeto em vez de exigir que o arquivo inteiro seja válido.
    """
    text = Path(meta_path).read_text(errors="replace")
    j, _ = json.JSONDecoder().raw_decode(text[text.index("{"):])
    img = j["master"]["picture"]["frameArray"][0]["frame"]["metadata"]["image"]
    pf = img["rawDetails"]["pixelFormat"]
    color = img["color"]
    return {
        "black": pf["black"],
        "white": pf["white"],
        "wb": color["whiteBalanceGain"],
        "ccm": np.array(color["ccmRgbToSrgbArray"], dtype=np.float64).reshape(3, 3),
        "gamma": color["gamma"],
    }


def develop(raw_path, meta_path):
    raw = unpack12(Path(raw_path).read_bytes())
    p = params(meta_path)

    # O mosaico começa com azul no canto superior esquerdo (upperLeftPixel: "b"),
    # então cada bloco 2x2 é:  B Gb / Gr R
    planes = {
        "b": raw[0::2, 0::2],
        "gb": raw[0::2, 1::2],
        "gr": raw[1::2, 0::2],
        "r": raw[1::2, 1::2],
    }

    # normaliza cada canal entre seu nível de preto e de branco
    norm = {}
    for k, plane in planes.items():
        black, white = p["black"][k], p["white"][k]
        norm[k] = np.clip((plane.astype(np.float32) - black) / (white - black), 0, 1)

    # balanço de branco
    for k in norm:
        norm[k] *= p["wb"][k]

    # meia resolução: um pixel RGB por bloco 2x2 (sem interpolação)
    rgb = np.stack([norm["r"], (norm["gr"] + norm["gb"]) / 2, norm["b"]], axis=-1)
    rgb = np.clip(rgb, 0, 1)

    # matriz de cor da câmera para sRGB
    rgb = np.clip(rgb @ p["ccm"].T, 0, 1)

    # gama
    rgb = np.power(rgb, p["gamma"])

    return (rgb * 255).astype(np.uint8)


def main():
    # a raiz do projeto, um nível acima de codigo/, é onde os dados moram
    raiz = Path(__file__).resolve().parent.parent
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else raiz / "fotos"
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else raiz / "jpg"
    dst.mkdir(parents=True, exist_ok=True)

    raws = sorted(src.glob("*.RAW"))
    if not raws:
        print(f"No RAW files found in {src}")
        return 1

    feitas = 0
    for i, raw_path in enumerate(raws, 1):
        meta_path = raw_path.with_suffix(".TXT")
        if not meta_path.exists():
            print(f"[{i}/{len(raws)}] {raw_path.name}: Missing .TXT, skipping")
            continue

        # imagem completa (mostra a textura das microlentes do sensor)
        full = dst / f"{raw_path.stem}.jpg"
        clean = dst / f"{raw_path.stem}_suave.jpg"

        if full.exists() and clean.exists():
            continue

        img = Image.fromarray(develop(raw_path, meta_path))
        img.save(full, quality=95)

        # versão suavizada: reduzir a escala funde as microlentes e deixa a foto limpa
        img.resize((820, 820), Image.LANCZOS).save(clean, quality=95)

        feitas += 1
        print(f"[{i}/{len(raws)}] {full.name}")

    print(f"\nDone. {feitas} new previews out of {len(raws)} in {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
