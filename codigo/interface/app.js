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
    `${fotos.length} fotos · ${prontas} com campo de luz extraído`;
  desenharGaleria();
}

function desenharGaleria() {
  const grade = $('#grade');
  grade.textContent = '';
  for (const f of S.fotos) {
    if (S.soProntas && !f.vistas) continue;
    const cartao = el('div', {
      className: 'cartao' + (S.atual && S.atual.n === f.n ? ' ativo' : ''),
      onclick: () => abrir(f.n),
    });
    cartao.append(
      el('img', { src: `/miniatura/${f.n}?v=${f.versao}`, loading: 'lazy', alt: `foto ${f.n}` }),
      el('span', { className: 'num', textContent: String(f.n).padStart(3, '0') }),
      el('span', { className: 'pontos' },
        el('span', { className: 'ponto' + (f.vistas ? ' on' : ''), title: 'campo de luz' }),
        el('span', { className: 'ponto' + (f.tem_paralaxe || f.tem_orbital || f.tem_combinado ? ' on' : ''), title: 'animações' }),
        el('span', { className: 'ponto prof' + (f.tem_profundidade ? ' on' : ''), title: 'profundidade' })),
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
    el('h2', { textContent: `foto ${String(d.n).padStart(3, '0')}` }),
    el('span', {
      className: 'sub',
      textContent: d.vistas
        ? `${d.vistas} vistas · ${d.larg}×${d.alt} px` + (d.faixa
          ? ` · profundidade de ${d.faixa.longe.toFixed(2)} a ${d.faixa.perto.toFixed(2)} (separação ${d.faixa.separacao.toFixed(2)})`
          : '')
        : 'dados brutos prontos, campo de luz ainda não extraído',
    })));

  alvo.append(d.vistas ? blocoTrabalho(d) : blocoExtrair(d));
}

// -- foto ainda sem vistas

