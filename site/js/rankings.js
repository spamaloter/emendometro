/* =========================================================================
   Emendômetro — rankings prontos ("Confira dados sobre emendas")
   Cidades mais beneficiadas · Empresas favoritas · Linha do tempo.
   Usa utilitários do app.js ($, dados, fmtBRL, fmtNum, moedaCurta, escapar,
   estado, colapsarLista, criarAlternadorTabela, atualizarVazio, NOMES_UF).
   Dados: data/rankings/*.json (gerar_rankings.py).
   ========================================================================= */

'use strict';

const RK = {
  cache: {},
  autores: null,
  cidades: { metrica: 'total', ipca: false, regiao: '', uf: '', porte: '', periodo: 'tudo' },
  empresas: { ordem: 'valor', ipca: false, regiao: '', uf: '', periodo: 'tudo' },
  tempo: { recorte: 'tipos', ipca: false },
};

const RK_REGIOES = ['Norte', 'Nordeste', 'Centro-Oeste', 'Sudeste', 'Sul'];
const RK_UF_REGIAO = {
  AC: 'Norte', AP: 'Norte', AM: 'Norte', PA: 'Norte', RO: 'Norte', RR: 'Norte', TO: 'Norte',
  AL: 'Nordeste', BA: 'Nordeste', CE: 'Nordeste', MA: 'Nordeste', PB: 'Nordeste',
  PE: 'Nordeste', PI: 'Nordeste', RN: 'Nordeste', SE: 'Nordeste',
  DF: 'Centro-Oeste', GO: 'Centro-Oeste', MT: 'Centro-Oeste', MS: 'Centro-Oeste',
  ES: 'Sudeste', MG: 'Sudeste', RJ: 'Sudeste', SP: 'Sudeste',
  PR: 'Sul', RS: 'Sul', SC: 'Sul',
};
const RK_PORTES = [
  ['', 'Todos os portes'],
  ['0-10000', 'Até 10 mil habitantes'],
  ['10000-50000', '10 mil a 50 mil'],
  ['50000-200000', '50 mil a 200 mil'],
  ['200000-1000000', '200 mil a 1 milhão'],
  ['1000000-', 'Mais de 1 milhão'],
];
// ordem fixa das séries (a cor segue o tipo, nunca a posição)
const RK_TIPOS = [
  ['individual', 'Individual', 'var(--serie-individual)'],
  ['bancada', 'Bancada', 'var(--serie-bancada)'],
  ['comissao', 'Comissão', 'var(--serie-comissao)'],
  ['relator', 'Relator (orçamento secreto)', 'var(--serie-relator)'],
];
// preposição de cada estado: "no Amapá", "na Bahia", "em São Paulo"
const RK_PREP_UF = {
  AC: 'no', AL: 'em', AP: 'no', AM: 'no', BA: 'na', CE: 'no', DF: 'no', ES: 'no',
  GO: 'em', MA: 'no', MT: 'em', MS: 'em', MG: 'em', PA: 'no', PB: 'na', PR: 'no',
  PE: 'em', PI: 'no', RJ: 'no', RN: 'no', RS: 'no', RO: 'em', RR: 'em', SC: 'em',
  SP: 'em', SE: 'em', TO: 'no',
};
const rkNoUf = (uf) => `${RK_PREP_UF[uf] || 'em'} ${NOMES_UF[uf]}`;
const rkDoUf = (uf) => `${{ no: 'do', na: 'da', em: 'de' }[RK_PREP_UF[uf] || 'em']} ${NOMES_UF[uf]}`;
const RK_LIMITE_LISTA = 100;   // linhas renderizadas por ranking
const RK_VISIVEIS = 20;        // antes do "Ver todos"

/* ------------------------------------------------------------- utilitários */

async function rkDados(nome) {
  if (!RK.cache[nome]) {
    const resp = await fetch(dados(`data/rankings/${nome}.json`));
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    RK.cache[nome] = await resp.json();
  }
  return RK.cache[nome];
}

function rkAutor(slug) {
  if (!RK.autores) {
    RK.autores = new Map((estado.autores || []).map((a) => [a.slug, a]));
  }
  return RK.autores.get(slug);
}

