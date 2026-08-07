#!/bin/bash
# Processa uma foto da Lytro com o PlenoptiCam: refoco, paralaxe e profundidade.
# Uso: ./lightfield.sh <numero-da-foto>     ex: ./lightfield.sh 0
set -e

BASE="$(cd "$(dirname "$0")" && pwd)"
VENV="$BASE/venv-pc"
ID=$(printf "%03d" "${1:-0}")

RAW=$(ls "$BASE"/fotos/foto_${ID}_*.RAW 2>/dev/null | head -1)
[ -z "$RAW" ] && { echo "Foto $ID não encontrada em $BASE/fotos"; exit 1; }

WORK="$BASE/lightfield/foto_$ID"
mkdir -p "$WORK"

echo "== Preparando foto $ID =="
"$VENV/bin/python" "$BASE/prep_lightfield.py" "$RAW" "$WORK" || exit 1

echo
echo "== Processando campo de luz (pode levar vários minutos) =="
# O PlenoptiCam grava um TIFF intermediário na pasta de saída antes de criá-la,
# o que aborta o processamento silenciosamente. Criamos a pasta por ele.
mkdir -p "$WORK/lf"
cd "$WORK"
# -m corn-fit: o método padrão percorre a grade de microlentes passo a passo e
# quebra quando ela encosta na borda da imagem, como acontece na Lytro F01.
# O ajuste por cantos não depende dessa varredura.
"$VENV/bin/plenopticam" \
	-f "$WORK/lf.raw" \
	-c "$WORK/white.tiff" \
	-m corn-fit \
	--refo --cont --awb \
	-r "${REFO:-[-3, 3]}"

echo
echo "== Resultado em $WORK =="
find "$WORK" -name "*.png" -o -name "*.jpg" -o -name "*.gif" | head -20
