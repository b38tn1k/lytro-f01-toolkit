#!/usr/bin/env python3
"""
Interface local para o pipeline da Lytro.

Serve uma página em localhost que resolve o que o PARA_INTERFACE.md aponta como
o ganho de usabilidade mais óbvio do projeto: a âncora, hoje digitada como
quatro números em coordenadas de uma imagem de 370x325, vira uma seleção com o
mouse sobre a vista central — e é *medida antes* de processar, porque âncora em
superfície lisa não alinha (correlação ~0,78, contra ~0,98 numa borda) e hoje
isso só se descobre depois de esperar a animação sair errada.

O servidor é só stdlib. numpy, PIL e scipy vêm do venv-pc, que já os tem: nada é
instalado, as versões fixadas (NumPy <2, SciPy <1.12) ficam intactas.

Uso: venv-pc/bin/python interface.py [--porta 8765] [--sem-navegador]
"""

import argparse
import base64
import http.server
import io
import json
import mimetypes
import os
import re
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import numpy as np
from PIL import Image
from scipy.ndimage import shift as ndshift

# Duas raízes distintas, e confundi-las quebra tudo: CODIGO é onde vivem os
# scripts e a página; BASE é a raiz do projeto, um nível acima, onde ficam os
# dados do usuário (fotos/, jpg/, campo/, calib/).
CODIGO = Path(__file__).resolve().parent
BASE = CODIGO.parent
ESTATICO = CODIGO / 'interface'
CACHE = BASE / '.cache_interface'
# Um soquete por usuário: caminho fixo colidiria entre pessoas na mesma máquina.
# A ponte, rodando como root, chega ao mesmo nome pelo uid de quem chamou o sudo.
# `/tmp` fixo de propósito — o TMPDIR do macOS é por usuário e o sudo o limpa.
SOQUETE = Path('/tmp') / f'lytro-ponte-{os.getuid()}.sock'

# Limiares de correlação da âncora. Vêm de medições registradas no
# PARA_INTERFACE.md: borda dá 0,98 e alinha; superfície lisa dá 0,78 e falha.
# O meio-termo é incerto de verdade, então a UI avisa em vez de decidir.
CORR_BOA, CORR_RUIM = 0.95, 0.88

ACOES = {
    # acao          script            argumentos fixos          usa âncora
    'campo':        ('campo_luz.py',   ['--refoco'],             False),
    'lateral':      ('animacoes.py',   ['--lateral'],            True),
    'video':        ('animacoes.py',   ['--video'],              True),
    'orbital':      ('animacoes.py',   ['--orbital'],            True),
    'profundidade': ('profundidade.py', [],                      False),
    'nuvem':        ('nuvem.py',       ['--orbita'],             False),
}

# Modos que o mestre de vídeo aceita. A lista é fechada porque o valor vira
# argumento de linha de comando.
MODOS_VIDEO = ('lateral', 'orbital', 'foco', 'combinado')


# --------------------------------------------------------------- inventário ---

def numero_das_fotos():
    ns = set()
    for f in (BASE / 'fotos').glob('foto_*.RAW'):
        m = re.match(r'foto_(\d+)_', f.name)
        if m:
            ns.add(int(m.group(1)))
    return sorted(ns)


def jpg_de(n):
    """O JPEG revelado, preferindo a versão normal à `_suave`."""
    achados = sorted((BASE / 'jpg').glob(f'foto_{n:03d}_*.jpg'))
    normais = [f for f in achados if not f.stem.endswith('_suave')]
    return (normais or achados or [None])[0]


def pasta_campo(n):
    return BASE / 'campo' / f'foto_{n:03d}'


def estado(n):
    p = pasta_campo(n)
    vistas = sorted((p / 'vistas').glob('*.png')) if (p / 'vistas').is_dir() else []
    origem = jpg_de(n)
    return {
        'n': n,
        'tem_jpg': origem is not None,
        # Versão da miniatura. Sem ela a URL /miniatura/0 seria eterna, e o
        # navegador serviria por 24 h a foto 0 *anterior* — o que acontece de
        # verdade depois de formatar a câmera, quando a numeração recomeça e a
        # foto 0 passa a ser outra cena.
        'versao': int(origem.stat().st_mtime) if origem else 0,
        'vistas': len(vistas),
        'tem_refoco': (p / 'refoco.gif').exists(),
        'tem_paralaxe': (p / 'paralaxe.gif').exists(),
        'tem_orbital': (p / 'orbital.gif').exists(),
        'tem_combinado': (p / 'combinado.gif').exists(),
        'tem_profundidade': (p / 'profundidade.npy').exists(),
    }