/** "Fulano (PT-SP)" para parlamentar; o nome puro para bancada/comissão/relator. */
function rkRotuloAutor(slug) {
  const a = rkAutor(slug);
  if (!a) return slug;
  if (a.tipo === 'parlamentar' && (a.partido || a.uf)) {
    return `${a.nome} (${[a.partido, a.uf].filter(Boolean).join('-')})`;
  }
  if (a.tipo === 'bancada' && a.uf && NOMES_UF[a.uf]) return `Bancada ${rkDoUf(a.uf)}`;
  if (a.tipo === 'relator') return 'Relator-geral do Orçamento';
  return a.nome;
}

/** Índices dos anos dentro do período escolhido. */
function rkIndicesPeriodo(anos, periodo) {
  const faixa = {
    tudo: [0, 9999], 57: [2023, 2026], 56: [2019, 2022], 55: [2015, 2018],
  }[periodo] || [Number(periodo.slice(1)), Number(periodo.slice(1))];
  return anos.map((a, i) => (a >= faixa[0] && a <= faixa[1] ? i : -1)).filter((i) => i >= 0);
}

function rkSoma(arr, idx) {
  let s = 0;
  for (const i of idx) s += arr[i] || 0;
  return s;
}

function rkRotuloPeriodo(anos, periodo) {
  const idx = rkIndicesPeriodo(anos, periodo);
  if (!idx.length) return '';
  const a0 = anos[idx[0]];
  const a1 = anos[idx[idx.length - 1]];
  return a0 === a1 ? String(a0) : `${a0}–${a1}`;
}

function rkOpcoesPeriodo(anos) {
  const opts = [['tudo', `Todo o período (${anos[0]}–${anos[anos.length - 1]})`],
    ['57', '2023–2026 (57ª legislatura)'], ['56', '2019–2022 (56ª legislatura)'],
    ['55', '2015–2018 (55ª legislatura)']];
  for (const a of [...anos].reverse()) opts.push([`a${a}`, String(a)]);
  return opts;
}

/* ---------------------------------------------------------- controles (UI) */

function rkCampo(rotulo, el) {
  const div = document.createElement('div');
  div.className = 'rk-campo';
  const lab = document.createElement('span');
  lab.className = 'rk-rotulo';
  lab.textContent = rotulo;
  if (el.tagName === 'SELECT') {
    const id = `rk-${Math.random().toString(36).slice(2, 8)}`;
    el.id = id;
    const l = document.createElement('label');
    l.className = 'rk-rotulo';
    l.htmlFor = id;
    l.textContent = rotulo;
    div.append(l, el);
  } else {
    div.append(lab, el);
  }
  return div;
}

/** Botões segmentados (escolha única). */
function rkSegmento(rotulo, opcoes, valor, aoMudar) {
  const grupo = document.createElement('div');
  grupo.className = 'rk-seg';
  grupo.setAttribute('role', 'radiogroup');
  grupo.setAttribute('aria-label', rotulo);
  for (const [v, txt] of opcoes) {
    const b = document.createElement('button');
    b.type = 'button';
    b.setAttribute('role', 'radio');
    b.setAttribute('aria-checked', String(v === valor));
    b.textContent = txt;
    b.addEventListener('click', () => aoMudar(v));
    grupo.appendChild(b);
  }
  return rkCampo(rotulo, grupo);
}

function rkSelect(rotulo, opcoes, valor, aoMudar) {
  const sel = document.createElement('select');
  for (const [v, txt] of opcoes) {
    const o = document.createElement('option');
    o.value = v;
    o.textContent = txt;
    if (v === valor) o.selected = true;
    sel.appendChild(o);
  }
  sel.addEventListener('change', () => aoMudar(sel.value));
  return rkCampo(rotulo, sel);
}

function rkOpcoesRegiaoUf(st) {
  const regioes = [['', 'Todas as regiões'], ...RK_REGIOES.map((r) => [r, r])];
  const ufs = Object.keys(NOMES_UF)
    .filter((u) => !st.regiao || RK_UF_REGIAO[u] === st.regiao)
    .sort((a, b) => NOMES_UF[a].localeCompare(NOMES_UF[b]));
  return { regioes, ufs: [['', 'Todos os estados'], ...ufs.map((u) => [u, NOMES_UF[u]])] };
}

