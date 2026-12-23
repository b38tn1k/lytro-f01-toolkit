'use strict';

// Estado da página. `ancora` é em coordenadas da vista (370x325), que é o que
// os scripts esperam — a conversão do mouse acontece só na hora da seleção.
const S = {
  fotos: [],
  atual: null,      // detalhe da foto aberta
  ancora: null,     // [x0,y0,x1,y1]
  medida: null,     // resposta de /api/ancora
  tarefa: null,
  soProntas: false,
  camera: null,     // estado da ponte
  cam: null,        // lista da câmera e seleção, quando a tela está aberta
};

const $ = (s, r = document) => r.querySelector(s);
const el = (tag, props = {}, ...filhos) => {
  const n = Object.assign(document.createElement(tag), props);
  for (const f of filhos.flat()) if (f != null) n.append(f);
  return n;
};

async function api(rota, corpo) {
  const r = await fetch(rota, corpo ? {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(corpo),
  } : undefined);
  const dados = await r.json();
  if (!r.ok) throw new Error(dados.erro || r.statusText);
  return dados;
}

// ------------------------------------------------------------- galeria ---

async function carregarGaleria() {
  const { fotos } = await api('/api/fotos');
  S.fotos = fotos;
  const prontas = fotos.filter((f) => f.vistas).length;
  $('#resumo').textContent =
    `${fotos.length} photo${fotos.length === 1 ? '' : 's'} · ${prontas} processed`;
  desenharGaleria();
}

function desenharGaleria() {
  const grade = $('#grade');
  grade.textContent = '';
  for (const f of S.fotos) {
    if (S.soProntas && !f.vistas) continue;
    const cartao = el('button', {
      type: 'button',
      className: 'cartao' + (S.atual && S.atual.n === f.n ? ' ativo' : ''),
      onclick: () => abrir(f.n),
    });
    cartao.append(
      el('img', { src: `/miniatura/${f.n}?v=${f.versao}`, loading: 'lazy', alt: `Photo ${f.n}` }),
      el('span', { className: 'num', textContent: String(f.n).padStart(3, '0') }),
      el('span', { className: 'pontos' },
        el('span', { className: 'ponto' + (f.vistas ? ' on' : ''), title: 'Light field' }),
        el('span', { className: 'ponto' + (f.tem_paralaxe || f.tem_orbital || f.tem_combinado ? ' on' : ''), title: 'Animations' }),
        el('span', { className: 'ponto prof' + (f.tem_profundidade ? ' on' : ''), title: 'Depth map' })),
    );
    grade.append(cartao);
  }
}

// ------------------------------------------------------------- detalhe ---

async function abrir(n) {
  S.atual = await api(`/api/foto/${n}`);
  S.ancora = null;
  S.medida = null;
  desenharGaleria();
  desenharDetalhe();
}

async function recarregar() {
  if (S.atual) {
    const n = S.atual.n;
    S.atual = await api(`/api/foto/${n}`);
    desenharDetalhe();
  }
  await carregarGaleria();
}

function desenharDetalhe() {
  const d = S.atual;
  const alvo = $('#detalhe');
  alvo.textContent = '';

  alvo.append(el('div', { className: 'titulo' },
    el('h2', { textContent: `Photo ${String(d.n).padStart(3, '0')}` }),
    el('span', {
      className: 'sub',
      textContent: d.vistas
        ? `${d.vistas} views · ${d.larg}×${d.alt} px` + (d.faixa
          ? ` · depth from ${d.faixa.longe.toFixed(2)} to ${d.faixa.perto.toFixed(2)} (separation ${d.faixa.separacao.toFixed(2)})`
          : '')
        : 'RAW file ready for light field extraction',
    })));

  alvo.append(d.vistas ? blocoTrabalho(d) : blocoExtrair(d));
}

// -- foto ainda sem vistas

function blocoExtrair(d) {
  const caixa = el('div', { className: 'blocos' });

  caixa.append(el('div', { className: 'bloco' },
    el('h3', { textContent: 'Preview' }),
    d.jpg ? el('img', { src: d.jpg, style: 'width:520px;max-width:100%;border-radius:4px' })
          : el('p', { className: 'dica', textContent: 'No JPEG available. Run converter.py.' })));

  const botao = el('button', { className: 'principal', onclick: () => rodar('campo') });
  botao.append('Extract light field', el('span', { className: 'custo', textContent: '  ~2 min' }));

  caixa.append(el('div', { className: 'bloco' },
    el('h3', { textContent: 'Next step' }),
    el('div', { className: 'acoes' }, botao),
    el('p', {
      className: 'dica',
      textContent: 'Extract 49 viewpoints and 17 focus planes. The first photo at each calibration setting takes about four extra minutes. Later edits reuse the saved views.',

    })));

  return caixa;
}