def url_com_versao(caminho):
    """Caminho relativo à BASE com o mtime embutido, para o cache do navegador
    não servir o GIF antigo depois de regerar com outra âncora."""
    if not caminho.exists():
        return None
    return f'/arquivo/{caminho.relative_to(BASE).as_posix()}?v={int(caminho.stat().st_mtime)}'


def detalhe(n):
    p = pasta_campo(n)
    d = estado(n)
    d['jpg'] = url_com_versao(jpg_de(n)) if jpg_de(n) else None

    if d['vistas']:
        lado = int(round(d['vistas'] ** 0.5))
        centro = p / 'vistas' / f'{lado // 2:02d}_{lado // 2:02d}.png'
        with Image.open(centro) as im:
            larg, alt = im.size
        d['grade'] = lado
        d['centro'] = url_com_versao(centro)
        d['larg'], d['alt'] = larg, alt

    planos = sorted((p / 'refoco').glob('refoco_*.png')) if (p / 'refoco').is_dir() else []
    d['refoco'] = [{'s': float(f.stem.split('_')[1]), 'url': url_com_versao(f)}
                   for f in sorted(planos, key=lambda f: float(f.stem.split('_')[1]))]

    # `combinado` e `paralaxe` saíram da interface, mas quem já os gerou continua
    # com o arquivo em disco — some da lista de ações, não do que já existe
    d['saidas'] = {nome: url_com_versao(p / arq) for nome, arq in [
        ('lateral', 'lateral.gif'), ('orbital', 'orbital.gif'),
        ('refoco', 'refoco.gif'),
        ('profundidade', 'profundidade_cor.png'), ('confianca', 'confianca.png'),
        ('combinado', 'combinado.gif'), ('paralaxe', 'paralaxe.gif'),
    ]}

    # os mestres de vídeo, que a página mostra com <video> em vez de <img>
    d['videos'] = {m: url_com_versao(p / f'{m}.mp4') for m in (*MODOS_VIDEO, 'nuvem')}
    d['videos'] = {k: v for k, v in d['videos'].items() if v}
    d['ply'] = url_com_versao(p / 'nuvem.ply')
    d['saidas']['nuvem'] = url_com_versao(p / 'nuvem.png')

    npy = p / 'profundidade.npy'
    if npy.exists():
        prof = np.load(npy)
        perto, longe = np.percentile(prof, [98, 2])
        d['faixa'] = {'perto': float(perto), 'longe': float(longe),
                      'separacao': float(perto - longe)}
    return d


# ------------------------------------------------------------------ âncora ---

_vistas_cache = {}
_cache_lock = threading.Lock()


def vistas_das_bordas(n):
    """As quatro vistas extremas da cruz, que é tudo que a medida precisa.

    Carregar as 49 levaria alguns segundos e o resto ficaria sem uso — a medida
    olha só para os extremos horizontal e vertical.
    """
    with _cache_lock:
        if n in _vistas_cache:
            return _vistas_cache[n]

    p = pasta_campo(n) / 'vistas'
    arquivos = sorted(p.glob('*.png'))
    if not arquivos:
        raise FileNotFoundError('sem vistas — rode a extração do campo antes')
    N = int(round(len(arquivos) ** 0.5))
    C = N // 2

    def ler(i, j):
        with Image.open(p / f'{i:02d}_{j:02d}.png') as im:
            return np.asarray(im.convert('RGB'), np.float32) / 255

    dados = (N, ler(0, C), ler(N - 1, C), ler(C, 0), ler(C, N - 1))
    with _cache_lock:
        _vistas_cache[n] = dados
    return dados


def _casar(a, b, box, eixo):
    """Deslocamento que melhor casa `b` com `a` dentro da caixa, e a correlação.

    É a mesma busca que o `animacoes.py` faz para manter a âncora parada. O
    número que interessa aqui é a correlação: ela é que diz se a região tem
    estrutura suficiente para o alinhamento se apoiar.
    """
    x0, y0, x1, y1 = box
    A = a[y0:y1, x0:x1].mean(axis=2)
    A = A - A.mean()
    melhor = (0.0, -1.0)
    for d in np.arange(-15, 15.01, 0.25):
        v = (d, 0, 0) if eixo == 0 else (0, d, 0)
        B = ndshift(b, v, order=1, mode='nearest')[y0:y1, x0:x1].mean(axis=2)
        B = B - B.mean()
        c = float((A * B).sum() / np.sqrt((A ** 2).sum() * (B ** 2).sum() + 1e-9))
        if c > melhor[1]:
            melhor = (float(d), c)
    return melhor


