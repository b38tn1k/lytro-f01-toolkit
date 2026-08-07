#!/usr/bin/env python3
"""
Ponte entre a interface e a câmera.

O `lyli` precisa de root para falar com o USB, e um servidor HTTP rodando como
root numa máquina pessoal é risco que não vale a comodidade. Então o privilégio
fica isolado aqui: este processo é o único que roda como root, expõe um punhado
de operações num soquete local e não aceita caminho arbitrário de quem pede —
o `-f` do lyli é literalmente descrito como "potentialy dangerous" pelo autor.

    sudo venv-pc/bin/python ponte_camera.py

O soquete fica em /tmp/lytro-ponte.sock, com dono e permissão do usuário que
chamou o sudo: só ele conversa com a ponte.

Modo avulso, sem interface:

    sudo venv-pc/bin/python ponte_camera.py --sondar   procura o caminho das
                                                       miniaturas na câmera
    sudo venv-pc/bin/python ponte_camera.py --listar    lista e sai
"""

import argparse
import json
import os
import pwd
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

# CODIGO é onde vivem os scripts e o binário do lyli; BASE é a raiz do projeto,
# um nível acima, onde as fotos são gravadas.
CODIGO = Path(__file__).resolve().parent
BASE = CODIGO.parent
LYLI = CODIGO / 'lyli'
FOTOS = BASE / 'fotos'


def caminho_soquete(uid=None):
    """Um soquete por usuário.

    A ponte roda como root e a interface como você, então os dois precisam
    chegar ao mesmo caminho por contas diferentes: a ponte usa o uid de quem
    chamou o sudo, a interface usa o próprio. Um caminho fixo colidiria entre
    pessoas na mesma máquina — e a segunda roubaria o soquete da primeira.

    O diretório é `/tmp` fixo, e não `tempfile.gettempdir()`: no macOS o TMPDIR
    é por usuário e o sudo limpa o ambiente, então os dois lados calculariam
    caminhos diferentes e nunca se encontrariam.
    """
    if uid is None:
        uid = os.getuid()
    return Path('/tmp') / f'lytro-ponte-{uid}.sock'

# Um RAW completo tem ~16 MB; abaixo disso a transferência saiu pela metade.
# Mesmo limiar que o importar_novas.sh usa para decidir se precisa rebaixar.
RAW_MINIMO = 16_000_000

NOME_VALIDO = re.compile(r'^IMG_\d{4}$')

# Caminhos internos do `.128`. O prefixo está *medido*, não chutado: em 5 de
# agosto de 2026 o `-f` trouxe I:\DCIM\100PHOTO\IMG_0021.128 e o arquivo bateu
# byte a byte com a cópia em disco da foto 20.
#
# O que varia é onde mora a *segunda* cópia de um nome repetido: o contador da
# câmera reiniciou — IMG_0001 é tanto a foto 0 quanto a 31, e 14 dos 45 nomes se
# repetem — e duas fotos de mesmo nome não cabem no mesmo lugar. Medimos que
# I:\DCIM\100PHOTO guarda a foto 0; falta achar a 31.
#
# As duas primeiras estão medidas, não chutadas: em 5 de agosto de 2026,
# IMG_0001.128 veio da 100PHOTO batendo byte a byte com a foto 0, e da 101PHOTO
# batendo com a foto 31. A terceira é para o dia em que o contador reiniciar de
# novo — custa uma invocação e só é tentada quando as duas primeiras não
# explicam a foto pedida.
#
# A lista é curta de propósito: cada entrada custa uma invocação do lyli e esta
# câmera trava o estado USB com facilidade.
CAMINHOS = [
    r'I:\DCIM\100PHOTO\{nome}.128',
    r'I:\DCIM\101PHOTO\{nome}.128',
    r'I:\DCIM\102PHOTO\{nome}.128',
]

# Começa com as duas pastas já medidas nesta câmera, para a pré-visualização
# funcionar sem sondagem nenhuma. A sonda continua existindo para quando o
# contador reiniciar de novo e aparecer uma terceira pasta.
_gabaritos = CAMINHOS[:2]    # caminhos conhecidos, na ordem de tentativa
_lock = threading.Lock()     # a câmera atende um pedido por vez