function blocoExtrair(d) {
  const caixa = el('div', { className: 'blocos' });

  caixa.append(el('div', { className: 'bloco' },
    el('h3', { textContent: 'revelado' }),
    d.jpg ? el('img', { src: d.jpg, style: 'width:520px;max-width:100%;border-radius:4px' })
          : el('p', { className: 'dica', textContent: 'sem JPEG — rode o converter.py' })));

  const botao = el('button', { className: 'principal', onclick: () => rodar('campo') });
  botao.append('Extrair campo de luz', el('span', { className: 'custo', textContent: '  ~2 min' }));

  caixa.append(el('div', { className: 'bloco' },
    el('h3', { textContent: 'próximo passo' }),
    el('div', { className: 'acoes' }, botao),
    el('p', {
      className: 'dica',
      textContent: 'Gera as 49 sub-aberturas e os 17 planos de refoco. É a única '
        + 'etapa cara: tudo depois disso lê as vistas e custa segundos. A primeira '
        + 'foto de cada calibração leva uns 4 min a mais, que ficam em cache.',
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
    el('b', { textContent: 'As vistas já estão prontas. ' }),
    'Trocar a âncora, a faixa de foco ou o tipo de animação não reextrai nada — '
    + 'só regera o GIF, em segundos. Vale experimentar âncoras diferentes: '
    + 'ancorar no fundo em vez do primeiro plano inverte a sensação, e parece '
    + 'que a câmera orbita o objeto distante.'));
  return raiz;
}

function blocoAncora(d) {
  const bloco = el('div', { className: 'bloco' });
  bloco.append(el('h3', { textContent: 'âncora — arraste sobre a vista central' }));

  const palco = el('div', { className: 'palco' });
  const img = el('img', { src: d.centro, alt: 'vista central', draggable: false });
  const caixa = el('div', { className: 'caixa', style: 'display:none' });
  palco.append(img, caixa);
  bloco.append(palco);

  bloco.append(el('p', {
    className: 'dica',
    textContent: 'A âncora é a região que fica parada na animação. Ancore numa '
      + 'borda ou em algo com textura — superfície lisa faz o alinhamento '
      + 'escorregar. A medida abaixo confirma antes de processar.',
  }));

  const veredito = el('div', { className: 'veredito medindo', id: 'veredito' });
  veredito.textContent = 'Nenhuma âncora selecionada. Sem ela, as ações usam o terço central da imagem.';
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
    const k = 1 / escala();
    Object.assign(caixa.style, {
      display: 'block',
      left: `${box[0] * k}px`, top: `${box[1] * k}px`,
      width: `${(box[2] - box[0]) * k}px`, height: `${(box[3] - box[1]) * k}px`,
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
    v.textContent = 'medindo a âncora…';
    return;
  }
  if (!S.ancora) {
    v.className = 'veredito medindo';
    v.textContent = 'Nenhuma âncora selecionada. Sem ela, as ações usam o terço central da imagem.';
    return;
  }
  const m = S.medida;
  v.className = `veredito ${m.veredito}`;
  v.textContent = '';
  v.append(el('div', { textContent: m.mensagem }));
  if (!m.erro) {
    v.append(el('div', {
      className: 'nums',
      textContent: `correlação ${m.corr.toFixed(2)} (h ${m.corr_h.toFixed(2)}, v ${m.corr_v.toFixed(2)}) · `
        + `a âncora varre ${m.varredura.toFixed(1)} px entre as vistas extremas · `
        + `caixa ${S.ancora.join(',')}`,
    }));
  }
}

function blocoRefoco(d) {
  if (!d.refoco.length) return null;
  const bloco = el('div', { className: 'bloco refoco-palco' });
  bloco.append(el('h3', { textContent: 'refoco — os planos já calculados' }));

  const img = el('img', { src: d.refoco[Math.floor(d.refoco.length / 2)].url, alt: 'plano de foco' });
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
  bloco.append(img, el('div', { className: 'refoco-controle' },
    el('span', { textContent: 'longe' }), faixa,
    el('span', { textContent: 'perto' }), rotulo));
  bloco.append(el('p', {
    className: 'dica',
    style: 'width:352px',
    textContent: 'Arraste para percorrer os planos. São imagens já gravadas — o '
      + 'movimento é instantâneo e mostra a faixa de profundidade que a cena tem.',
  }));
  return bloco;
}

function blocoAcoes(d) {
  const bloco = el('div', { className: 'bloco', id: 'bloco-acoes' });
  bloco.append(el('h3', { textContent: 'gerar' }));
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
        ? 'gere o mapa de profundidade primeiro' : '',
      onclick: () => {
        if (usaAncora && ruim
            && !confirm('A âncora selecionada tem correlação baixa e o alinhamento '
                        + 'provavelmente vai escorregar. Gerar mesmo assim?')) return;
        rodar(acao);
      },
    });
    b.append(texto, el('span', { className: 'custo', textContent: `  ${custo}` }));
    if (usaAncora && ruim) b.title = 'a âncora atual não deve segurar o alinhamento';
    return b;
  };

  const modos = [['lateral', 'paralaxe lateral'], ['orbital', 'órbita'],
                 ['foco', 'varredura de foco'], ['combinado', 'paralaxe + foco']];
  const seletor = el('select', {
    id: 'modo-video', title: 'qual animação vira vídeo',
    onchange: (ev) => { S.modoVideo = ev.target.value; },
  }, modos.map(([v, r]) => el('option', { value: v, textContent: r,
                                          selected: v === (S.modoVideo || 'lateral') })));

  alvo.append(
    botao('lateral', 'Paralaxe lateral', '~20 s', true),
    botao('orbital', 'Órbita', '~40 s', true),
    botao('profundidade', 'Mapa de profundidade', '~10 s', false),
    botao('nuvem', 'Nuvem de pontos 3D', '~5 s', false),
    botao('campo', 'Reextrair campo', '~2 min', false),
    el('span', { className: 'grupo-video' },
       botao('video', 'Mestre de vídeo', '~30 s', true), seletor),
  );

  alvo.append(el('p', {
    className: 'dica',
    style: 'width:100%;margin-top:2px',
    textContent: 'O mestre de vídeo grava 96 quadros PNG e um .mov sem perdas em '
      + 'lateral_quadros/ — para edição ou upscaler, onde o GIF não serve. Não '
      + 'aparece nos resultados abaixo porque o navegador não decodifica esse codec.'
      + (S.ancora ? '' : ' Sem âncora selecionada, tudo usa o terço central da imagem.'),
  }));
}