/* ------------------------------------------------------------- navegação */

async function abrirRanking(qual) {
  const views = { cidades: rkCidades, empresas: rkEmpresas, 'linha-do-tempo': rkLinhaTempo };
  const chave = views[qual] ? qual : 'cidades';
  $('#perfil').hidden = true;
  $('#perfil-empresa').hidden = true;
  $('#rankings').hidden = false;
  estado.selecionado = null;
  atualizarVazio();
  for (const a of document.querySelectorAll('.rk-abas a')) {
    if (a.dataset.rk === chave) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  }
  window.scrollTo({ top: 0 });
  try {
    await views[chave]();
  } catch (erro) {
    console.error(erro);
    $('#rk-conteudo').innerHTML =
      '<p class="sem-dados">Não foi possível carregar este ranking agora.</p>';
  }
}

function rkCabecalho(titulo, desc) {
  $('#rk-titulo').textContent = titulo;
  $('#rk-desc').textContent = desc;
  document.title = `${titulo} — Emendômetro`;
}

/* ------------------------------------------------------------- listas */

/**
 * Lista ranqueada de barras horizontais (uma série, uma cor, valor na ponta).
 * itens: {nome, href?, valor, rotuloValor, meta, detalhe?: html}
 */
function rkLista(itens, total) {
  const cont = $('#rk-conteudo');
  cont.innerHTML = '';
  if (!itens.length) {
    cont.innerHTML = '<p class="sem-dados">Nenhum resultado com esses filtros.</p>';
    return;
  }
  const resumo = document.createElement('p');
  resumo.className = 'rk-resumo';
  resumo.textContent = total;
  cont.appendChild(resumo);

  const max = Math.max(...itens.map((i) => i.valor)) || 1;
  const ol = document.createElement('ol');
  ol.className = 'rk-lista';
  itens.forEach((it, n) => {
    const li = document.createElement('li');
    li.className = 'rk-item';
    const idDet = `rk-det-${n}`;
    const nome = it.href
      ? `<a class="rk-nome" href="${it.href}">${escapar(it.nome)}</a>`
      : `<span class="rk-nome">${escapar(it.nome)}</span>`;
    li.innerHTML =
      `<span class="rk-pos" aria-hidden="true">${n + 1}</span>` +
      `<div class="rk-corpo">` +
        `<div class="barra-topo">${nome}` +
          `<span class="barra-valor">${escapar(it.rotuloValor)}</span></div>` +
        `<div class="barra-trilho"><div class="barra-preenchida" ` +
          `style="width:${(it.valor / max) * 100}%"></div></div>` +
        `<p class="rk-meta">${it.meta}</p>` +
        (it.detalhe
          ? `<button type="button" class="rk-abrir" aria-expanded="false" aria-controls="${idDet}">` +
              `Quem mandou o dinheiro</button>` +
            `<div class="rk-detalhe" id="${idDet}" hidden>${it.detalhe}</div>`
          : '') +
      `</div>`;
    const btn = li.querySelector('.rk-abrir');
    if (btn) {
      btn.addEventListener('click', () => {
        const det = li.querySelector('.rk-detalhe');
        const abrir = det.hidden;
        det.hidden = !abrir;
        btn.setAttribute('aria-expanded', String(abrir));
      });
    }
    ol.appendChild(li);
  });
  cont.appendChild(ol);
  colapsarLista([...ol.children], cont, { limite: RK_VISIVEIS });
  cont.appendChild(criarAlternadorTabela(itens.map((i) => ({
    nome: i.nome, valor: i.valorTabela ?? i.valor, extra: i.metaTexto,
  }))));
}

function rkDetalheAutores(top, rotulo) {
  if (!top || !top.length) return '';
  return `<p class="rk-det-tit">${escapar(rotulo)}</p><ul class="rk-autores">` +
    top.map(([slug, v]) =>
      `<li><a href="#/${encodeURIComponent(slug)}">${escapar(rkRotuloAutor(slug))}</a>` +
      `<span>${moedaCurta(v)}</span></li>`).join('') +
    '</ul>';
}