# ------------------------------------------------------------------ lyli ---

# Intervalo mínimo entre invocações do lyli.
#
# Cada invocação abre e fecha a sessão USB, e esta câmera não sobrevive a
# open/close encadeados: comandos manuais no terminal, separados por segundos,
# passam sem falhar, enquanto três chamadas seguidas da ponte a derrubavam com
# `Usbpp::DeviceTransferException`. O `importar_novas.sh` já tinha um `sleep 1`
# entre downloads pelo mesmo motivo — este é o mesmo remédio, aplicado a todas
# as chamadas em vez de só às transferências.
PAUSA = 1.5
_ultima_chamada = 0.0


def lyli(*args, cwd=None, timeout=180):
    global _ultima_chamada
    folga = PAUSA - (time.monotonic() - _ultima_chamada)
    if folga > 0:
        time.sleep(folga)
    try:
        p = subprocess.run([str(LYLI), *args], cwd=cwd, capture_output=True,
                           text=True, timeout=timeout)
        return p.returncode, (p.stdout or '') + (p.stderr or '')
    finally:
        _ultima_chamada = time.monotonic()


def responde():
    """A câmera ainda está viva? Usado entre as tentativas da sonda.

    Uma transferência que falha trava o estado USB e daí em diante a câmera nem
    responde ao handshake. Insistir depois disso só gasta tempo — melhor parar
    e pedir para religar.
    """
    try:
        codigo, saida = lyli('-i', timeout=30)
    except subprocess.TimeoutExpired:
        return False
    return codigo == 0 and 'No cameras found' not in saida


_lista_cache = (0.0, None)


def listar(maximo=60.0):
    """A lista da câmera, com cache curto.

    Cada chamada é uma ida ao USB, e a resolução de homônimas precisa da lista
    uma vez por miniatura — sem cache, ver quatro fotos custaria quatro
    listagens além das quatro buscas.
    """
    global _lista_cache
    idade, guardado = _lista_cache
    if guardado is not None and time.monotonic() - idade < maximo:
        return guardado

    codigo, saida = lyli('-l')
    if codigo != 0:
        raise RuntimeError(f'lyli -l falhou: {saida.strip()[:300]}')

    fotos = []
    for linha in saida.splitlines():
        m = re.match(r'\s*(\d+)\s+(.*?)\s+\[([^\]]+)\]', linha)
        if m:
            fotos.append({'id': int(m.group(1)), 'data': m.group(2).strip(),
                          'nome': m.group(3)})

    if not fotos:
        # Câmera vazia é estado legítimo — depois de formatar, por exemplo — e
        # não a mesma coisa que não conseguir ler. O cabeçalho ("id" e "date")
        # distingue as duas: se ele veio, a câmera respondeu e simplesmente não
        # há fotos. Se não veio, a saída crua vai junto no erro, porque sem ela
        # não há como diagnosticar nada.
        if re.search(r'\bid\b', saida) and re.search(r'\bdate\b', saida):
            _lista_cache = (time.monotonic(), fotos)
            return fotos
        raise RuntimeError(
            'a câmera respondeu algo que não parece uma listagem. '
            f'Saída do lyli -l: {saida.strip()[:300] or "(vazia)"}')

    _lista_cache = (time.monotonic(), fotos)
    return fotos


def ja_baixada(id_, nome):
    alvo = FOTOS / f'foto_{id_:03d}_{nome}.RAW'
    return alvo.exists() and alvo.stat().st_size > RAW_MINIMO


# ----------------------------------------------------------------- sonda ---

def local_128(id_, nome):
    """O `.128` em disco desta foto, se ela já foi importada.

    Casa por id *e* nome: o nome sozinho não identifica nada, porque o contador
    da câmera reiniciou e 14 dos 45 nomes se repetem.
    """
    p = FOTOS / f'foto_{id_:03d}_{nome}.128'
    return p if p.exists() else None