function blocoSaidas(d) {
  const itens = [
    ['lateral', 'paralaxe lateral'],
    ['orbital', 'órbita'],
    ['refoco', 'varredura de foco'],
    ['profundidade', 'profundidade (quente = perto)'],
    ['confianca', 'confiança da medida'],
    ['nuvem', 'nuvem de pontos'],
    // já não se geram pela página; aparecem só onde foram gerados antes
    ['combinado', 'paralaxe + foco (versão anterior)'],
    ['paralaxe', 'paralaxe em degraus (versão anterior)'],
  ].filter(([k]) => d.saidas[k]);

  const videos = Object.entries(d.videos || {});
  if (!itens.length && !videos.length) return null;

  const bloco = el('div', { className: 'bloco', style: 'margin-top:24px' });

  if (videos.length) {
    bloco.append(el('h3', { textContent: 'mestres de vídeo' }));
    bloco.append(el('div', { className: 'saidas' }, videos.map(([k, url]) =>
      el('figure', { className: 'saida', style: 'margin:0' },
        el('video', { src: url, controls: true, loop: true, muted: true,
                      autoplay: true, playsInline: true }),
        el('figcaption', { textContent: `${k} · H.264 · os PNG sem perdas em ${k}_quadros/` })))));
  }

  if (d.ply) {
    bloco.append(el('p', { className: 'dica', style: 'margin:6px 0 0' },
      el('a', { href: d.ply, download: `foto_${String(d.n).padStart(3,'0')}_nuvem.ply`,
                style: 'color:var(--acento)', textContent: 'baixar nuvem.ply' }),
      ' — abre em MeshLab, CloudCompare ou Blender. Distâncias em metros, '
      + 'relativas ao plano focal assumido de 0,40 m.'));
  }

  if (itens.length) {
    bloco.append(el('h3', { textContent: 'resultados', style: 'margin-top:20px' }));
    bloco.append(el('div', { className: 'saidas' }, itens.map(([k, rotulo]) =>
      el('figure', { className: 'saida', style: 'margin:0' },
        el('img', { src: d.saidas[k], alt: rotulo, loading: 'lazy' }),
        el('figcaption', { textContent: rotulo })))));
  }
  return bloco;
}

// -------------------------------------------------------------- câmera ---

// A ponte é um processo à parte, com sudo, porque o lyli precisa de root e
// este servidor não tem. Não estar de pé é o estado normal enquanto ninguém
// vai importar — a barra mostra o comando em vez de tratar como erro.

async function estadoCamera() {
  try {
    S.camera = await api('/api/camera');
  } catch (err) {
    const alvo = $('#camera-estado');
    alvo.className = 'camera-estado';
    alvo.textContent = 'não consegui falar com o servidor';
    S.camera = null;
    return null;
  }
  pintarBarraCamera();
  return S.camera;
}

// Pinta a partir de `S.camera`, sem ir ao servidor: depois da sonda o caminho
// já é conhecido aqui, e reconsultar só criaria uma janela para a barra
// contradizer o que a tela acabou de mostrar.
function pintarBarraCamera() {
  const alvo = $('#camera-estado');
  const e = S.camera;
  if (!e) return;

  alvo.textContent = '';
  if (!e.ponte) {
    alvo.className = 'camera-estado sem-ponte';
    alvo.append('a ponte não está de pé. Rode no terminal:',
                el('code', { textContent: e.comando }));
  } else if (!e.viva) {
    alvo.className = 'camera-estado sem-ponte';
    alvo.textContent = 'ponte de pé, mas a câmera não responde — ligue e conecte.';
  } else {
    alvo.className = 'camera-estado viva';
    alvo.textContent = 'câmera conectada'
      + (e.caminho_miniaturas ? '' : ' · caminho das miniaturas ainda não descoberto');
  }
}

async function abrirCamera() {
  S.atual = null;
  desenharGaleria();
  const alvo = $('#detalhe');
  alvo.textContent = '';
  alvo.append(el('div', { className: 'titulo' },
    el('h2', { textContent: 'câmera' }),
    el('span', { className: 'sub', id: 'cam-sub', textContent: 'lendo…' })));

  const e = await estadoCamera();
  if (!e || !e.ponte) {
    $('#cam-sub').textContent = '';
    alvo.append(el('p', { className: 'dica' },
      'A ponte com a câmera não está de pé. Ela roda à parte, com sudo, porque '
      + 'o lyli precisa de root para falar com o USB — assim este servidor '
      + 'continua sem privilégio. Rode no terminal e recarregue:'),
      el('div', { className: 'camera-estado sem-ponte' },
        el('code', { textContent: e ? e.comando : '' })));
    return;
  }

  let lista;
  try {
    lista = await api('/api/camera/lista');
  } catch (err) {
    $('#cam-sub').textContent = '';
    alvo.append(el('p', { className: 'dica', textContent: `não consegui ler a câmera: ${err.message}` }));
    return;
  }

  S.cam = { fotos: lista.fotos, marcadas: new Set() };
  const novas = lista.fotos.filter((f) => !f.ja_baixada);
  $('#cam-sub').textContent = `${lista.fotos.length} na câmera · ${novas.length} ainda não importada(s)`;

  if (!lista.fotos.length) {
    alvo.append(el('p', { className: 'dica' },
      'A câmera respondeu, e está vazia — nenhuma foto. É o que se espera logo '
      + 'depois de formatar. Tire algumas fotos e recarregue.'));
    return;
  }

  alvo.append(el('div', { className: 'cam-topo', id: 'cam-topo' }));
  alvo.append(el('p', { className: 'dica', id: 'cam-dica', style: 'max-width:760px' }));
  alvo.append(el('div', { className: 'cam-grade', id: 'cam-grade' }));

  desenharCamTopo();
  desenharCamGrade();

  // as já importadas têm o .128 em disco: a pré-visualização delas é de graça
  verVarias(lista.fotos.filter((x) => x.ja_baixada));
}

