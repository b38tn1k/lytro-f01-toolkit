#!/bin/bash
# Importa apenas as fotos que ainda não estão em fotos/, sem rebaixar o resto.
# Uso: sudo ~/lytro-extract/importar_novas.sh

BASE="$(cd "$(dirname "$0")" && pwd)"
LYLI="$BASE/lyli"
OUT="$BASE/fotos"
TMP="$BASE/.tmp_download"
LIST=/tmp/lytro_lista.txt

mkdir -p "$OUT"

echo "== Lendo a câmera =="
"$LYLI" -i || exit 1

echo
"$LYLI" -l > "$LIST" || exit 1
cat "$LIST"

# cada linha útil é:  <id>   <data>   [<NOME>]
# (sem mapfile: o bash que vem no macOS é 3.2 e não tem esse comando)
ENTRIES=()
while IFS= read -r linha; do
	[ -n "$linha" ] && ENTRIES+=("$linha")
done < <(grep -E '^[[:space:]]*[0-9]+' "$LIST" \
	| sed -E 's/^[[:space:]]*([0-9]+).*\[([^]]+)\].*/\1 \2/')

if [ "${#ENTRIES[@]}" -eq 0 ]; then
	echo "Não consegui interpretar a lista da câmera."
	exit 1
fi

echo
echo "== Comparando com o que já está em fotos/ =="

novas=()
for e in "${ENTRIES[@]}"; do
	id=$(printf "%03d" "${e%% *}")
	nome="${e##* }"
	alvo="$OUT/foto_${id}_${nome}.RAW"
	if [ -f "$alvo" ] && [ "$(stat -f%z "$alvo" 2>/dev/null || echo 0)" -gt 16000000 ]; then
		continue
	fi
	novas+=("${e%% *} $nome")
done

# avisa se algo que já existia mudou de posição na lista da câmera
existentes=$(ls "$OUT"/*.RAW 2>/dev/null | wc -l | tr -d ' ')
echo "na câmera: ${#ENTRIES[@]} | já baixadas: $existentes | a baixar: ${#novas[@]}"

if [ "${#novas[@]}" -gt 5 ] && [ "$existentes" -gt 0 ]; then
	echo
	echo "ATENÇÃO: ${#novas[@]} fotos aparecem como novas, o que é muito."
	echo "A ordem da lista da câmera pode ter mudado. Confira antes de continuar:"
	printf '  id %s\n' "${novas[@]}"
	echo
	echo "Se estiver certo, rode de novo com FORCAR=1."
	[ "$FORCAR" != "1" ] && exit 1
fi

if [ "${#novas[@]}" -eq 0 ]; then
	echo "Nada novo para importar."
else
	echo
	for n in "${novas[@]}"; do
		i="${n%% *}"; nome="${n##* }"
		id=$(printf "%03d" "$i")
		echo "Baixando id $i ($nome)..."
		rm -rf "$TMP"; mkdir -p "$TMP"
		( cd "$TMP" && "$LYLI" -d "$i" ) 2>&1
		raw=$(ls "$TMP"/*.RAW 2>/dev/null | head -1)
		tam=$(stat -f%z "$raw" 2>/dev/null || echo 0)

		if [ -n "$raw" ] && [ "$tam" -gt 16000000 ]; then
			for f in "$TMP"/*; do
				mv "$f" "$OUT/foto_${id}_$(basename "$f")"
			done
			echo "  ok ($tam bytes)"
			sleep 1
			continue
		fi

		# Uma falha de transferência trava o estado USB da câmera: daí em diante
		# ela nem responde mais ao handshake, e insistir só gasta tempo.
		# Melhor parar e pedir para religar do que martelar uma câmera morta.
		rm -rf "$TMP"
		echo
		echo "FALHOU no id $i."
		echo
		echo "A câmera provavelmente travou o estado USB. Para destravar:"
		echo "  1. desconecte o cabo"
		echo "  2. desligue e ligue a câmera"
		echo "  3. reconecte e rode este script de novo"
		echo
		echo "Ele retoma de onde parou — o que já baixou está salvo."
		[ -n "$SUDO_USER" ] && chown -R "$SUDO_USER" "$OUT"
		exit 1
	done
	rm -rf "$TMP"
fi

# devolve a posse dos arquivos ao usuário (o download roda como root)
if [ -n "$SUDO_USER" ]; then
	chown -R "$SUDO_USER" "$OUT"
fi

echo
echo "== Convertendo em JPEG (só o que falta) =="
if [ -n "$SUDO_USER" ]; then
	sudo -u "$SUDO_USER" "$BASE/venv-pc/bin/python" "$BASE/converter.py"
else
	"$BASE/venv-pc/bin/python" "$BASE/converter.py"
fi

echo
echo "Pronto. Total em fotos/: $(ls "$OUT"/*.RAW 2>/dev/null | wc -l | tr -d ' ')"