/* ------------------------------------------------------------- cidades */

async function rkCidades() {
  const d = await rkDados('cidades');
  const st = RK.cidades;
  rkCabecalho('Cidades mais beneficiadas',
    'Quanto cada município recebeu em emendas, transferidas à prefeitura ou aos ' +
    'fundos municipais (saúde, assistência social, educação etc.).');

  const filtros = $('#rk-filtros');
  filtros.innerHTML = '';
  const re = () => rkCidades();
  const { regioes, ufs } = rkOpcoesRegiaoUf(st);
  filtros.append(
    rkSegmento('Mostrar', [['total', 'Valor total'], ['pc', 'Por habitante']], st.metrica,
      (v) => { st.metrica = v; re(); }),
    rkSegmento('Valores', [[false, 'Nominais'], [true, 'Corrigidos pela inflação']], st.ipca,
      (v) => { st.ipca = v; re(); }),
    rkSelect('Período', rkOpcoesPeriodo(d.anos), st.periodo, (v) => { st.periodo = v; re(); }),
    rkSelect('Região', regioes, st.regiao, (v) => { st.regiao = v; st.uf = ''; re(); }),
    rkSelect('Estado', ufs, st.uf, (v) => { st.uf = v; re(); }),
    rkSelect('Porte', RK_PORTES, st.porte, (v) => { st.porte = v; re(); }),
  );

  const idx = rkIndicesPeriodo(d.anos, st.periodo);
  const [pMin, pMax] = st.porte ? st.porte.split('-').map((x) => (x ? Number(x) : Infinity)) : [0, Infinity];
  const linhas = [];
  for (const c of d.cidades) {
    if (st.regiao && c.r !== st.regiao) continue;
    if (st.uf && c.uf !== st.uf) continue;
    if (st.porte && !(c.p >= pMin && c.p < pMax)) continue;
    const v = rkSoma(st.ipca ? c.par : c.pa, idx);
    if (v <= 0 || !c.p) continue;
    linhas.push({ c, v, pc: v / c.p });
  }
  const chave = st.metrica === 'pc' ? 'pc' : 'v';
  linhas.sort((a, b) => b[chave] - a[chave]);

  const periodo = rkRotuloPeriodo(d.anos, st.periodo);
  const somaTotal = linhas.reduce((s, l) => s + l.v, 0);
  const itens = linhas.slice(0, RK_LIMITE_LISTA).map(({ c, v, pc }) => {
    const hab = `${fmtNum.format(c.p)} hab.`;
    const porHab = `${fmtBRL.format(pc)} por habitante`;
    const metaTexto = st.metrica === 'pc'
      ? `${moedaCurta(v)} no total · ${hab}`
      : `${porHab} · ${hab}`;
    return {
      nome: `${c.n} (${c.uf})`,
      valor: st.metrica === 'pc' ? pc : v,
      rotuloValor: st.metrica === 'pc' ? `${fmtBRL.format(pc)}/hab.` : moedaCurta(v),
      valorTabela: st.metrica === 'pc' ? pc : v,
      meta: escapar(metaTexto),
      metaTexto,
      detalhe: rkDetalheAutores(c.top, `Principais autores (${d.anos[0]}–${d.anos[d.anos.length - 1]})`),
    };
  });
  rkLista(itens,
    `${fmtNum.format(linhas.length)} cidades com emendas em ${periodo}` +
    (st.uf ? ` ${rkNoUf(st.uf)}` : st.regiao ? ` no ${st.regiao}` : '') +
    `, somando ${moedaCurta(somaTotal)}${st.ipca ? ' (corrigido)' : ''}.` +
    (linhas.length > RK_LIMITE_LISTA ? ` Mostrando as ${RK_LIMITE_LISTA} primeiras.` : ''));

  $('#rk-nota').innerHTML =
    'Conta o dinheiro transferido ao próprio município (modalidades "transferências a ' +
    'municípios", inclusive fundo a fundo), identificado pelo CNPJ da prefeitura ou do ' +
    'fundo municipal. Empresas e entidades apenas sediadas na cidade ficam de fora, para ' +
    'que sedes não inflem capitais. Valores líquidos de cancelamentos. População: Censo ' +
    `2022 (IBGE/TCU). ${st.metrica === 'pc' ? 'No ranking por habitante, cidades ' +
    'pequenas tendem a liderar — use o filtro de porte para comparar cidades parecidas. ' : ''}` +
    `${st.ipca ? escapar(d.ipca_nota) + ' ' : ''}Dados até ${escapar(d.dados_ate)}. ` +
    '<a href="metodologia.html#rankings">Metodologia</a>.';
}