def medir_ancora(n, box):
    """Pré-voo da âncora: mede antes de gastar meio minuto animando.

    Devolve também a varredura em px, que é o quanto a cena se move em torno
    daquele ponto — âncora no fundo dá varredura grande e a sensação de orbitar
    o objeto distante, que é efeito legítimo, não erro.
    """
    N, cima, baixo, esq, dir_ = vistas_das_bordas(n)
    dv, cv = _casar(cima, baixo, box, 0)
    du, cu = _casar(esq, dir_, box, 1)
    corr = min(cv, cu)

    if corr >= CORR_BOA:
        veredito, msg = 'boa', 'Âncora firme: tem textura ou borda para o alinhamento se apoiar.'
    elif corr >= CORR_RUIM:
        veredito, msg = 'incerta', ('Correlação no meio do caminho. Deve funcionar, mas uma '
                                    'borda nítida por perto daria margem maior.')
    else:
        veredito, msg = 'ruim', ('Superfície lisa demais: o alinhamento vai escorregar e a '
                                 'âncora não fica parada. Selecione uma borda ou uma região '
                                 'com textura.')
    return {'corr': corr, 'corr_v': cv, 'corr_h': cu, 'desl_v': dv, 'desl_h': du,
            'varredura': float(np.hypot(dv, du)), 'veredito': veredito, 'mensagem': msg,
            'grade': N}


# ------------------------------------------------------------------ ponte ---
#
# O `lyli` precisa de root e este servidor roda sem privilégio, então tudo que
# toca a câmera passa pelo `ponte_camera.py`, que o usuário sobe à parte com
# sudo. Se a ponte não estiver de pé, a página diz isso e mostra o comando —
# não é erro, é o estado normal enquanto ninguém for importar nada.

COMANDO_PONTE = f'sudo {sys.executable} {CODIGO / "ponte_camera.py"}'

_ponte_lock = threading.Lock()


def ponte(op, timeout=620, **kw):
    with _ponte_lock:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect(str(SOQUETE))
        except (FileNotFoundError, ConnectionRefusedError, PermissionError) as e:
            raise ConnectionError('a ponte com a câmera não está de pé') from e
        try:
            with s.makefile('rwb') as f:
                f.write((json.dumps({'op': op, **kw}) + '\n').encode())
                f.flush()
                linha = f.readline()
        finally:
            s.close()

    if not linha:
        raise ConnectionError('a ponte fechou a conexão sem responder')
    r = json.loads(linha)
    if not r.get('ok'):
        raise RuntimeError(r.get('erro', 'a ponte recusou a operação'))
    return r


def ponte_de_pe():
    try:
        return ponte('ping', timeout=45)
    except (ConnectionError, RuntimeError, socket.timeout):
        return None


def miniatura_128(dados, lado=128):
    """Decodifica o `.128` da câmera: 128x128 em YUYV, dois bytes por pixel.

    Descoberto medindo: 32769 bytes para 16384 pixels, com o segundo byte de
    cada par alternando em torno de dois valores — a assinatura do croma
    subamostrado na horizontal. O byte sobrando no fim é ignorado.
    """
    b = np.frombuffer(dados[:lado * lado * 2], np.uint8).astype(np.float32).reshape(-1, 4)
    Y = np.empty(lado * lado, np.float32)
    Y[0::2], Y[1::2] = b[:, 0], b[:, 2]
    U = np.repeat(b[:, 1], 2) - 128.0
    V = np.repeat(b[:, 3], 2) - 128.0
    rgb = np.stack([Y + 1.402 * V, Y - 0.344 * U - 0.714 * V, Y + 1.772 * U], -1)
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8).reshape(lado, lado, 3))


# ----------------------------------------------------------------- tarefas ---

