#!/usr/bin/env python3
"""
Importa fotos de Lytro que já estão no disco, sem passar pela câmera.

Serve para restaurar um backup, receber arquivos de outra pessoa ou processar
uma pasta antiga. Copia para `fotos/` com a nomenclatura que o pipeline espera.

O que cada foto precisa:

    IMG_0001.RAW    o sensor bruto, ~16 MB
    IMG_0001.TXT    os metadados, obrigatórios
    IMG_0001.128    a miniatura, opcional

**O `.TXT` não é dispensável.** Dele saem o balanço de branco, a matriz de cor e
a gama da revelação, e o zoom/foco que escolhem qual calibração usar. Um `.RAW`
sozinho não tem como ser reveleado.

Arquivos `.lfp` do Lytro Desktop são outro formato, empacotado, e este script
não os abre.

Uso:
    importar_disco.py <pasta-ou-arquivo> [...] [--mover] [--simular] [--converter]

Por padrão copia, nunca move: o original fica onde está.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

CODIGO = Path(__file__).resolve().parent
BASE = CODIGO.parent
FOTOS = BASE / 'fotos'

RAW_MINIMO = 16_000_000        # o mesmo limiar do importador da câmera
EXTRAS = ('.TXT', '.128')


def le_metadados(txt):
    """Confere que o .TXT é mesmo metadado de Lytro, e devolve zoom/foco.

    Alguns .TXT têm preenchimento depois do JSON; lê só o primeiro objeto.
    """
    t = txt.read_text(errors='replace')
    if '{' not in t:
        raise ValueError('não parece JSON')
    m = json.JSONDecoder().raw_decode(t[t.index('{'):])[0]
    lente = m['master']['picture']['frameArray'][0]['frame']['metadata']['devices']['lens']
    return lente['zoomStep'], lente['focusStep']


def assinatura(caminho):
    """Tamanho e nome original, sem extensão e sem o prefixo foto_NNN.

    Comparar com extensão de um lado e sem do outro faria a detecção de
    duplicata nunca casar — e reimportar tudo a cada execução.
    """
    stem = caminho.stem
    m = re.match(r'foto_\d+_(.+)', stem)
    return (caminho.stat().st_size, m.group(1) if m else stem)


def ja_usados():
    """Números de foto ocupados em fotos/, e as assinaturas do que já entrou."""
    numeros, assinaturas = set(), {}
    for f in FOTOS.glob('foto_*.RAW'):
        m = re.match(r'foto_(\d+)_', f.name)
        if m:
            numeros.add(int(m.group(1)))
            assinaturas[assinatura(f)] = f.name
    return numeros, assinaturas


def candidatos(caminhos):
    """Todos os .RAW sob os caminhos dados, sem repetir."""
    achados = []
    for c in caminhos:
        p = Path(c).expanduser()
        if not p.exists():
            print(f'  ignorado (não existe): {p}')
            continue
        achados.extend([p] if p.is_file() and p.suffix.upper() == '.RAW'
                       else sorted(p.rglob('*.RAW')))
    vistos, unicos = set(), []
    for f in achados:
        r = f.resolve()
        if r not in vistos:
            vistos.add(r)
            unicos.append(f)
    return unicos


def nome_destino(raw, numeros):
    """Mantém a numeração se o arquivo já vier nomeado e o número estiver livre.

    Restaurar um backup não deve renumerar as fotos à toa: os números aparecem
    na documentação, nos nomes das saídas e na memória de quem trabalhou nelas.
    """
    m = re.match(r'foto_(\d+)_(.+)', raw.stem)
    if m and int(m.group(1)) not in numeros:
        n = int(m.group(1))
        return n, f'foto_{n:03d}_{m.group(2)}'
    n = next(i for i in range(1000) if i not in numeros)
    sufixo = m.group(2) if m else raw.stem
    return n, f'foto_{n:03d}_{sufixo}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('caminhos', nargs='+', help='pastas ou arquivos .RAW')
    ap.add_argument('--mover', action='store_true',
                    help='move em vez de copiar (o original sai do lugar)')
    ap.add_argument('--simular', action='store_true', help='só mostra o que faria')
    ap.add_argument('--converter', action='store_true',
                    help='revela em JPEG ao final')
    args = ap.parse_args()

    FOTOS.mkdir(exist_ok=True)
    numeros, assinaturas = ja_usados()
    raws = candidatos(args.caminhos)
    if not raws:
        print('nenhum .RAW encontrado nos caminhos dados.')
        print('Se os arquivos forem .lfp do Lytro Desktop, este script não os abre.')
        return 1

    print(f'{len(raws)} arquivo(s) .RAW encontrado(s)\n')
    entraram = pulados = recusados = 0

    for raw in raws:
        txt = raw.with_suffix('.TXT')
        rotulo = raw.name

        if not txt.exists():
            print(f'  RECUSADO  {rotulo}: falta o {txt.name}, sem ele não dá para revelar')
            recusados += 1
            continue
        try:
            le_metadados(txt)
        except Exception as e:
            print(f'  RECUSADO  {rotulo}: o .TXT não é metadado de Lytro ({e})')
            recusados += 1
            continue

        tam = raw.stat().st_size
        if tam < RAW_MINIMO:
            print(f'  RECUSADO  {rotulo}: {tam} bytes, menor que um RAW completo '
                  f'(transferência incompleta?)')
            recusados += 1
            continue

        # mesma assinatura já em fotos/ = mesma foto, provavelmente
        chave = assinatura(raw)
        if chave in assinaturas:
            print(f'  pulado    {rotulo}: já está como {assinaturas[chave]}')
            pulados += 1
            continue

        n, destino = nome_destino(raw, numeros)
        acao = 'moveria' if args.mover else 'copiaria'
        if args.simular:
            print(f'  {acao:9} {rotulo}  ->  foto_{n:03d}')
            numeros.add(n)
            assinaturas[chave] = f'{destino}.RAW'
            entraram += 1
            continue

        op = shutil.move if args.mover else shutil.copy2
        op(str(raw), FOTOS / f'{destino}.RAW')
        levados = ['.RAW']
        for ext in EXTRAS:
            extra = raw.with_suffix(ext)
            if extra.exists():
                op(str(extra), FOTOS / f'{destino}{ext}')
                levados.append(ext)
        numeros.add(n)
        assinaturas[chave] = f'{destino}.RAW'
        entraram += 1
        print(f'  ok        {rotulo}  ->  {destino}  ({" ".join(levados)})')

    print()
    verbo = 'seriam importada(s)' if args.simular else 'importada(s)'
    print(f'{entraram} {verbo}, {pulados} já existiam, {recusados} recusada(s)')

    if entraram and args.converter and not args.simular:
        print('\nrevelando em JPEG...')
        subprocess.run([sys.executable, str(CODIGO / 'converter.py')], cwd=BASE)
    elif entraram and not args.simular:
        print('Para revelar em JPEG:  ./.venv/bin/python codigo/converter.py')
        print('Depois abra a interface e extraia o campo de luz.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