/* ------------------------------------------------------------- empresas */

async function rkEmpresas() {
  const d = await rkDados('empresas');
  const st = RK.empresas;
  rkCabecalho('Empresas favoritas',
    'As empresas que mais receberam dinheiro de emendas — e as que receberam de mais ' +
    'parlamentares diferentes.');

  const filtros = $('#rk-filtros');
  filtros.innerHTML = '';
  const re = () => rkEmpresas();
  const { regioes, ufs } = rkOpcoesRegiaoUf(st);
  filtros.append(
    rkSegmento('Ordenar por', [['valor', 'Mais dinheiro'], ['np', 'Mais parlamentares']], st.ordem,
      (v) => { st.ordem = v; re(); }),
    rkSegmento('Valores', [[false, 'Nominais'], [true, 'Corrigidos pela inflação']], st.ipca,
      (v) => { st.ipca = v; re(); }),
    rkSelect('Período', rkOpcoesPeriodo(d.anos), st.periodo, (v) => { st.periodo = v; re(); }),
    rkSelect('Região da sede', regioes, st.regiao, (v) => { st.regiao = v; st.uf = ''; re(); }),
    rkSelect('Estado da sede', ufs, st.uf, (v) => { st.uf = v; re(); }),
  );

  const idx = rkIndicesPeriodo(d.anos, st.periodo);
  const linhas = [];
  for (const e of d.empresas) {
    if (st.regiao && e.r !== st.regiao) continue;
    if (st.uf && e.uf !== st.uf) continue;
    const v = rkSoma(st.ipca ? e.par : e.pa, idx);
    if (v <= 0) continue;
    linhas.push({ e, v });
  }
  if (st.ordem === 'np') linhas.sort((a, b) => b.e.np - a.e.np || b.v - a.v);
  else linhas.sort((a, b) => b.v - a.v);

  const periodo = rkRotuloPeriodo(d.anos, st.periodo);
  const itens = linhas.slice(0, RK_LIMITE_LISTA).map(({ e, v }) => {
    const sede = e.m ? `${e.m}/${e.uf}` : (e.uf || 'sede não identificada');
    const np = `${fmtNum.format(e.np)} ${e.np === 1 ? 'parlamentar' : 'parlamentares'}`;
    const partes = st.ordem === 'np' ? [moedaCurta(v), sede] : [np, sede];
    if (e.o) partes.push(e.o);
    const metaTexto = partes.join(' · ');
    return {
      nome: e.n,
      href: `#/empresa/${e.c}`,
      valor: st.ordem === 'np' ? e.np : v,
      rotuloValor: st.ordem === 'np' ? np : moedaCurta(v),
      valorTabela: v,
      meta: escapar(metaTexto),
      metaTexto,
      detalhe: rkDetalheAutores(e.top, `Principais autores (${d.anos[0]}–${d.anos[d.anos.length - 1]})`),
    };
  });
  rkLista(itens,
    `${fmtNum.format(linhas.length)} empresas no ranking em ${periodo}` +
    (st.uf ? `, com sede ${rkNoUf(st.uf)}` : st.regiao ? `, com sede no ${st.regiao}` : '') +
    '.' + (linhas.length > RK_LIMITE_LISTA ? ` Mostrando as ${RK_LIMITE_LISTA} primeiras.` : ''));

  $('#rk-nota').innerHTML =
    'Empresa = favorecido com CNPJ e forma societária na razão social (Ltda., S.A., Eireli, ' +
    'ME, EPP). Ficam de fora bancos que só operam repasses (Caixa, Banco do Brasil), ' +
    'associações, institutos, fundações e órgãos públicos. Valores líquidos de ' +
    'cancelamentos. O número de parlamentares conta autores de emendas individuais em ' +
    `todo o período. ${st.ipca ? escapar(d.ipca_nota) + ' ' : ''}` +
    `Dados até ${escapar(d.dados_ate)}. <a href="metodologia.html#rankings">Metodologia</a>.`;
}