// -- foto com vistas: âncora + ações

function blocoTrabalho(d) {
  const raiz = el('div');
  raiz.append(el('div', { className: 'blocos' }, blocoAncora(d), blocoRefoco(d)));
  raiz.append(blocoAcoes(d));
  raiz.append(blocoSaidas(d));
  raiz.append(el('div', { className: 'nota' },
    el('b', { textContent: 'Views are ready. ' }),
    'Changing the anchor or animation only rebuilds the GIF. Anchor the background to make the camera appear to orbit a distant object.'));

  return raiz;
}

function blocoAncora(d) {
  const bloco = el('div', { className: 'bloco' });
  bloco.append(el('h3', { textContent: 'Anchor' }));

  const palco = el('div', { className: 'palco' });
  const img = el('img', { src: d.centro, alt: 'Center view', draggable: false });
  const caixa = el('div', { className: 'caixa', style: 'display:none' });
  palco.append(img, caixa);
  bloco.append(palco);

  bloco.append(el('p', {
    className: 'dica',
    textContent: 'Drag a box around a sharp edge or texture to keep it steady during playback.',

  }));

  const veredito = el('div', { className: 'veredito medindo', id: 'veredito' });
  veredito.textContent = 'Using the center third by default.';
  bloco.append(veredito);

  // conversão de tela para coordenadas da vista
  const escala = () => d.larg / img.clientWidth;
  let inicio = null;

  const posicao = (ev) => {
    const r = img.getBoundingClientRect();
    const k = escala();
    return [
      Math.max(0, Math.min(d.larg, Math.round((ev.clientX - r.left) * k))),
      Math.max(0, Math.min(d.alt, Math.round((ev.clientY - r.top) * k))),
    ];
  };

  const pintar = (box) => {
    const x = 100 / d.larg, y = 100 / d.alt;
    Object.assign(caixa.style, {
      display: 'block',
      left: `${box[0] * x}%`, top: `${box[1] * y}%`,
      width: `${(box[2] - box[0]) * x}%`, height: `${(box[3] - box[1]) * y}%`,
    });
  };

  palco.addEventListener('pointerdown', (ev) => {
    ev.preventDefault();
    palco.setPointerCapture(ev.pointerId);
    inicio = posicao(ev);
  });

  palco.addEventListener('pointermove', (ev) => {
    if (!inicio) return;
    const fim = posicao(ev);
    S.ancora = [Math.min(inicio[0], fim[0]), Math.min(inicio[1], fim[1]),
                Math.max(inicio[0], fim[0]), Math.max(inicio[1], fim[1])];
    pintar(S.ancora);
  });

  palco.addEventListener('pointerup', () => {
    if (!inicio) return;
    inicio = null;
    if (S.ancora && S.ancora[2] - S.ancora[0] >= 12 && S.ancora[3] - S.ancora[1] >= 12) {
      medir();
    } else {
      S.ancora = null;
      S.medida = null;
      caixa.style.display = 'none';
      atualizarVeredito();
    }
  });

  if (S.ancora) { pintar(S.ancora); }
  queueMicrotask(atualizarVeredito);
  return bloco;
}

async function medir() {
  S.medida = null;
  atualizarVeredito('medindo');
  try {
    S.medida = await api('/api/ancora', { n: S.atual.n, box: S.ancora });
  } catch (e) {
    S.medida = { veredito: 'ruim', mensagem: String(e.message), erro: true };
  }
  atualizarVeredito();
  desenharAcoes();
}

function atualizarVeredito(forcado) {
  const v = $('#veredito');
  if (!v) return;
  if (forcado === 'medindo' || (S.ancora && !S.medida)) {
    v.className = 'veredito medindo';
    v.textContent = 'Checking anchor…';
    return;
  }
  if (!S.ancora) {
    v.className = 'veredito medindo';
    v.textContent = 'Using the center third by default.';
    return;
  }
  const m = S.medida;
  v.className = `veredito ${m.veredito}`;
  v.textContent = '';
  v.append(el('div', { textContent: m.mensagem }));
  if (!m.erro) {
    v.append(el('div', {
      className: 'nums',
      textContent: `correlation ${m.corr.toFixed(2)} (h ${m.corr_h.toFixed(2)}, v ${m.corr_v.toFixed(2)}) · `
        + `anchor moves ${m.varredura.toFixed(1)} px between outer views · `
        + `box ${S.ancora.join(',')}`,
    }));
  }
}