class Tarefa:
    """Um subprocesso do pipeline, com o log acumulado para a página ler.

    Uma de cada vez: todas as etapas são limitadas por CPU e rodar duas juntas
    só faria as duas demorarem o dobro.
    """

    def __init__(self, id_, acao, n, cmd):
        self.id, self.acao, self.n, self.cmd = id_, acao, n, cmd
        self.linhas, self.codigo, self.inicio = [], None, time.time()
        self.proc = subprocess.Popen(
            cmd, cwd=BASE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1)
        threading.Thread(target=self._ler, daemon=True).start()

    def _ler(self):
        for linha in self.proc.stdout:
            self.linhas.append(linha.rstrip())
        self.codigo = self.proc.wait()

    def ativa(self):
        return self.codigo is None

    def json(self):
        return {'id': self.id, 'acao': self.acao, 'n': self.n, 'ativa': self.ativa(),
                'codigo': self.codigo, 'linhas': self.linhas,
                'segundos': round(time.time() - self.inicio, 1),
                'comando': ' '.join(self.cmd[1:])}


class Importacao:
    """A transferência da câmera, com a mesma cara de uma Tarefa para a página.

    Não é subprocesso: são chamadas em sequência à ponte, uma foto por vez. A
    câmera é lenta e serial de qualquer jeito, e parar no primeiro erro é
    obrigatório — uma transferência que falha trava o estado USB, e insistir só
    martelaria uma câmera já morta.
    """

    def __init__(self, id_, escolhidas):
        self.id, self.acao, self.n = id_, 'importar', len(escolhidas)
        self.escolhidas = escolhidas
        self.linhas, self.codigo, self.inicio = [], None, time.time()
        threading.Thread(target=self._rodar, daemon=True).start()

    def _rodar(self):
        ok = 0
        for i, f in enumerate(self.escolhidas, 1):
            self.linhas.append(f'[{i}/{len(self.escolhidas)}] baixando id {f["id"]} ({f["nome"]})...')
            try:
                r = ponte('baixar', id=f['id'], nome=f['nome'])
            except Exception as e:  # noqa: BLE001
                self.linhas.append(f'  {e}')
                self.linhas.append('parando aqui: o que já veio está salvo.')
                self.codigo = 1
                return
            if r['estado'] == 'já estava':
                self.linhas.append('  já estava em fotos/, pulando')
            else:
                self.linhas.append(f'  ok ({r["bytes"]} bytes)')
                ok += 1

        if ok:
            self.linhas.append('')
            self.linhas.append('revelando em JPEG o que falta...')
            p = subprocess.run([sys.executable, str(CODIGO / 'converter.py')],
                               cwd=BASE, capture_output=True, text=True)
            self.linhas.extend((p.stdout or '').strip().splitlines()[-6:])
        self.linhas.append(f'pronto: {ok} foto(s) importada(s).')
        self.codigo = 0

    def ativa(self):
        return self.codigo is None

    def json(self):
        return {'id': self.id, 'acao': self.acao, 'n': self.n, 'ativa': self.ativa(),
                'codigo': self.codigo, 'linhas': self.linhas,
                'segundos': round(time.time() - self.inicio, 1),
                'comando': f'{len(self.escolhidas)} foto(s) da câmera'}


_tarefa = None
_tarefa_lock = threading.Lock()
_proximo_id = 0


def iniciar_importacao(escolhidas):
    global _tarefa, _proximo_id
    with _tarefa_lock:
        if _tarefa is not None and _tarefa.ativa():
            raise RuntimeError(f'já rodando: {_tarefa.acao}')
        _proximo_id += 1
        _tarefa = Importacao(_proximo_id, escolhidas)
        return _tarefa.json()


def iniciar_tarefa(acao, n, box, modo=None):
    global _tarefa, _proximo_id
    script, fixos, usa_ancora = ACOES[acao]
    cmd = [sys.executable, str(CODIGO / script), str(n), *fixos]
    if acao == 'video':
        if modo not in MODOS_VIDEO:
            raise ValueError(f'modo de vídeo desconhecido: {modo}')
        cmd += [f'--{modo}']
    if usa_ancora:
        if not box:
            raise ValueError('esta ação precisa de uma âncora')
        cmd += ['--ancora', ','.join(str(int(v)) for v in box)]

    with _tarefa_lock:
        if _tarefa is not None and _tarefa.ativa():
            raise RuntimeError(f'já rodando: {_tarefa.acao} da foto {_tarefa.n}')
        _proximo_id += 1
        _tarefa = Tarefa(_proximo_id, acao, n, cmd)
        # as vistas mudam quando o campo é reextraído; a medida da âncora não
        # pode continuar respondendo com as antigas
        if acao == 'campo':
            with _cache_lock:
                _vistas_cache.pop(n, None)
        return _tarefa.json()