def buscar(caminho, tmp):
    """Uma tentativa de `-f`. Devolve (bytes, nota) — bytes None se não veio."""
    try:
        codigo, saida = lyli('-f', caminho, cwd=tmp, timeout=60)
    except subprocess.TimeoutExpired:
        return None, 'tempo esgotado'
    achados = [f for f in Path(tmp).iterdir() if f.stat().st_size > 0]
    if codigo != 0 or not achados:
        linhas = saida.strip().splitlines()
        return None, (linhas[-1][:120] if linhas else f'código {codigo}')
    dados = achados[0].read_bytes()
    if len(dados) < 32768:
        return None, f'veio pequeno demais ({len(dados)} bytes)'
    return dados, f'{len(dados)} bytes'


def assinaturas_locais(nome):
    """Mapa {conteúdo do .128 -> id} das fotos em disco que têm este nome.

    É o que permite dizer *qual* foto um caminho devolveu, e não só que ele
    devolveu alguma coisa.
    """
    mapa = {}
    for f in FOTOS.glob(f'foto_*_{nome}.128'):
        m = re.match(r'foto_(\d+)_', f.name)
        mapa[f.read_bytes()[:32768]] = int(m.group(1))
    return mapa


def sondar(nome, tentar_todos=True):
    """Descobre em que caminhos a câmera guarda os `.128`.

    Sonda com um nome *repetido* de propósito: uma foto de nome único está numa
    pasta só, e sondar com ela acharia essa pasta e mais nenhuma. Como o
    contador da câmera reiniciou, existe mais de uma pasta, e é a repetição que
    revela as outras.

    Cada caminho que responde é identificado pelo conteúdo, comparando com as
    cópias em disco: assim "respondeu" vira "respondeu com a foto 31".

    Entre tentativas confere se a câmera continua respondendo — se um caminho
    inválido travar o USB, a sonda para ali em vez de martelar o resto da lista
    numa câmera que já morreu.
    """
    global _gabaritos
    if not NOME_VALIDO.match(nome):
        raise ValueError(f'nome inválido: {nome}')

    # Confere antes de começar. Sem isto, uma câmera já travada gasta a primeira
    # tentativa e o relatório sai como "nenhum caminho respondeu" — que aponta
    # para o caminho estar errado quando o problema é outro.
    if not responde():
        return {'achou': None, 'caminhos': [], 'registro': [], 'viva': False,
                'parou': 'a câmera já não respondia antes de começar — desconecte o '
                         'cabo, desligue e ligue a câmera, reconecte e reinicie a ponte'}

    conhecidas = assinaturas_locais(nome)
    achados, registro = [], []

    for gabarito in CAMINHOS:
        caminho = gabarito.format(nome=nome)
        with tempfile.TemporaryDirectory() as tmp:
            dados, nota = buscar(caminho, tmp)

        if dados is not None:
            quem = conhecidas.get(dados[:32768])
            achados.append(gabarito)
            registro.append({'caminho': caminho, 'ok': True, 'nota': (
                f'{nota} — é a foto {quem:03d}' if quem is not None
                else f'{nota} — não bate com nenhuma cópia local')})
        else:
            registro.append({'caminho': caminho, 'ok': False, 'nota': nota})
            # Só depois de uma falha vale conferir se a câmera sobreviveu: quando
            # a busca deu certo, ela obviamente respondeu, e o teste de vida é
            # mais uma invocação do lyli numa câmera que não gosta de muitas.
            if not responde():
                _gabaritos = achados or _gabaritos
                return {'achou': achados[0] if achados else None, 'caminhos': achados,
                        'registro': registro, 'viva': False,
                        'parou': 'a câmera parou de responder — desconecte o cabo, '
                                 'desligue e ligue a câmera, reconecte'}

        if not tentar_todos and achados:
            break

    _gabaritos = achados
    return {'achou': achados[0] if achados else None, 'caminhos': achados,
            'registro': registro, 'viva': True}