function blocoRefoco(d) {
  if (!d.refoco.length) return null;
  const bloco = el('div', { className: 'bloco refoco-palco' });
  bloco.append(el('h3', { textContent: 'Refocus' }));

  const img = el('img', { src: d.refoco[Math.floor(d.refoco.length / 2)].url, alt: 'Focus plane' });
  const rotulo = el('span', { textContent: d.refoco[Math.floor(d.refoco.length / 2)].s.toFixed(1) });
  const faixa = el('input', {
    type: 'range', min: 0, max: d.refoco.length - 1,
    value: Math.floor(d.refoco.length / 2), step: 1,
    oninput: (ev) => {
      const p = d.refoco[ev.target.value];
      img.src = p.url;
      rotulo.textContent = (p.s >= 0 ? '+' : '') + p.s.toFixed(1);
    },
  });

  // O controle percorre `s` do menor para o maior, e `s` positivo é perto: no
  // extremo -0,8 da foto 40 os livros estão nítidos e o dedo é um borrão, no
  // +0,8 é o contrário. Logo a esquerda é o fundo, não o primeiro plano.
  faixa.setAttribute('aria-label', 'Focus plane');
  bloco.append(img, el('div', { className: 'refoco-controle' },
    el('span', { textContent: 'Far' }), faixa,
    el('span', { textContent: 'Near' }), rotulo));
  bloco.append(el('p', {
    className: 'dica',

    textContent: 'Drag the slider to explore the saved focus planes.',

  }));
  return bloco;
}

function blocoAcoes(d) {
  const bloco = el('div', { className: 'bloco', id: 'bloco-acoes' });
  bloco.append(el('h3', { textContent: 'Generate' }));
  bloco.append(el('div', { className: 'acoes', id: 'acoes' }));
  queueMicrotask(desenharAcoes);
  return bloco;
}

function desenharAcoes() {
  const alvo = $('#acoes');
  if (!alvo) return;
  alvo.textContent = '';

  const ocupado = S.tarefa && S.tarefa.ativa;
  const ruim = S.medida && S.medida.veredito === 'ruim';

  // a nuvem lê profundidade.npy e confianca.png, então depende do mapa
  const semProfundidade = !(S.atual && S.atual.tem_profundidade);

  const botao = (acao, texto, custo, usaAncora) => {
    const b = el('button', {
      className: acao === 'lateral' ? 'principal' : '',
      disabled: !!ocupado || (acao === 'nuvem' && semProfundidade),
      title: acao === 'nuvem' && semProfundidade
        ? 'Generate a depth map first' : '',
      onclick: () => {
        if (usaAncora && ruim
            && !confirm('This anchor may drift. Generate the animation anyway?')) return;

        rodar(acao);
      },
    });
    b.append(texto, el('span', { className: 'custo', textContent: `  ${custo}` }));
    if (usaAncora && ruim) b.title = 'This anchor may drift';
    return b;
  };

  const modos = [['lateral', 'Side-to-side parallax'], ['orbital', 'Orbit'],
                 ['foco', 'Focus sweep'], ['combinado', 'Parallax + focus']];
  const seletor = el('select', {
    id: 'modo-video', title: 'Choose an animation to export',
    onchange: (ev) => { S.modoVideo = ev.target.value; },
  }, modos.map(([v, r]) => el('option', { value: v, textContent: r,
                                          selected: v === (S.modoVideo || 'lateral') })));

  alvo.append(
    botao('lateral', 'Side-to-side parallax', '~20 s', true),
    botao('orbital', 'Orbit', '~40 s', true),
    botao('profundidade', 'Depth map', '~10 s', false),
    botao('nuvem', '3D point cloud', '~5 s', false),
    botao('campo', 'Re-extract light field', '~2 min', false),
    el('span', { className: 'grupo-video' },
       botao('video', 'Export video', '~30 s', true), seletor),
  );

  alvo.append(el('p', {
    className: 'dica',
    style: 'width:100%;margin-top:2px',
    textContent: 'Video export saves 96 PNG frames and a lossless MOV for editing. The browser shows the H.264 preview when available.',

  }));
}