# --------------------------------------------------------------- servidor ---

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass  # o log do pipeline é o que interessa, não o do HTTP

    # -- utilidades

    def _envia(self, corpo, tipo='application/json; charset=utf-8', codigo=200,
               cabecalhos=None):
        if isinstance(corpo, str):
            corpo = corpo.encode()
        self.send_response(codigo)
        self.send_header('Content-Type', tipo)
        self.send_header('Content-Length', str(len(corpo)))
        for k, v in (cabecalhos or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def _json(self, dados, codigo=200):
        self._envia(json.dumps(dados, ensure_ascii=False), codigo=codigo)

    def _erro(self, msg, codigo=400):
        self._json({'erro': str(msg)}, codigo)

    def _corpo(self):
        n = int(self.headers.get('Content-Length', 0))
        return json.loads(self.rfile.read(n) or b'{}')

    # -- rotas

    def do_GET(self):
        caminho = urlparse(self.path).path
        try:
            if caminho == '/':
                return self._estatico(ESTATICO / 'index.html')
            if caminho.startswith('/interface/'):
                return self._estatico(ESTATICO / caminho[len('/interface/'):])
            if caminho.startswith('/arquivo/'):
                return self._arquivo(caminho[len('/arquivo/'):])
            if caminho.startswith('/miniatura/'):
                return self._miniatura(int(caminho.rsplit('/', 1)[1]))
            if caminho == '/api/fotos':
                return self._json({'fotos': [estado(n) for n in numero_das_fotos()]})
            if caminho.startswith('/api/foto/'):
                return self._json(detalhe(int(caminho.rsplit('/', 1)[1])))
            if caminho == '/api/tarefa':
                return self._json(_tarefa.json() if _tarefa else {'ativa': False})
            if caminho == '/api/camera':
                p = ponte_de_pe()
                return self._json({'ponte': p is not None, 'comando': COMANDO_PONTE,
                                   'viva': bool(p and p.get('viva')),
                                   'caminho_miniaturas': p.get('caminho') if p else None})
            if caminho == '/api/camera/lista':
                return self._json(ponte('listar', timeout=90))
            if caminho.startswith('/api/camera/miniatura/'):
                # id e nome: o nome sozinho não identifica a foto, porque o
                # contador da câmera reiniciou e há nomes repetidos
                partes = caminho[len('/api/camera/miniatura/'):].split('/')
                if len(partes) != 2:
                    return self._erro('esperado /api/camera/miniatura/<id>/<nome>')
                # a versão vem da data da foto na câmera: depois de formatar, o
                # par (id, nome) volta a existir apontando para outra cena
                v = parse_qs(urlparse(self.path).query).get('v', ['0'])[0]
                return self._miniatura_camera(int(partes[0]), unquote(partes[1]), v)
            return self._erro('rota desconhecida', 404)
        except ConnectionError as e:
            return self._erro(e, 503)
        except FileNotFoundError as e:
            return self._erro(e, 404)
        except Exception as e:  # noqa: BLE001 — a página mostra o erro ao usuário
            return self._erro(f'{type(e).__name__}: {e}', 500)

    def do_POST(self):
        caminho = urlparse(self.path).path
        try:
            dados = self._corpo()
            if caminho == '/api/ancora':
                box = [int(v) for v in dados['box']]
                if box[2] - box[0] < 12 or box[3] - box[1] < 12:
                    return self._erro('seleção pequena demais para medir (mínimo 12 px)')
                return self._json(medir_ancora(int(dados['n']), box))
            if caminho == '/api/tarefa':
                acao = dados['acao']
                if acao not in ACOES:
                    return self._erro(f'ação desconhecida: {acao}')
                return self._json(iniciar_tarefa(acao, int(dados['n']),
                                                 dados.get('box'), dados.get('modo')))
            if caminho == '/api/camera/sondar':
                # a ponte escolhe o nome sozinha: ela é quem sabe quais fotos
                # têm homônima e quais estão em disco
                return self._json(ponte('sondar', timeout=900))
            if caminho == '/api/camera/importar':
                escolhidas = dados.get('escolhidas') or []
                if not escolhidas:
                    return self._erro('nenhuma foto selecionada')
                return self._json(iniciar_importacao(escolhidas))
            return self._erro('rota desconhecida', 404)
        except ConnectionError as e:
            return self._erro(e, 503)
        except RuntimeError as e:
            return self._erro(e, 409)
        except FileNotFoundError as e:
            return self._erro(e, 404)
        except Exception as e:  # noqa: BLE001
            return self._erro(f'{type(e).__name__}: {e}', 500)

    # -- arquivos

    def _seguro(self, caminho):
        alvo = (BASE / caminho).resolve()
        if not str(alvo).startswith(str(BASE.resolve())) or not alvo.is_file():
            raise FileNotFoundError(caminho)
        return alvo

    def _estatico(self, alvo):
        # Os arquivos da página vêm junto do código: se sumiram, não é pedido
        # inválido — é o servidor rodando de uma pasta que já não existe, o que
        # acontece ao apagar ou mover o projeto com o processo no ar. Um
        # `{"erro": "interface/index.html"}` seco não diria nada disso.
        if not ESTATICO.is_dir():
            return self._envia(
                f'A pasta interface/ não existe em {BASE}.\n\n'
                f'O servidor foi iniciado de um diretório que foi apagado ou '
                f'movido depois? Encerre este processo e suba de novo a partir '
                f'da pasta atual do projeto.\n',
                'text/plain; charset=utf-8', codigo=503)
        alvo = self._seguro(alvo.relative_to(BASE))
        tipo = mimetypes.guess_type(alvo.name)[0] or 'application/octet-stream'
        self._envia(alvo.read_bytes(), tipo, cabecalhos={'Cache-Control': 'no-store'})

    def _arquivo(self, rel):
        alvo = self._seguro(rel)
        tipo = mimetypes.guess_type(alvo.name)[0] or 'application/octet-stream'
        self._envia(alvo.read_bytes(), tipo,
                    cabecalhos={'Cache-Control': 'public, max-age=31536000'})

    def _miniatura_camera(self, id_, nome, versao='0', lado=224):
        """A miniatura de uma foto que ainda está na câmera.

        Se a foto já foi importada, o `.128` está em disco e a ponte devolve o
        local — nem encosta na câmera. As novas custam 32 KB pelo USB, contra os
        16 MB do RAW.
        """
        if not re.match(r'^IMG_\d{4}$', nome):
            raise FileNotFoundError(f'nome inválido: {nome}')
        CACHE.mkdir(exist_ok=True)
        seguro = re.sub(r'[^A-Za-z0-9]+', '', versao)[:16] or '0'
        destino = CACHE / f'cam_{id_:03d}_{nome}_{seguro}.png'
        if not destino.exists():
            r = ponte('miniatura', timeout=120, id=id_, nome=nome)
            im = miniatura_128(base64.b64decode(r['dados']))
            im.resize((lado, lado), Image.LANCZOS).save(destino)
        self._envia(destino.read_bytes(), 'image/png',
                    cabecalhos={'Cache-Control': 'public, max-age=86400'})

    def _miniatura(self, n, largura=280):
        origem = jpg_de(n)
        if origem is None:
            raise FileNotFoundError(f'sem JPEG da foto {n} — rode o converter.py')
        CACHE.mkdir(exist_ok=True)
        destino = CACHE / f'min_{n:03d}_{int(origem.stat().st_mtime)}.jpg'
        if not destino.exists():
            with Image.open(origem) as im:
                im = im.convert('RGB')
                im.thumbnail((largura, largura), Image.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, 'JPEG', quality=82)
            destino.write_bytes(buf.getvalue())
        self._envia(destino.read_bytes(), 'image/jpeg',
                    cabecalhos={'Cache-Control': 'public, max-age=86400'})


class Servidor(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    ap = argparse.ArgumentParser()
    # a porta do ambiente permite subir uma segunda instância sem brigar com a
    # que já estiver ocupando a 8765
    ap.add_argument('--porta', type=int, default=int(os.environ.get('PORT') or 8765))
    ap.add_argument('--sem-navegador', action='store_true')
    args = ap.parse_args()

    fotos = numero_das_fotos()
    prontas = sum(1 for n in fotos if estado(n)['vistas'])
    url = f'http://localhost:{args.porta}/'
    print(f'{len(fotos)} fotos, {prontas} com campo de luz extraído')
    print(f'-> {url}   (ctrl-c para encerrar)')

    if not args.sem_navegador:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    with Servidor(('127.0.0.1', args.porta), Handler) as srv:
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print('\nencerrado')
    return 0


if __name__ == '__main__':
    sys.exit(main())
