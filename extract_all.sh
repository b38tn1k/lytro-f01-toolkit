#!/bin/bash
# Extrai todas as fotos da câmera Lytro dando um nome ÚNICO para cada uma.
# A câmera tem pastas internas diferentes com nomes de arquivo repetidos
# (ex: IMG_0001 aparece duas vezes), por isso usamos o id como prefixo.

BASE="$(cd "$(dirname "$0")" && pwd)"
LYLI="$BASE/lyli"
OUT="$BASE/fotos"
TMP="$BASE/.tmp_download"

mkdir -p "$OUT"

echo "== Info da câmera =="
"$LYLI" -i || exit 1

echo
echo "== Listando fotos =="
"$LYLI" -l > /tmp/lytro_filelist.txt
cat /tmp/lytro_filelist.txt

count=$(grep -c '^[[:space:]]*[0-9]' /tmp/lytro_filelist.txt)
if [ "$count" -le 0 ]; then
	echo "Nenhuma foto encontrada."
	exit 0
fi

echo
echo "== Baixando $count foto(s) para $OUT =="

failed=()
for ((i=0; i<count; i++)); do
	id=$(printf "%03d" "$i")

	# se já foi baixada e está completa, pula (permite retomar)
	existing=$(ls "$OUT"/foto_${id}_*.RAW 2>/dev/null | head -1)
	if [ -n "$existing" ] && [ "$(stat -f%z "$existing" 2>/dev/null || echo 0)" -gt 16000000 ]; then
		echo "id $i: já baixada, pulando."
		continue
	fi

	echo "Baixando id $i..."
	ok=0
	for attempt in 1 2 3; do
		rm -rf "$TMP"; mkdir -p "$TMP"
		( cd "$TMP" && "$LYLI" -d "$i" ) 2>&1

		raw=$(ls "$TMP"/*.RAW 2>/dev/null | head -1)
		size=$(stat -f%z "$raw" 2>/dev/null || echo 0)

		if [ -n "$raw" ] && [ "$size" -gt 16000000 ]; then
			# move tudo com prefixo do id, preservando o nome original da câmera
			for f in "$TMP"/*; do
				fname=$(basename "$f")
				mv "$f" "$OUT/foto_${id}_${fname}"
			done
			echo "  ok ($(basename "$raw"), $size bytes)"
			ok=1
			break
		else
			echo "  tentativa $attempt falhou (raw='$raw' tamanho=$size), tentando de novo..."
			sleep 2
		fi
	done

	[ "$ok" -eq 0 ] && { echo "  FALHOU: id $i"; failed+=("$i"); }
	sleep 1
done

rm -rf "$TMP"

echo
echo "=== RESULTADO ==="
echo "Fotos completas em $OUT: $(ls "$OUT"/*.RAW 2>/dev/null | wc -l | tr -d ' ') de $count"
if [ "${#failed[@]}" -gt 0 ]; then
	echo "IDs que falharam: ${failed[*]}"
	echo "Rode o script de novo — ele retoma de onde parou."
fi
