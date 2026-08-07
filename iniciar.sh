#!/bin/bash
# Sobe a ponte com a câmera, sobe a interface e abre no Google Chrome.
#
# Uso: ~/lytro-extract/iniciar.sh
#
# A senha do sudo é pedida uma vez, no início: o `lyli` precisa de root para
# falar com o USB e a ponte é o único processo que roda assim. A interface
# continua sem privilégio.
#
# Ctrl-c encerra os dois. Se preferir a interface sozinha, use o abrir.sh.

set -u
BASE="$(cd "$(dirname "$0")" && pwd)"
PY="$BASE/venv-pc/bin/python"
PORTA="${PORTA:-8765}"
URL="http://localhost:$PORTA"
# Um soquete e um log por usuário, para duas pessoas na mesma máquina não
# disputarem os mesmos arquivos. `/tmp` fixo: o TMPDIR do macOS é por usuário e
# o sudo o limpa, então os dois lados precisam de um caminho que não dependa do
# ambiente.
SOQUETE="/tmp/lytro-ponte-$(id -u).sock"
LOG_PONTE="/tmp/lytro-ponte-$(id -u).log"

# --------------------------------------------------------------- sudo ---
# Autentica antes de qualquer coisa. Sem isto, o sudo em segundo plano tentaria
# pedir a senha sem ter o terminal para si e a leitura sairia embaralhada.
echo "A ponte com a câmera precisa de root (o lyli acessa o USB direto)."
sudo -v || { echo "sem sudo, sem ponte. Para a interface sozinha: $BASE/abrir.sh"; exit 1; }

# --------------------------------------------------------------- ponte ---
if pgrep -f "$BASE/ponte_camera.py" > /dev/null; then
	echo "ponte já estava de pé, reaproveitando"
else
	rm -f "$SOQUETE" 2>/dev/null
	# -u: sem isso o Python bufferiza a saída ao redirecionar, e o log fica
	# vazio justamente quando se precisa dele para diagnosticar
	sudo "$PY" -u "$BASE/ponte_camera.py" > "$LOG_PONTE" 2>&1 &
	for _ in $(seq 1 40); do
		[ -S "$SOQUETE" ] && break
		sleep 0.25
	done
	if [ -S "$SOQUETE" ]; then
		echo "ponte de pé  (log em $LOG_PONTE)"
	else
		echo "a ponte não subiu. Últimas linhas do log:"
		tail -5 "$LOG_PONTE" 2>/dev/null
		echo "A interface sobe assim mesmo — só o painel da câmera fica indisponível."
	fi
fi

# derruba a ponte junto com a interface; ela roda como root, então precisa de sudo
encerrar() {
	echo
	echo "encerrando a ponte..."
	sudo pkill -f "$BASE/ponte_camera.py" 2>/dev/null
	rm -f "$SOQUETE" 2>/dev/null
}
trap encerrar EXIT INT TERM

# ----------------------------------------------------------- interface ---
# Reinicia sempre. Os arquivos da página são lidos do disco a cada requisição,
# mas as rotas vivem na memória do processo: servidor antigo com página nova
# falha parecendo bug de botão, com a tela montando inteira e a ação dando 404.
if pgrep -f "$BASE/interface.py" > /dev/null; then
	echo "encerrando a interface anterior"
	pkill -f "$BASE/interface.py"
	for _ in $(seq 1 20); do
		pgrep -f "$BASE/interface.py" > /dev/null || break
		sleep 0.2
	done
fi

"$PY" "$BASE/interface.py" --porta "$PORTA" --sem-navegador &
INTERFACE=$!

for _ in $(seq 1 40); do
	curl -s -o /dev/null -m 1 "$URL/api/fotos" && break
	sleep 0.25
done

# -------------------------------------------------------------- chrome ---
if [ -d "/Applications/Google Chrome.app" ]; then
	open -a "Google Chrome" "$URL"
else
	echo "Chrome não encontrado; abrindo no navegador padrão"
	open "$URL"
fi

echo
echo "interface em $URL   (ctrl-c encerra tudo)"
wait "$INTERFACE"