function desenharCamTopo() {
  const topo = $('#cam-topo');
  if (!topo) return;
  topo.textContent = '';

  const novas = S.cam.fotos.filter((f) => !f.ja_baixada);
  const marcadas = S.cam.marcadas.size;
  const ocupado = S.tarefa && S.tarefa.ativa;
  const temCaminho = S.camera && S.camera.caminho_miniaturas;

  const importar = el('button', {
    className: 'principal', disabled: !marcadas || !!ocupado,
    onclick: importarSelecionadas,
  });
  importar.append(marcadas ? `Importar ${marcadas} foto(s)` : 'Importar',
                  el('span', { className: 'custo', textContent: '  ~1 min cada' }));

  topo.append(importar,
    el('button', {
      textContent: 'Marcar todas as novas', disabled: !novas.length,
      onclick: () => { novas.forEach((f) => S.cam.marcadas.add(f.id)); desenharCamTopo(); desenharCamGrade(); },
    }),
    el('button', {
      textContent: 'Limpar seleção', disabled: !marcadas,
      onclick: () => { S.cam.marcadas.clear(); desenharCamTopo(); desenharCamGrade(); },
    }),
    temCaminho
      ? el('button', {
          textContent: 'Pré-visualizar as novas', disabled: !novas.length,
          onclick: () => verVarias(novas),
        })
      : el('button', { textContent: 'Procurar caminho das miniaturas', onclick: sondarCaminho }));

  $('#cam-dica').textContent = temCaminho
    ? 'A pré-visualização puxa só os 32 KB da miniatura de cada foto, não os 16 MB '
      + 'do arquivo bruto. Ainda assim passa pelo USB da câmera, que é lento — por '
      + 'isso vem uma de cada vez, sob demanda.'
    : 'A câmera não expõe onde ficam as miniaturas, e o binário do lyli não traz o '
      + 'gabarito. Procurar significa tentar alguns caminhos conhecidos, um por vez. '
      + 'Atenção: uma transferência que falha pode travar o estado USB e exigir '
      + 'desligar e religar a câmera — a busca para sozinha se isso acontecer. '
      + 'Sem ela dá para importar do mesmo jeito, só sem ver antes.';
}

function desenharCamGrade() {
  const grade = $('#cam-grade');
  if (!grade) return;
  grade.textContent = '';

  for (const f of S.cam.fotos) {
    const marcada = S.cam.marcadas.has(f.id);
    const item = el('div', {
      className: 'cam-item' + (f.ja_baixada ? ' baixada' : marcada ? ' marcada' : ''),
      onclick: () => {
        if (f.ja_baixada) return;
        if (S.cam.marcadas.has(f.id)) S.cam.marcadas.delete(f.id);
        else S.cam.marcadas.add(f.id);
        desenharCamTopo();
        desenharCamGrade();
      },
    });

    // chaveado por id, nunca por nome: o contador da câmera reiniciou e há
    // nomes repetidos — 14 dos 45 nesta câmera
    const palco = el('div', { className: 'cam-miniatura', id: `cam-${f.id}` });
    const pronta = S.cam.miniaturas && S.cam.miniaturas[f.id];
    if (pronta) {
      palco.append(el('img', { src: pronta, alt: f.nome }));
    } else if (f.ja_baixada || (S.camera && S.camera.caminho_miniaturas)) {
      palco.append(el('button', {
        className: 'ver', textContent: 'ver',
        onclick: (ev) => { ev.stopPropagation(); verMiniatura(f); },
      }));
    } else {
      palco.append(el('span', { style: 'color:var(--fraco);font-size:11px', textContent: '—' }));
    }
    palco.append(el('span', { className: 'cam-marca' }));

    item.append(palco, el('div', { className: 'cam-info' },
      el('b', { textContent: `${String(f.id).padStart(3, '0')} ${f.nome}` }),
      el('div', { textContent: f.ja_baixada ? 'já em fotos/' : f.data })));
    grade.append(item);
  }
}