/* ------------------------------------------------------------- linha do tempo */

async function rkLinhaTempo() {
  const d = await rkDados('linha_do_tempo');
  const st = RK.tempo;
  rkCabecalho('Linha do tempo',
    'Quanto foi empenhado em emendas a cada ano, por tipo de emenda ou por área.');

  const filtros = $('#rk-filtros');
  filtros.innerHTML = '';
  const re = () => rkLinhaTempo();
  const recortes = [['tipos', 'Por tipo de emenda'], ['total', 'Todas as emendas'],
    ['pix', 'Emendas Pix (transferências especiais)'],
    ...d.funcoes.map((f, i) => [`f${i}`, `Área: ${f.nome}`])];
  filtros.append(
    rkSelect('Recorte', recortes, st.recorte, (v) => { st.recorte = v; re(); }),
    rkSegmento('Valores', [[false, 'Nominais'], [true, 'Corrigidos pela inflação']], st.ipca,
      (v) => { st.ipca = v; re(); }),
  );

  const k = st.ipca ? 'r' : 'n';
  let series;
  if (st.recorte === 'tipos') {
    series = RK_TIPOS.map(([chave, nome, cor]) => ({ nome, cor, vals: d.tipos[chave][k] }));
  } else {
    const fonte = st.recorte === 'total' ? d.total
      : st.recorte === 'pix' ? d.pix
        : d.funcoes[Number(st.recorte.slice(1))];
    const nome = recortes.find(([v]) => v === st.recorte)[1];
    series = [{ nome, cor: 'var(--marca)', vals: fonte[k] }];
  }
  rkGraficoColunas(d, series);

  const parcial = d.anos[d.anos.length - 1];
  $('#rk-nota').innerHTML =
    `${parcial} é parcial: dados até ${escapar(d.dados_ate)}. ` +
    (st.ipca ? escapar(d.ipca_nota) + ' ' : 'Valores nominais (sem correção pela inflação). ') +
    'Valores líquidos de cancelamentos, por ano de emissão do empenho; emendas sem autor ' +
    'identificado na fonte ficam de fora. Emendas de relator-geral foram o instrumento ' +
    'do orçamento secreto, barrado pelo STF no fim de 2022. ' +
    '<a href="metodologia.html#rankings">Metodologia</a>.';
}

/** "Nice numbers" para o eixo: 0, 10, 20... bi. */
function rkTicks(max, n = 4) {
  const bruto = max / n;
  const mag = 10 ** Math.floor(Math.log10(bruto || 1));
  const passo = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((p) => p >= bruto) || mag * 10;
  const topo = Math.ceil(max / passo) * passo;
  const out = [];
  for (let v = 0; v <= topo + 1e-6; v += passo) out.push(v);
  return out;
}

function rkEixoBRL(v) {
  if (v === 0) return 'R$ 0';
  if (Math.abs(v) >= 1e9) return `R$ ${(v / 1e9).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} bi`;
  if (Math.abs(v) >= 1e6) return `R$ ${(v / 1e6).toLocaleString('pt-BR', { maximumFractionDigits: 0 })} mi`;
  return moedaCurta(v);
}

/** Caminho de retângulo com cantos superiores arredondados (ponta do dado). */
function rkTopoArredondado(x, y, w, h, r) {
  r = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}` +
    `Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

