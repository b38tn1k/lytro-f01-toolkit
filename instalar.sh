#!/bin/bash
# Prepara o ambiente. Roda de onde o projeto estiver — nada de caminho fixo.
#
# Uso: ./instalar.sh
#
# Cria o venv, instala as quatro dependências e confere o que é externo. Não
# baixa nada da câmera nem apaga nada; pode rodar de novo à vontade.

set -u
BASE="$(cd "$(dirname "$0")" && pwd)"
VENV="$BASE/venv-pc"
falhas=0
avisos=0

titulo() { printf '\n== %s ==\n' "$1"; }
ok()     { printf '  ok    %s\n' "$1"; }
aviso()  { printf '  aviso %s\n' "$1"; avisos=$((avisos+1)); }
erro()   { printf '  ERRO  %s\n' "$1"; falhas=$((falhas+1)); }

titulo "Python"
PY=""
for c in python3.11 python3.12 python3.10 python3; do
	if command -v "$c" > /dev/null 2>&1; then
		v=$("$c" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)
		case "$v" in
			3.9|3.10|3.11|3.12) PY="$c"; ok "$c ($v)"; break ;;
		esac
	fi
done
if [ -z "$PY" ]; then
	erro "preciso de Python 3.9 a 3.12 (as versões com wheels das dependências)"
	echo "        macOS: brew install python@3.11"
	exit 1
fi

titulo "Ambiente virtual"
if [ -x "$VENV/bin/python" ]; then
	ok "já existe em $VENV"
else
	"$PY" -m venv "$VENV" && ok "criado em $VENV" || { erro "não consegui criar o venv"; exit 1; }
fi

titulo "Dependências"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
if "$VENV/bin/python" -m pip install --quiet -r "$BASE/requirements.txt"; then
	"$VENV/bin/python" - <<'EOF'
import numpy, scipy, PIL, tifffile
print(f'  ok    numpy {numpy.__version__}, scipy {scipy.__version__}, '
      f'Pillow {PIL.__version__}, tifffile {tifffile.__version__}')
EOF
else
	erro "a instalação das dependências falhou"
fi

titulo "ffmpeg (vídeo)"
if command -v ffmpeg > /dev/null 2>&1; then
	ok "$(ffmpeg -version 2>/dev/null | head -1 | cut -d' ' -f1-3)"
else
	aviso "não encontrado — GIFs e imagens funcionam, vídeo não."
	echo "        macOS: brew install ffmpeg"
fi

titulo "lyli (importar da câmera)"
# O lyli é nativo e não é portátil: é um binário arm64 do macOS que depende de
# OpenCV do Homebrew. Sem ele o projeto continua processando fotos já baixadas —
# só a importação direta da câmera fica indisponível.
if [ ! -x "$BASE/lyli" ]; then
	aviso "binário ausente; importar da câmera fica indisponível"
elif "$BASE/lyli" 2>&1 | grep -q "get basic camera information"; then
	ok "roda e resolve as bibliotecas"
else
	aviso "presente, mas não executou. Saída:"
	"$BASE/lyli" 2>&1 | head -3 | sed 's/^/        /'
	echo "        Costuma ser dependência faltando. Veja: otool -L $BASE/lyli"
	echo "        macOS/Homebrew: brew install opencv libusb"
fi

titulo "Calibração de fábrica"
# As imagens brancas descrevem as microlentes *daquela* unidade. Cada pessoa
# precisa baixar as suas: não dá para compartilhar entre câmeras.
n=$(ls "$BASE"/calib/MOD_*.RAW 2>/dev/null | wc -l | tr -d ' ')
if [ "$n" -gt 0 ]; then
	ok "$n imagens brancas em calib/"
elif [ -x "$BASE/lyli" ]; then
	aviso "calib/ vazio — sem isso não há campo de luz."
	echo "        Com a câmera conectada:  sudo $BASE/lyli -t $BASE/calib"
	echo "        São ~1 GB, e são específicas da sua câmera."
else
	# Não adianta mandar rodar `lyli -t` logo depois de dizer que o lyli falta:
	# a instrução seria impossível de seguir. Aqui a ordem importa.
	aviso "calib/ vazio, e sem o lyli não há como baixá-la."
	echo "        A calibração vem da câmera e é específica da sua unidade."
	echo "        Obtenha o lyli primeiro (veja o README), depois:"
	echo "            sudo ./lyli -t ./calib"
	echo "        Sem ela dá para revelar JPEG, mas não extrair campo de luz."
fi

titulo "Resumo"
if [ "$falhas" -gt 0 ]; then
	echo "  $falhas erro(s). Resolva antes de seguir."
	exit 1
fi
if [ "$avisos" -gt 0 ]; then
	echo "  pronto para processar, com $avisos aviso(s) acima"
else
	echo "  pronto para processar"
fi
echo
echo "  Abrir a interface:            $BASE/abrir.sh"
echo "  Interface + câmera + Chrome:  $BASE/iniciar.sh"