async function verMiniatura(f, silencioso = false) {
  S.cam.miniaturas = S.cam.miniaturas || {};
  if (S.cam.miniaturas[f.id]) return true;
  // a data entra na URL como versão: formatar a câmera reinicia a numeração, e
  // o mesmo (id, nome) passa a designar outra foto
  const url = `/api/camera/miniatura/${f.id}/${f.nome}?v=${encodeURIComponent(f.data || '')}`;
  const palco = $(`#cam-${f.id}`);
  if (palco && !silencioso) {
    palco.textContent = '';
    palco.append(el('span', { style: 'color:var(--fraco);font-size:11px', textContent: 'puxando…' }));
  }
  try {
    const r = await fetch(url);
    if (!r.ok) throw new Error((await r.json()).erro);
    S.cam.miniaturas[f.id] = url;
    desenharCamGrade();
    return true;
  } catch (e) {
    if (palco) {
      palco.textContent = '';
      palco.append(el('span', {
        style: 'color:var(--ruim);font-size:11px;text-align:center;padding:0 4px',
        textContent: String(e.message).includes('repete') ? 'nome repetido' : 'falhou',
      }));
    }
    return false;
  }
}

async function verVarias(fotos) {
  // uma de cada vez: a ponte serializa o acesso à câmera de qualquer forma, e
  // disparar tudo junto só encheria a fila sem chegar antes.
  //
  // Uma falha isolada é esperada (nome repetido sem como desempatar) e não
  // interrompe o lote; três seguidas não são — a essa altura é a câmera que
  // travou o estado USB, e insistir só faria 45 esperas até o tempo esgotar.
  let seguidas = 0;
  for (const f of fotos) {
    seguidas = (await verMiniatura(f)) ? 0 : seguidas + 1;
    if (seguidas >= 3) {
      const dica = $('#cam-dica');
      if (dica) {
        dica.textContent = 'parei: três falhas seguidas. Se a câmera travou o estado '
          + 'USB, desconecte o cabo, desligue e ligue a câmera, reconecte e reinicie a ponte.';
      }
      return;
    }
  }
}

async function sondarCaminho() {
  const dica = $('#cam-dica');
  dica.textContent = 'procurando… (uma tentativa por vez, verificando se a câmera continua respondendo)';
  // quem escolhe o alvo é a ponte: ela sabe quais nomes se repetem e quais
  // fotos estão em disco, que é o que torna a busca verificável
  try {
    const r = await api('/api/camera/sondar', {});
    const linhas = r.registro.map((t) => `${t.ok ? 'OK ' : '   '} ${t.caminho} — ${t.nota}`).join('\n');
    if (r.achou) {
      dica.textContent = `${r.caminhos.length} pasta(s) na câmera:\n${r.caminhos.join('\n')}`;
      dica.style.whiteSpace = 'pre-wrap';
      S.camera.caminho_miniaturas = r.achou;
      pintarBarraCamera();      // a barra ainda anunciava o caminho como desconhecido
      desenharCamTopo();
      desenharCamGrade();
    } else {
      dica.textContent = `nenhum caminho respondeu. ${r.parou || ''}\n\n${linhas}`;
      dica.style.whiteSpace = 'pre-wrap';
    }
  } catch (e) {
    dica.textContent = `a sonda falhou: ${e.message}`;
  }
}

async function importarSelecionadas() {
  const escolhidas = S.cam.fotos.filter((f) => S.cam.marcadas.has(f.id))
    .map((f) => ({ id: f.id, nome: f.nome }));
  if (!escolhidas.length) return;
  try {
    S.tarefa = await api('/api/camera/importar', { escolhidas });
  } catch (e) {
    alert(e.message);
    return;
  }
  mostrarConsole();
  desenharCamTopo();
  acompanhar();
}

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
  const alvo = t.acao === 'importar' ? t.comando : `foto ${String(t.n).padStart(3, '0')}`;
  $('#console-titulo').textContent = t.ativa
    ? `${t.acao} · ${alvo} · ${t.segundos.toFixed(0)} s`
    : `${t.acao} · ${alvo} · ${t.codigo === 0 ? 'concluído' : 'falhou'} em ${t.segundos.toFixed(0)} s`;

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

carregarGaleria().then(estadoCamera).then(acompanhar);