def melhor_alvo():
    """O nome mais informativo para sondar.

    Queremos um nome *repetido* com todas as cópias em disco: repetido porque é
    o que revela mais de uma pasta, e todas em disco porque é o que permite
    dizer qual pasta devolveu qual foto. Nome único acha uma pasta só.
    """
    fotos = listar()
    contagem = {}
    for f in fotos:
        contagem[f['nome']] = contagem.get(f['nome'], 0) + 1

    repetidos = [n for n, c in contagem.items() if c > 1]
    completos = [n for n in repetidos
                 if all(local_128(f['id'], f['nome']) for f in fotos if f['nome'] == n)]
    if completos:
        return sorted(completos)[0]
    return sorted(repetidos)[0] if repetidos else (fotos[0]['nome'] if fotos else None)


def miniatura(id_, nome):
    """Os 32 KB do `.128`, sem baixar os 16 MB do RAW.

    Homônimas se resolvem por eliminação: busca em cada pasta conhecida e
    descarta o que bater com a cópia em disco de uma irmã de mesmo nome. Sobrando
    exatamente uma, é esta. Isso só vale se *todas* as irmãs estiverem em disco —
    senão o que sobrou pode ser qualquer uma delas, e aí é melhor não mostrar
    nada do que mostrar a foto errada.
    """
    if not NOME_VALIDO.match(nome):
        raise ValueError(f'nome inválido: {nome}')

    local = local_128(id_, nome)
    if local:                                  # já importada: sai de graça
        return local.read_bytes(), 'local'

    if not _gabaritos:
        raise RuntimeError('ainda não sei onde a câmera guarda as miniaturas — '
                           'rode a busca de caminhos primeiro')

    irmas = [f for f in listar() if f['nome'] == nome and f['id'] != id_]
    conhecidas = assinaturas_locais(nome)
    if irmas and len(conhecidas) < len(irmas):
        raise RuntimeError(
            f'{nome} se repete na câmera e nem todas as homônimas estão em disco: '
            f'não dá para saber qual delas o caminho traria')

    tentativas = []
    for gabarito in _gabaritos:
        pasta = gabarito.split('\\')[-2] if '\\' in gabarito else gabarito
        with tempfile.TemporaryDirectory() as tmp:
            dados, nota = buscar(gabarito.format(nome=nome), tmp)
        if dados is None:
            tentativas.append(f'{pasta}: {nota}')
            continue
        if dados[:32768] in conhecidas:        # é a irmã, não esta
            tentativas.append(f'{pasta}: é a foto {conhecidas[dados[:32768]]:03d}')
            continue
        return dados, 'camera'

    # Distinguir "a câmera morreu" de "os caminhos não explicam esta foto" é o
    # que separa religar o aparelho de procurar uma terceira pasta.
    if not responde():
        raise RuntimeError(
            f'a câmera parou de responder ao buscar {nome} — desconecte o cabo, '
            f'desligue e ligue a câmera, reconecte. Tentativas: ' + '; '.join(tentativas))
    raise RuntimeError(f'{nome} não veio de nenhuma pasta conhecida, e a câmera '
                       f'continua viva. Tentativas: ' + '; '.join(tentativas))


# --------------------------------------------------------------- download ---

def baixar(id_, nome, dono=None):
    """Traz uma foto para fotos/, com o mesmo cuidado do importar_novas.sh."""
    if not NOME_VALIDO.match(nome):
        raise ValueError(f'nome inválido: {nome}')
    if ja_baixada(id_, nome):
        return {'id': id_, 'nome': nome, 'estado': 'já estava', 'bytes': 0}

    FOTOS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        codigo, saida = lyli('-d', str(id_), cwd=tmp, timeout=600)
        raws = list(Path(tmp).glob('*.RAW'))
        tam = raws[0].stat().st_size if raws else 0

        if codigo != 0 or not raws or tam <= RAW_MINIMO:
            raise RuntimeError(
                f'falhou no id {id_} ({tam} bytes). A câmera provavelmente travou o '
                f'estado USB: desconecte o cabo, desligue e ligue a câmera, reconecte '
                f'e recomece. O que já veio está salvo.')

        movidos = []
        for f in sorted(Path(tmp).iterdir()):
            destino = FOTOS / f'foto_{id_:03d}_{f.name}'
            shutil.move(str(f), destino)
            if dono:
                os.chown(destino, dono[0], dono[1])
            movidos.append(destino.name)

    return {'id': id_, 'nome': nome, 'estado': 'ok', 'bytes': tam, 'arquivos': movidos}