/** Colunas (empilhadas quando há mais de uma série), com tooltip e tabela. */
function rkGraficoColunas(d, series) {
  const cont = $('#rk-conteudo');
  cont.innerHTML = '';
  const anos = d.anos;
  const totais = anos.map((_, i) => series.reduce((s, se) => s + Math.max(0, se.vals[i] || 0), 0));
  const ultimoCompleto = anos.length - 2;   // o último ano é parcial

  // resumo: primeiro ano x último ano completo
  const resumo = document.createElement('p');
  resumo.className = 'rk-resumo';
  // compara o primeiro ano com valor (Emendas Pix só existem desde 2020) com o
  // último ano completo
  const i0 = totais.findIndex((v) => v > 0);
  const v0 = totais[i0];
  const v1 = totais[ultimoCompleto];
  resumo.textContent = i0 >= 0 && i0 < ultimoCompleto
    ? `De ${anos[i0]}${i0 > 0 ? ' (primeiro ano com valores)' : ''} a ${anos[ultimoCompleto]} ` +
      `(último ano completo), o valor anual foi de ${moedaCurta(v0)} para ${moedaCurta(v1)}` +
      ` — ${(v1 / v0).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} vezes.`
    : `Em ${anos[ultimoCompleto]} (último ano completo): ${moedaCurta(v1)}.`;
  cont.appendChild(resumo);

  // legenda (só com 2+ séries; identidade nunca depende só da cor)
  if (series.length > 1) {
    const leg = document.createElement('ul');
    leg.className = 'lt-legenda';
    leg.innerHTML = series.map((s) =>
      `<li><span class="lt-amostra" style="background:${s.cor}"></span>${escapar(s.nome)}</li>`).join('');
    cont.appendChild(leg);
  }

  const caixa = document.createElement('div');
  caixa.className = 'lt-caixa';
  cont.appendChild(caixa);
  const dica = document.createElement('div');
  dica.className = 'lt-dica';
  dica.hidden = true;
  caixa.appendChild(dica);

  const W = Math.max(320, caixa.clientWidth || 640);
  const H = 300;
  const m = { t: 22, r: 8, b: 30, l: 62 };
  const pw = W - m.l - m.r;
  const ph = H - m.t - m.b;
  const ticks = rkTicks(Math.max(...totais) || 1);
  const yMax = ticks[ticks.length - 1] || 1;
  const y = (v) => m.t + ph - (v / yMax) * ph;
  const banda = pw / anos.length;
  const larg = Math.min(24, banda * 0.7);
  const GAP = 2;

  let svg = `<svg class="lt-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" ` +
    `role="img" aria-label="Gráfico de colunas: ${escapar(series.map((s) => s.nome).join(', '))}, ${anos[0]} a ${anos[anos.length - 1]}">`;
  for (const t of ticks) {
    svg += `<line class="lt-grade${t === 0 ? ' lt-base' : ''}" x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}"/>` +
      `<text class="lt-eixo" x="${m.l - 8}" y="${y(t) + 4}" text-anchor="end">${rkEixoBRL(t)}</text>`;
  }
  const maxIdx = totais.indexOf(Math.max(...totais));
  anos.forEach((ano, i) => {
    const cx = m.l + banda * i + banda / 2;
    const x = cx - larg / 2;
    const parcial = i === anos.length - 1;
    let base = 0;
    const visiveis = series.map((s, j) => ({ j, v: Math.max(0, s.vals[i] || 0) })).filter((o) => o.v > 0);
    visiveis.forEach((o, k) => {
      const y0 = y(base);
      const y1 = y(base + o.v);
      base += o.v;
      const topo = k === visiveis.length - 1;
      const h = Math.max(0, (y0 - y1) - (k > 0 ? GAP : 0));
      const yy = y1;
      const cor = series[o.j].cor;
      const op = parcial ? ' opacity="0.55"' : '';
      svg += topo
        ? `<path d="${rkTopoArredondado(x, yy, larg, h, 4)}" fill="${cor}"${op}/>`
        : `<rect x="${x}" y="${yy}" width="${larg}" height="${h}" fill="${cor}"${op}/>`;
    });
    // rótulos seletivos: o pico e o último ano completo
    if ((i === maxIdx || i === ultimoCompleto) && totais[i] > 0) {
      svg += `<text class="lt-valor" x="${cx}" y="${y(totais[i]) - 6}" text-anchor="middle">${moedaCurta(totais[i])}</text>`;
    }
    svg += `<text class="lt-eixo" x="${cx}" y="${H - 10}" text-anchor="middle">${ano}${parcial ? '*' : ''}</text>`;
    // alvo de hover/foco: a banda inteira (maior que a coluna)
    svg += `<rect class="lt-alvo" data-i="${i}" x="${m.l + banda * i}" y="${m.t}" width="${banda}" height="${ph}" ` +
      `tabindex="0" aria-label="${ano}${parcial ? ' (parcial)' : ''}: ${moedaCurta(totais[i])}"/>`;
  });
  svg += '</svg>';
  caixa.insertAdjacentHTML('beforeend', svg);

  const mostrar = (alvo) => {
    const i = Number(alvo.dataset.i);
    const linhas = series.length > 1
      ? series.map((s) => `<li><span class="lt-amostra" style="background:${s.cor}"></span>` +
          `${escapar(s.nome)}<b>${moedaCurta(s.vals[i] || 0)}</b></li>`).join('') +
        `<li class="lt-dica-total">Total<b>${moedaCurta(totais[i])}</b></li>`
      : `<li>${escapar(series[0].nome)}<b>${moedaCurta(series[0].vals[i] || 0)}</b></li>`;
    dica.innerHTML = `<p class="lt-dica-ano">${anos[i]}${i === anos.length - 1 ? ' (parcial)' : ''}</p><ul>${linhas}</ul>`;
    dica.hidden = false;
    const bx = Number(alvo.getAttribute('x')) + banda / 2;
    const esquerda = bx > W * 0.6;
    dica.style.left = esquerda ? '' : `${bx + 14}px`;
    dica.style.right = esquerda ? `${W - bx + 14}px` : '';
    dica.style.top = `${m.t}px`;
    alvo.classList.add('ativo');
  };
  const esconder = (alvo) => { dica.hidden = true; alvo.classList.remove('ativo'); };
  for (const alvo of caixa.querySelectorAll('.lt-alvo')) {
    alvo.addEventListener('mouseenter', () => mostrar(alvo));
    alvo.addEventListener('mouseleave', () => esconder(alvo));
    alvo.addEventListener('focus', () => mostrar(alvo));
    alvo.addEventListener('blur', () => esconder(alvo));
  }

  const nota = document.createElement('p');
  nota.className = 'rk-asterisco';
  nota.textContent = `* ${anos[anos.length - 1]} parcial, até ${d.dados_ate}.`;
  cont.appendChild(nota);

  // tabela equivalente (acessibilidade e quem quiser os números exatos)
  const botao = document.createElement('button');
  botao.type = 'button';
  botao.className = 'alternar-tabela';
  botao.textContent = 'Ver como tabela';
  botao.setAttribute('aria-expanded', 'false');
  const env = document.createElement('div');
  env.className = 'tabela-envolucro';
  env.hidden = true;
  env.innerHTML = '<table class="tabela-dados"><thead><tr><th scope="col">Ano</th>' +
    series.map((s) => `<th scope="col">${escapar(s.nome)}</th>`).join('') +
    (series.length > 1 ? '<th scope="col">Total</th>' : '') + '</tr></thead><tbody>' +
    anos.map((a, i) => `<tr><td>${a}${i === anos.length - 1 ? '*' : ''}</td>` +
      series.map((s) => `<td class="num">${fmtBRL.format(s.vals[i] || 0)}</td>`).join('') +
      (series.length > 1 ? `<td class="num">${fmtBRL.format(totais[i])}</td>` : '') + '</tr>').join('') +
    '</tbody></table>';
  botao.addEventListener('click', () => {
    const aberto = !env.hidden;
    env.hidden = aberto;
    botao.setAttribute('aria-expanded', String(!aberto));
    botao.textContent = aberto ? 'Ver como tabela' : 'Ocultar tabela';
  });
  cont.append(botao, env);
}

// redesenha o gráfico ao redimensionar (o SVG usa a largura real)
let rkTimerResize = null;
window.addEventListener('resize', () => {
  if ($('#rankings').hidden || !location.hash.includes('linha-do-tempo')) return;
  clearTimeout(rkTimerResize);
  rkTimerResize = setTimeout(() => rkLinhaTempo(), 200);
});