function blocoSaidas(d) {
  const itens = [
    ['lateral', 'Side-to-side parallax'],
    ['orbital', 'Orbit'],
    ['refoco', 'Focus sweep'],
    ['profundidade', 'Depth (warmer colors are closer)'],
    ['confianca', 'Depth confidence'],
    ['nuvem', 'Point cloud'],
    // já não se geram pela página; aparecem só onde foram gerados antes
    ['combinado', 'Parallax + focus (legacy)'],
    ['paralaxe', 'Stepped parallax (legacy)'],
  ].filter(([k]) => d.saidas[k]);

  const videos = Object.entries(d.videos || {});
  if (!itens.length && !videos.length) return null;

  const bloco = el('div', { className: 'bloco', style: 'margin-top:24px' });

  if (videos.length) {
    bloco.append(el('h3', { textContent: 'Video exports' }));
    bloco.append(el('div', { className: 'saidas' }, videos.map(([k, url]) =>
      el('figure', { className: 'saida', style: 'margin:0' },
        el('video', { src: url, controls: true, loop: true, muted: true,
                      autoplay: true, playsInline: true }),
        el('figcaption', { textContent: `${actionName(k)} · H.264 · lossless PNGs in ${k}_quadros/` })))));
  }

  if (d.ply) {
    bloco.append(el('p', { className: 'dica', style: 'margin:6px 0 0' },
      el('a', { href: d.ply, download: `foto_${String(d.n).padStart(3,'0')}_nuvem.ply`,
                style: 'color:var(--acento)', textContent: 'Download point cloud (.ply)' }),
      ' — Open in MeshLab, CloudCompare or Blender. Distances are in meters and assume a focal plane of 0.40 m.'));

  }

  if (itens.length) {
    bloco.append(el('h3', { textContent: 'Results', style: 'margin-top:20px' }));
    bloco.append(el('div', { className: 'saidas' }, itens.map(([k, rotulo]) =>
      el('figure', { className: 'saida', style: 'margin:0' },
        el('img', { src: d.saidas[k], alt: rotulo, loading: 'lazy' }),
        el('figcaption', { textContent: rotulo })))));
  }
  return bloco;
}

// Linux USB imports use the local read-only helper.
function abrirCamera() {
  S.atual = null;
  desenharGaleria();
  $('#detalhe').replaceChildren(
    el('h2', {textContent: 'Import photos over USB'}),
    el('p', {}, 'Connect the camera and turn it on. Open Terminal in the toolkit folder and run one of these commands.'),
    el('p', {}, el('code', {}, './linux/lytro-import'), ' — copy the latest photo.'),
    el('p', {}, el('code', {}, './linux/lytro-import --all'), ' — copy all remaining photos.'),
    el('p', {}, 'Leave the camera connected until the command finishes. The originals stay on the camera.'),
    el('button', {onclick: () => location.reload()}, 'Refresh gallery'));
}
const actionName = k => ({campo:'Light field', lateral:'Side-to-side parallax', orbital:'Orbit',
  foco:'Focus sweep', combinado:'Parallax + focus', profundidade:'Depth map', nuvem:'Point cloud',
  video:'Video export', importar:'Import'}[k] || k);

// ------------------------------------------------------------- tarefas ---

async function rodar(acao) {
  try {
    S.tarefa = await api('/api/tarefa', {
      n: S.atual.n, acao, box: S.ancora,
      modo: acao === 'video' ? (S.modoVideo || 'lateral') : undefined,
    });
  } catch (e) {
    alert(e.message);
    return;
  }
  mostrarConsole();
  desenharAcoes();
  acompanhar();
}

let timer = null;

async function acompanhar() {
  clearTimeout(timer);
  const t = await api('/api/tarefa');
  S.tarefa = t;
  if (!t.acao) return;

  // numa importação o `n` é a contagem de fotos, não o número de uma delas
  const alvo = t.acao === 'importar' ? t.comando : `Photo ${String(t.n).padStart(3, '0')}`;
  $('#console-titulo').textContent = t.ativa
    ? `${actionName(t.acao)} · ${alvo} · ${t.segundos.toFixed(0)} s`
    : `${actionName(t.acao)} · ${alvo} · ${t.codigo === 0 ? 'completed' : 'failed'} in ${t.segundos.toFixed(0)} s`;

  const log = $('#console-log');
  const grudado = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
  log.textContent = t.linhas.join('\n');
  if (grudado) log.scrollTop = log.scrollHeight;

  if (t.ativa) {
    timer = setTimeout(acompanhar, 1000);
  } else if (t.acao === 'importar') {
    // as fotos que chegaram agora contam como já baixadas, e a galeria ganhou
    // entradas novas
    await carregarGaleria();
    await abrirCamera();
  } else {
    desenharAcoes();
    await recarregar();
  }
}

function mostrarConsole() {
  $('#console').classList.remove('oculto', 'recolhido');
}

// -------------------------------------------------------------- arranque ---

$('#console-fechar').onclick = () => $('#console').classList.toggle('recolhido');
$('#so-prontas').onchange = (ev) => { S.soProntas = ev.target.checked; desenharGaleria(); };
// o navegador restaura o estado do checkbox num reload sem disparar onchange,
// e a página abriria filtrando o contrário do que a caixa mostra
S.soProntas = $('#so-prontas').checked;
$('#abrir-camera').onclick = abrirCamera;

carregarGaleria().then(async () => {
  const first = S.fotos.find(f => !S.soProntas || f.vistas);
  if (first) await abrir(first.n);
  else $('.vazio').textContent = S.fotos.length
    ? 'Clear the filter to see unprocessed photos.'
    : 'Your library is empty. Open the USB import guide to get started.';
  await acompanhar();
}).catch(err => { $('#detalhe').textContent = err.message; });