# -------------------------------------------------------------- servidor ---

def atender(pedido, dono):
    op = pedido.get('op')
    if op == 'ping':
        return {'ok': True, 'viva': responde(),
                'caminho': _gabaritos[0] if _gabaritos else None,
                'caminhos': _gabaritos}
    if op == 'listar':
        fotos = listar()
        for f in fotos:
            f['ja_baixada'] = ja_baixada(f['id'], f['nome'])
        return {'ok': True, 'fotos': fotos}
    if op == 'sondar':
        return {'ok': True, **sondar(pedido.get('nome') or melhor_alvo())}
    if op == 'miniatura':
        import base64
        dados, origem = miniatura(int(pedido['id']), pedido['nome'])
        return {'ok': True, 'origem': origem, 'dados': base64.b64encode(dados).decode()}
    if op == 'baixar':
        return {'ok': True, **baixar(int(pedido['id']), pedido['nome'], dono)}
    raise ValueError(f'operação desconhecida: {op}')


def servir(dono):
    soquete = caminho_soquete(dono[0] if dono else None)
    if soquete.exists():
        soquete.unlink()
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(soquete))
    os.chmod(soquete, 0o600)
    if dono:
        os.chown(soquete, dono[0], dono[1])
    srv.listen(4)

    print(f'ponte de pé em {soquete}')
    print('a interface já pode importar da câmera. ctrl-c encerra.')
    try:
        while True:
            conexao, _ = srv.accept()
            threading.Thread(target=conversa, args=(conexao, dono), daemon=True).start()
    except KeyboardInterrupt:
        print('\nencerrada')
    finally:
        srv.close()
        soquete.unlink(missing_ok=True)


def conversa(conexao, dono):
    with conexao, conexao.makefile('rwb') as f:
        for linha in f:
            try:
                pedido = json.loads(linha)
            except json.JSONDecodeError:
                break
            try:
                with _lock:                    # a câmera atende um de cada vez
                    resposta = atender(pedido, dono)
            except Exception as e:             # noqa: BLE001 — vai como texto para a UI
                resposta = {'ok': False, 'erro': f'{type(e).__name__}: {e}'}
            f.write((json.dumps(resposta) + '\n').encode())
            f.flush()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sondar', action='store_true',
                    help='procura o caminho das miniaturas e sai')
    ap.add_argument('--listar', action='store_true', help='lista a câmera e sai')
    args = ap.parse_args()

    if os.geteuid() != 0:
        print('precisa de root para falar com o USB:')
        print(f'  sudo {sys.executable} {__file__}')
        return 1

    dono = None
    if os.environ.get('SUDO_USER'):
        p = pwd.getpwnam(os.environ['SUDO_USER'])
        dono = (p.pw_uid, p.pw_gid)

    if args.listar:
        for f in listar():
            marca = 'já baixada' if ja_baixada(f['id'], f['nome']) else ''
            print(f"{f['id']:4d}  {f['nome']}  {f['data']}  {marca}")
        return 0

    if args.sondar:
        alvo = melhor_alvo()
        if alvo is None:
            print('a câmera não listou nada para sondar.')
            return 2
        print(f'sondando com o nome {alvo}')
        print('(se a câmera travar, desligue e religue — a sonda para sozinha)\n')
        r = sondar(alvo)
        for t in r['registro']:
            print(f"  {'OK ' if t['ok'] else '   '} {t['caminho']}\n      {t['nota']}")
        print()
        if r['achou']:
            print(f'{len(r["caminhos"])} pasta(s):')
            for c in r['caminhos']:
                print(f'  {c}')
        elif not r['viva']:
            print(r.get('parou', 'a câmera parou de responder'))
            print('não dá para concluir nada sobre os caminhos: a busca nem chegou a testá-los.')
        else:
            print('nenhum caminho respondeu, e a câmera continua viva —')
            print('então os candidatos é que estão errados.')
            print('a pré-visualização fica indisponível; o resto da importação funciona igual.')
        return 0 if r['achou'] else 2

    servir(dono)
    return 0


if __name__ == '__main__':
    sys.exit(main())
