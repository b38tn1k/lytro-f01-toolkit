#!/bin/bash
# Sobe a interface e abre no navegador, derrubando antes a instância anterior.
#
# Existe por causa de uma armadilha que já custou tempo: os arquivos da página
# (index.html, app.js, estilo.css) são lidos do disco a cada requisição, mas as
# rotas vivem na memória do processo. Um servidor antigo servindo a página nova
# falha de um jeito que parece bug de botão — a tela aparece inteira e a ação
# devolve 404. Reiniciar sempre, em vez de só recarregar, elimina o caso.
#
# Uso: ~/lytro-extract/abrir.sh [--porta 8765]

BASE="$(cd "$(dirname "$0")" && pwd)"
PY="$BASE/venv-pc/bin/python"

antigos=$(pgrep -f "$BASE/interface.py")
if [ -n "$antigos" ]; then
	# só termina se estiver ocioso: derrubar uma extração no meio jogaria fora
	# os dois minutos já gastos
	for pid in $antigos; do
		if pgrep -P "$pid" > /dev/null; then
			echo "O servidor (pid $pid) está com uma tarefa em andamento."
			echo "Espere ela terminar, ou encerre à mão com: kill $pid"
			exit 1
		fi
	done
	echo "encerrando a instância anterior ($(echo $antigos | tr '\n' ' '))"
	kill $antigos 2>/dev/null
	# espera a porta ser liberada de fato; o bind falha se formos rápido demais
	for _ in $(seq 1 20); do
		pgrep -f "$BASE/interface.py" > /dev/null || break
		sleep 0.2
	done
fi

exec "$PY" "$BASE/interface.py" "$@"
