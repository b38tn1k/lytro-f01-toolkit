#!/usr/bin/env python3
"""
Prepara os arquivos que o PlenoptiCam precisa para processar uma foto da Lytro.

Escolhe, entre as 62 imagens de calibração de fábrica, aquela cujo ajuste de
zoom e foco mais se aproxima do da foto — é ela que descreve onde ficam os
centros das microlentes naquela configuração da lente.
"""

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import tifffile

BASE = Path(__file__).parent
CALIB = BASE / "calib"


def unpack12(data, w=3280, h=3280):
    """Desempacota 12 bits big endian: 2 pixels a cada 3 bytes."""
    b = np.frombuffer(data[: w * h * 3 // 2], dtype=np.uint8).astype(np.uint16)
    b0, b1, b2 = b[0::3], b[1::3], b[2::3]
    out = np.empty(w * h, dtype=np.uint16)
    out[0::2] = (b0 << 4) | (b1 >> 4)
    out[1::2] = ((b1 & 0x0F) << 8) | b2
    return out.reshape(h, w)


def read_metadata(txt_path):
    """Alguns .TXT têm preenchimento depois do JSON; lemos só o primeiro objeto."""
    text = Path(txt_path).read_text(errors="replace")
    j, _ = json.JSONDecoder().raw_decode(text[text.index("{"):])
    return j


def lens_settings(txt_path):
    lens = read_metadata(txt_path)["master"]["picture"]["frameArray"][0]["frame"]["metadata"]["devices"]["lens"]
    return lens["zoomStep"], lens["focusStep"]


def pick_calibration(zoom, focus):
    """Calibração mais próxima. MOD_0000/0001 são quadros escuros, não servem."""
    best, best_dist = None, None
    for txt in sorted(CALIB.glob("MOD_*.TXT")):
        if txt.stem in ("MOD_0000", "MOD_0001"):
            continue
        cz, cf = lens_settings(txt)
        # zoom pesa mais: muda o tamanho da imagem projetada em cada microlente
        dist = ((cz - zoom) / 100.0) ** 2 + ((cf - focus) / 400.0) ** 2
        if best_dist is None or dist < best_dist:
            best, best_dist = txt.with_suffix(".RAW"), dist
    return best


def main():
    raw_path = Path(sys.argv[1])
    work = Path(sys.argv[2])
    work.mkdir(parents=True, exist_ok=True)

    zoom, focus = lens_settings(raw_path.with_suffix(".TXT"))
    cal_raw = pick_calibration(zoom, focus)
    cal_zoom, cal_focus = lens_settings(cal_raw.with_suffix(".TXT"))

    print(f"Foto:        {raw_path.name}  (zoom {zoom}, foco {focus})")
    print(f"Calibração:  {cal_raw.name}  (zoom {cal_zoom}, foco {cal_focus})")

    # A imagem branca vai com 1 canal: é o formato que a etapa de remoção de
    # vinheta espera casar com a foto (também de 1 canal nesse ponto).
    white = unpack12(cal_raw.read_bytes())
    tifffile.imwrite(work / "white.tiff", white)

    # os .RAW da câmera têm 1 byte a mais no fim; o PlenoptiCam divide os bytes
    # em trincas (2 pixels a cada 3 bytes) e quebra se o total não for múltiplo de 3
    payload = raw_path.read_bytes()[: 3280 * 3280 * 3 // 2]
    (work / "lf.raw").write_bytes(payload)
    shutil.copy(raw_path.with_suffix(".TXT"), work / "lf.txt")

    # O PlenoptiCam procura os dados de cor (balanço de branco, matriz e gama)
    # num JSON ao lado, com 'camera' e 'image' na raiz. Os metadados da câmera
    # trazem os mesmos campos, mas aninhados — então achatamos aqui.
    meta = read_metadata(raw_path.with_suffix(".TXT"))
    frame = meta["master"]["picture"]["frameArray"][0]["frame"]
    (work / "lf").mkdir(exist_ok=True)
    (work / "lf" / "lf.json").write_text(json.dumps({
        "camera": frame["privateMetadata"]["camera"],
        "image": frame["metadata"]["image"],
    }))

    print(f"Preparado em {work}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
