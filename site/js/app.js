/* =========================================================================
   Emendômetro — interface
   Carrega data/index.json uma vez e busca o detalhe de cada autor sob demanda.
   Sem dependências externas.
   ========================================================================= */

'use strict';

// Versão dos dados = o mesmo token ?v= deste script (definido no index.html).
// Ao subir o ?v= num deploy, os JSON de dados também são rebuscados — senão o
// navegador serviria dados antigos do cache. Sem separar num número à parte.
const DATA_VERSION = ((document.currentScript &&
  document.currentScript.getAttribute('src')) || '').match(/[?&]v=([^&]+)/)?.[1] || '';
/** Acrescenta a versão dos dados a um caminho de data/ (cache-busting). */
function dados(caminho) {
  return caminho + (caminho.includes('?') ? '&' : '?') + 'v=' + DATA_VERSION;
}

/* ------------------------------------------------------------------- tema */
// Sem escolha salva, o site segue o sistema (prefers-color-scheme). O botão
// fixa a preferência da pessoa em data-theme + localStorage.
function temaEfetivo() {
  return document.documentElement.getAttribute('data-theme')
    || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
}
const ICONE_SOL = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" '
  + 'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" '
  + 'aria-hidden="true"><circle cx="12" cy="12" r="4.2"/>'
  + '<path d="M12 2.5v2.2M12 19.3v2.2M4.6 4.6l1.6 1.6M17.8 17.8l1.6 1.6M2.5 12h2.2M19.3 12h2.2'
  + 'M4.6 19.4l1.6-1.6M17.8 6.2l1.6-1.6"/></svg>';
const ICONE_LUA = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" '
  + 'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" '
  + 'aria-hidden="true"><path d="M20.5 13.5A8.2 8.2 0 1 1 10.5 3.5a6.4 6.4 0 0 0 10 10z"/></svg>';

function atualizarIconeTema() {
  const b = document.getElementById('tema-toggle');
  if (!b) return;
  const escuro = temaEfetivo() === 'dark';
  b.innerHTML = escuro ? ICONE_SOL : ICONE_LUA;
  b.title = escuro ? 'Mudar para o tema claro' : 'Mudar para o tema escuro';
}
function alternarTema() {
  const novo = temaEfetivo() === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', novo);
  try { localStorage.setItem('tema', novo); } catch (e) { /* sem storage */ }
  atualizarIconeTema();
}

const NOMES_UF = {
  AC: 'Acre', AL: 'Alagoas', AP: 'Amapá', AM: 'Amazonas', BA: 'Bahia',
  CE: 'Ceará', DF: 'Distrito Federal', ES: 'Espírito Santo', GO: 'Goiás',
  MA: 'Maranhão', MT: 'Mato Grosso', MS: 'Mato Grosso do Sul',
  MG: 'Minas Gerais', PA: 'Pará', PB: 'Paraíba', PR: 'Paraná',
  PE: 'Pernambuco', PI: 'Piauí', RJ: 'Rio de Janeiro',
  RN: 'Rio Grande do Norte', RS: 'Rio Grande do Sul', RO: 'Rondônia',
  RR: 'Roraima', SC: 'Santa Catarina', SP: 'São Paulo', SE: 'Sergipe',
  TO: 'Tocantins'
};

const ROTULO_ESCOPO = {
  estadual: 'estadual', municipal: 'municipal', nacional: 'nacional',
  regional: 'regional', exterior: 'exterior', outro: 'não classificado'
};

const estado = { indice: null, autores: [], selecionado: null, tipo: null };

/**
 * Cada tipo de emenda usa os filtros que fazem sentido para ele:
 * comissão e relator-geral não têm estado nem cargo; bancada já é
 * estadual por definição, então dispensa o filtro de cargo.
 */
const CONFIG_TIPO = {
  parlamentar: { rotulo: 'Parlamentar', artigo: 'um',  filtros: ['cargo', 'legislatura', 'uf'] },
  bancada:     { rotulo: 'Bancada',     artigo: 'uma', filtros: ['legislatura', 'uf'] },
  comissao:    { rotulo: 'Comissão',    artigo: 'uma', filtros: ['legislatura'] },
  relator:     { rotulo: 'Relator',     artigo: 'um',  filtros: ['legislatura'] }
};

/* ---------------------------------------------------------------- formato */

const fmtBRL = new Intl.NumberFormat('pt-BR', {
  style: 'currency', currency: 'BRL', maximumFractionDigits: 0
});
const fmtNum = new Intl.NumberFormat('pt-BR');

/** Formato compacto para rótulos de barra: R$ 1,2 mi (sinal sempre à frente). */
function moedaCurta(v) {
  const abs = Math.abs(v);
  const sinal = v < 0 ? '-' : '';
  const curto = (divisor, casas, sufixo) =>
    `${sinal}R$ ${(abs / divisor).toLocaleString('pt-BR', { maximumFractionDigits: casas })} ${sufixo}`;

  if (abs >= 1e9) return curto(1e9, 2, 'bi');
  if (abs >= 1e6) return curto(1e6, 1, 'mi');
  if (abs >= 1e3) return curto(1e3, 0, 'mil');
  return `${sinal}R$ ${abs.toLocaleString('pt-BR', { maximumFractionDigits: 0 })}`;
}

/** Capitaliza mantendo siglas; os nomes vêm em caixa alta da fonte. */
function titulo(txt) {
  if (!txt) return '';
  const minusculas = new Set(['de', 'da', 'do', 'das', 'dos', 'e', 'em', 'a', 'o', 'para', 'no', 'na']);
  return txt.toLowerCase().split(/\s+/).map((p, i) => {
    if (i > 0 && minusculas.has(p)) return p;
    if (p.length <= 2 && /^[a-z]+$/.test(p) === false) return p.toUpperCase();
    return p.charAt(0).toUpperCase() + p.slice(1);
  }).join(' ');
}

function semAcento(s) {
  return (s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

const $ = (sel) => document.querySelector(sel);

/* ------------------------------------------------------------- inicialização */

async function iniciar() {
  let dadosJson;
  try {
    const resp = await fetch(dados('data/index.json'));
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    dadosJson = await resp.json();
  } catch (erro) {
    $('#estado-vazio').innerHTML =
      '<div class="wrap"><p>Não foi possível carregar os dados. ' +
      'Se você abriu o arquivo direto do disco, rode um servidor local ' +
      '(<code>python -m http.server</code>) — o navegador bloqueia leitura ' +
      'de arquivos por segurança.</p></div>';
    console.error(erro);
    return;
  }

  estado.indice = dadosJson;
  estado.autores = dadosJson.autores;

  pintarResumoGeral(dadosJson);
  pintarMetodologia(dadosJson);
  montarFiltros();
  ligarEventos();
  ligarBuscaEmpresa();

  // deep link: #/joao-da-silva (parlamentar) ou #/empresa/00000000000000
  aplicarHash();
}

/** Roteia o hash para o perfil certo. */
function aplicarHash() {
  const h = location.hash.replace(/^#\/?/, '');
  if (h.startsWith('dados/')) {
    abrirRanking(h.slice('dados/'.length));   // js/rankings.js
  } else if (h.startsWith('empresa/')) {
    trocarModo('empresa');
    selecionarEmpresa(h.slice('empresa/'.length));
  } else if (h) {
    selecionar(h);
  }
}

function pintarResumoGeral(d) {
  // Bruto na manchete, para bater com o critério usado nos perfis.
  $('#stat-total').textContent = fmtBRL.format(d.total_bruto_geral ?? d.total_geral);
  $('#stat-autores').textContent = fmtNum.format(d.autores.length);
  const anos = d.metodologia?.anos_cobertos || [];
  $('#stat-periodo').textContent = anos.length ? `${anos[0]}–${anos[anos.length - 1]}` : '—';
}

function pintarMetodologia(d) {
  // O detalhamento agora vive em metodologia.html; aqui fica só a linha de
  // fonte, com a data no formato dd/mm/yyyy.
  const p = String(d.atualizado_em || '').split('-');
  const dataBR = p.length === 3 ? `${p[2]}/${p[1]}/${p[0]}` : (d.atualizado_em || '');
  $('#fonte').textContent = `Fonte: ${d.fonte}. Atualizado em ${dataBR}.`;
}

/* ------------------------------------------------------------------ filtros */

/**
 * Autores do tipo escolhido que passam por todos os filtros, exceto o
 * informado em `ignorar` — usado para montar cada select sem que ele
 * restrinja a própria lista de opções.
 */
function filtrar(ignorar) {
  const usa = CONFIG_TIPO[estado.tipo]?.filtros || [];
  const leg = $('#f-legislatura').value;
  const uf = $('#f-uf').value;
  const cargo = $('#f-cargo').value;

  return estado.autores.filter((a) => {
    if (estado.tipo && a.tipo !== estado.tipo) return false;
    // cargo: casa por MANDATO (quem foi deputado e senador aparece nos dois)
    if (usa.includes('cargo') && ignorar !== 'cargo' && cargo
        && !(a.mandatos && a.mandatos[cargo])) return false;
    // legislatura: se um cargo foi escolhido, casa a legislatura daquela casa;
    // senão, qualquer legislatura do parlamentar
    if (usa.includes('legislatura') && ignorar !== 'legislatura' && leg) {
      const legN = Number(leg);
      const legsCargo = cargo && a.mandatos && a.mandatos[cargo];
      const legs = legsCargo || a.legislaturas || [];
      if (!legs.includes(legN)) return false;
    }
    if (usa.includes('uf') && ignorar !== 'uf' && uf && a.uf !== uf) return false;
    return true;
  });
}

function preencherSelect(el, opcoes, rotuloVazio) {
  const anterior = el.value;
  el.innerHTML = '';
  const vazio = new Option(rotuloVazio, '');
  el.appendChild(vazio);
  for (const o of opcoes) el.appendChild(new Option(o.rotulo, o.valor));
  // preserva a escolha se ela ainda existir
  el.value = opcoes.some((o) => String(o.valor) === anterior) ? anterior : '';
}

function montarFiltros() {
  // contagem de autores por tipo, exibida em cada cartão
  const porTipo = {};
  for (const a of estado.autores) porTipo[a.tipo] = (porTipo[a.tipo] || 0) + 1;
  for (const el of document.querySelectorAll('.tipo-num')) {
    const n = porTipo[el.dataset.num] || 0;
    el.textContent = n === 1 ? '1 autor' : `${fmtNum.format(n)} autores`;
  }
}

/** Mostra os grupos de filtro em sequência, até o índice `n` (inclusive). */
function mostrarGruposAte(n) {
  (estado.grupos || []).forEach((g, i) => { $(g).hidden = i > n; });
}

/** Troca o tipo de emenda e reconstrói os filtros pertinentes. */
function escolherTipo(tipo) {
  estado.tipo = tipo;

  for (const b of document.querySelectorAll('.tipo')) {
    b.setAttribute('aria-checked', String(b.dataset.tipo === tipo));
  }

  const usa = CONFIG_TIPO[tipo]?.filtros || [];
  $('#filtros').hidden = false;

  // sequência de grupos NA ORDEM definida em CONFIG_TIPO (o autor é sempre o
  // último) + numeração. Só o primeiro aparece; os seguintes surgem ao escolher.
  const ROTULO_FILTRO = { cargo: 'Cargo', legislatura: 'Legislatura', uf: 'Estado' };
  const GRUPO_FILTRO = { cargo: '#grupo-cargo', legislatura: '#grupo-legislatura', uf: '#grupo-uf' };
  const grupos = [];
  let n = 2;
  for (const f of usa) {
    $(GRUPO_FILTRO[f]).querySelector('label').firstChild.textContent = `${n++}. ${ROTULO_FILTRO[f]}`;
    grupos.push(GRUPO_FILTRO[f]);
  }
  $('#rotulo-autor').textContent = `${n}. ${CONFIG_TIPO[tipo]?.rotulo || 'Autor'}`;
  grupos.push('#grupo-autor');
  estado.grupos = grupos;

  for (const id of ['#f-legislatura', '#f-uf', '#f-cargo']) $(id).value = '';
  mostrarGruposAte(0);

  // um perfil aberto de outro tipo deixa de fazer sentido aqui
  const atual = estado.autores.find((a) => a.slug === estado.selecionado);
  if (atual && atual.tipo !== tipo) {
    estado.selecionado = null;
    $('#perfil').hidden = true;
    if (location.hash) history.replaceState(null, '', location.pathname);
  }

  atualizarVazio();
  atualizarCascata();
}

function atualizarCascata() {
  // Cada select lista as opções compatíveis com os OUTROS filtros,
  // para que nenhuma combinação leve a uma lista vazia sem aviso.

  // Cargo: só Deputado / Senador, a partir dos mandatos (não a string combinada)
  const porCargo = filtrar('cargo');
  const cargos = [...new Set(porCargo.flatMap(
    (a) => (a.mandatos ? Object.keys(a.mandatos) : [])))].sort();
  preencherSelect($('#f-cargo'),
    cargos.map((c) => ({ valor: c, rotulo: c })), 'Todos');

  // Legislatura: se um cargo está escolhido, lista as legislaturas daquela casa
  const cargoSel = $('#f-cargo').value;
  const porLeg = filtrar('legislatura');
  const legs = [...new Set(porLeg.flatMap((a) =>
    (cargoSel && a.mandatos && a.mandatos[cargoSel]) ? a.mandatos[cargoSel] : (a.legislaturas || [])
  ))].sort((a, b) => a - b);
  const anos = estado.indice?.anos_legislatura || {};
  preencherSelect($('#f-legislatura'), legs.map((l) => {
    const faixa = anos[l];
    return { valor: l, rotulo: faixa ? `${l}ª legislatura (${faixa[0]}–${faixa[1]})`
                                     : `${l}ª legislatura` };
  }), 'Todas');

  const porUf = filtrar('uf');
  const ufs = [...new Set(porUf.map((a) => a.uf).filter(Boolean))].sort();
  preencherSelect($('#f-uf'),
    ufs.map((u) => ({ valor: u, rotulo: `${NOMES_UF[u] || u} (${u})` })), 'Todos');

  atualizarListaParlamentares();
}

function atualizarListaParlamentares() {
  const lista = filtrar(null).sort((a, b) => b.total_bruto - a.total_bruto);
  const sel = $('#f-parlamentar');
  const anterior = sel.value;
  sel.innerHTML = '';
  sel.appendChild(new Option(lista.length ? 'Selecione…' : 'Nenhum resultado', ''));
  for (const a of lista) {
    const meta = [a.partido, a.uf].filter(Boolean).join('-');
    const rotulo = meta ? `${a.nome} (${meta}) — ${moedaCurta(a.total_bruto)}`
                        : `${a.nome} — ${moedaCurta(a.total_bruto)}`;
    sel.appendChild(new Option(rotulo, a.slug));
  }
  if (lista.some((a) => a.slug === anterior)) sel.value = anterior;
  sel.disabled = lista.length === 0;

  $('#contador').textContent = lista.length
    ? `(${fmtNum.format(lista.length)} ${lista.length === 1 ? 'resultado' : 'resultados'})`
    : '(nenhum)';

  // com um único candidato — o relator-geral, por exemplo — não há o que escolher
  if (lista.length === 1 && lista[0].slug !== estado.selecionado) {
    sel.value = lista[0].slug;
    selecionar(lista[0].slug);
  }
}

/* -------------------------------------------------------------------- busca */

function buscar(termo) {
  const t = semAcento(termo).trim();
  if (t.length < 2) return [];
  return estado.autores
    .filter((a) => a.tipo === 'parlamentar' && semAcento(a.nome).includes(t))
    .sort((a, b) => {
      // prefixo antes de "contém"; depois por valor
      const pa = semAcento(a.nome).startsWith(t) ? 0 : 1;
      const pb = semAcento(b.nome).startsWith(t) ? 0 : 1;
      return pa - pb || b.total_bruto - a.total_bruto;
    })
    .slice(0, 8);
}

function mostrarResultadosBusca(itens) {
  const ul = $('#busca-resultados');
  ul.innerHTML = '';
  if (!itens.length) {
    ul.hidden = true;
    $('#busca').setAttribute('aria-expanded', 'false');
    return;
  }
  for (const a of itens) {
    const li = document.createElement('li');
    li.setAttribute('role', 'option');
    li.dataset.slug = a.slug;
    const meta = [a.cargo, a.partido, a.uf].filter(Boolean).join(' · ');
    li.innerHTML = `<strong>${a.nome}</strong>` +
      (meta ? `<br><span class="r-meta">${meta}</span>` : '');
    ul.appendChild(li);
  }
  ul.hidden = false;
  $('#busca').setAttribute('aria-expanded', 'true');
}

/* ------------------------------------------------------------------ eventos */

function ligarEventos() {
  for (const id of ['#ir-home', '#voltar']) {
    $(id).addEventListener('click', (e) => { e.preventDefault(); voltarParaHome(); });
  }

  // entrada da home: 3 botões -> abre o painel correspondente
  $('#entradas').addEventListener('click', (e) => {
    const b = e.target.closest('.entrada');
    if (b) escolherEntrada(b.dataset.entrada);
  });
  $('#voltar-entradas').addEventListener('click', voltarEntradas);

  const bt = $('#tema-toggle');
  if (bt) bt.addEventListener('click', alternarTema);
  atualizarIconeTema();

  $('#f-tipo').addEventListener('click', (e) => {
    const botao = e.target.closest('.tipo');
    if (botao) escolherTipo(botao.dataset.tipo);
  });
  // setas navegam entre os tipos, como manda um radiogroup
  $('#f-tipo').addEventListener('keydown', (e) => {
    if (!['ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp'].includes(e.key)) return;
    const botoes = [...document.querySelectorAll('.tipo')];
    const i = botoes.indexOf(document.activeElement);
    if (i === -1) return;
    e.preventDefault();
    const passo = (e.key === 'ArrowRight' || e.key === 'ArrowDown') ? 1 : -1;
    const alvo = botoes[(i + passo + botoes.length) % botoes.length];
    alvo.focus();
    escolherTipo(alvo.dataset.tipo);
  });

  for (const id of ['#f-legislatura', '#f-uf', '#f-cargo']) {
    $(id).addEventListener('change', () => {
      // ao escolher um filtro, revela o próximo da sequência
      const grupoId = '#grupo-' + id.slice('#f-'.length);
      const i = (estado.grupos || []).indexOf(grupoId);
      if (i >= 0) mostrarGruposAte(i + 1);
      atualizarCascata();
    });
  }
  $('#f-parlamentar').addEventListener('change', (e) => {
    if (e.target.value) selecionar(e.target.value);
  });

  $('#limpar').addEventListener('click', () => {
    for (const id of ['#f-legislatura', '#f-uf', '#f-cargo', '#f-parlamentar']) {
      $(id).value = '';
    }
    mostrarGruposAte(0);   // volta a mostrar só o primeiro filtro
    atualizarCascata();
  });

  const busca = $('#busca');
  busca.addEventListener('input', () => mostrarResultadosBusca(buscar(busca.value)));
  busca.addEventListener('blur', () => {
    // atraso para o clique no item chegar antes do fechamento
    setTimeout(() => { $('#busca-resultados').hidden = true; }, 150);
  });
  busca.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { $('#busca-resultados').hidden = true; }
    if (e.key === 'Enter') {
      const primeiro = $('#busca-resultados li[data-slug]');
      if (primeiro) { e.preventDefault(); selecionar(primeiro.dataset.slug); }
    }
  });
  $('#busca-resultados').addEventListener('mousedown', (e) => {
    const li = e.target.closest('li[data-slug]');
    if (li) selecionar(li.dataset.slug);
  });

  window.addEventListener('hashchange', () => {
    const h = location.hash.replace(/^#\/?/, '');
    if (h.startsWith('empresa/') || h.startsWith('dados/')) {
      // a própria selecionarEmpresa já mudou o hash: não recarrega a página
      // (recarregar perdia o quadro do parlamentar de origem)
      if (h === `empresa/${estado.empresaAtual}` && !$('#perfil-empresa').hidden) return;
      aplicarHash();
    } else if (!h) {
      voltarParaHome();
    } else if (h && (h !== estado.selecionado || $('#perfil').hidden)) {
      // mesmo perfil, mas escondido: é o "voltar" vindo de um favorecido
      selecionar(h);
    }
  });
}

/* ------------------------------------------------------------------ seleção */

// Perfis unificados (AUTOR_ALIASES no pipeline): links antigos caem no novo.
const SLUG_UNIFICADO = {
  'nelsinho-trad-filho': 'nelsinho-trad',
  'joao-cury-neto': 'joao-cury',
};

async function selecionar(slug) {
  if (SLUG_UNIFICADO[slug]) {
    slug = SLUG_UNIFICADO[slug];
    history.replaceState(null, '', `#/${slug}`);
  }
  let d;
  try {
    const resp = await fetch(dados(`data/parlamentares/${encodeURIComponent(slug)}.json`));
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    d = await resp.json();
  } catch (erro) {
    console.error('Falha ao carregar', slug, erro);
    return;
  }

  estado.selecionado = slug;
  location.hash = `#/${slug}`;
  $('#busca-resultados').hidden = true;
  $('#busca').value = '';

  // Chegando pela busca ou por link direto, alinha o tipo escolhido ao
  // do autor para que os filtros exibidos correspondam a ele.
  const naLista = estado.autores.find((a) => a.slug === slug);
  if (naLista && naLista.tipo !== estado.tipo) {
    escolherTipo(naLista.tipo);
    estado.selecionado = slug;
  }
  $('#f-parlamentar').value = slug;

  await garantirDescricoesAcao();  // descrições das ações, para o gráfico
  pintarPerfil(d);
  $('#perfil-empresa').hidden = true;
  $('#rankings').hidden = true;
  $('#perfil').hidden = false;
  atualizarVazio();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function pintarPerfil(d) {
  // ficha
  const foto = $('#p-foto');
  if (d.foto) {
    // caminho local vem relativo a data/; URL remota (reserva) vai como está
    foto.src = /^https?:/.test(d.foto) ? d.foto : `data/${d.foto}`;
    foto.alt = `Foto de ${d.nome}`;
    foto.hidden = false;
    // se o arquivo local sumir, recorre à origem antes de desistir
    foto.onerror = () => {
      if (d.foto_origem && foto.src !== d.foto_origem) foto.src = d.foto_origem;
      else foto.hidden = true;
    };
  } else {
    foto.hidden = true;
    foto.removeAttribute('src');
  }

  $('#p-nome').textContent = d.nome;
  // O cargo só entra aqui quando não há linha de mandato para dizê-lo —
  // caso de bancada, comissão e relator. Para parlamentar seria repetição.
  const temMandatos = (d.mandatos || []).length > 0;
  const meta = [temMandatos ? null : d.cargo,
                d.partido,
                d.uf ? NOMES_UF[d.uf] || d.uf : null]
    .filter(Boolean).join(' · ');
  $('#p-cargo').textContent = meta || tipoLegivel(d.tipo);

  pintarMandatos(d);

  pintarRessalva(d.ressalva);

  // guarda o perfil e zera os filtros de drill-down; o resto é recalculável
  estado.perfil = d;
  estado.filtros = {};
  pintarGraficosPerfil();
}

/* --------------------------------------------------- drill-down do perfil */

/** Um empenho passa se casa com TODOS os filtros ativos. */
function _empenhoCasa(e, f) {
  if (f.ano && e.a !== f.ano.v) return false;
  if (f.uf && e.u !== f.uf.v) return false;
  if (f.funcao && e.f !== f.funcao.v) return false;
  if (f.orgao && e.o !== f.orgao.v) return false;
  if (f.acao && e.ac !== f.acao.v) return false;
  if (f.favorecido && (e.fk || e.fn) !== f.favorecido.v) return false;
  return true;
}

/** Agrupa o array de empenhos por um campo, somando valor e contando. */
function _agrupa(lista, campo, extraKey) {
  const m = new Map();
  for (const e of lista) {
    const k = e[campo];
    if (k == null || k === '') continue;
    const o = m.get(k) || { nome: k, valor: 0, empenhos: 0, extra: e[extraKey] };
    o.valor += e.v; o.empenhos += 1;
    m.set(k, o);
  }
  return [...m.values()]
    .map((o) => ({ ...o, valor: Math.round(o.valor * 100) / 100 }))
    .filter((o) => o.valor !== 0)
    .sort((a, b) => b.valor - a.valor);
}

/**
 * Monta a "visão" do perfil (totais e gráficos). Sem filtro, usa os dados já
 * somados do JSON. Com filtro, recalcula tudo a partir do array de empenhos.
 */
function computarView(d, filtros) {
  const ativos = Object.keys(filtros).length > 0;
  if (!ativos || !Array.isArray(d.empenhos_lista)) return { v: d, filtrado: false };

  const sub = d.empenhos_lista.filter((e) => _empenhoCasa(e, filtros));
  const soma = (arr) => arr.reduce((s, e) => s + e.v, 0);
  const bruto = sub.filter((e) => e.v > 0);
  const porAno = {};
  for (const e of sub) if (e.a != null) porAno[e.a] = (porAno[e.a] || 0) + e.v;
  const porUf = {};
  for (const e of sub) if (e.u) porUf[e.u] = (porUf[e.u] || 0) + e.v;
  const favs = _agrupaFavs(sub);
  return {
    filtrado: true,
    n: sub.length,
    v: {
      nome: d.nome,
      total_bruto: Math.round(soma(bruto) * 100) / 100,
      total: Math.round(soma(sub) * 100) / 100,
      total_cancelado: Math.round(Math.abs(soma(sub.filter((e) => e.v < 0))) * 100) / 100,
      por_ano: porAno,
      por_uf_destino: porUf,
      por_funcao: _agrupa(sub, 'f'),
      por_orgao: _agrupa(sub, 'o'),
      por_acao: _agrupa(sub, 'ac', 'cod').slice(0, 15),
      top_favorecidos: favs.slice(0, 25),
    },
  };
}

/** Favorecidos do subconjunto, agrupados por CNPJ (ou nome), com link. */
function _agrupaFavs(lista) {
  const m = new Map();
  for (const e of lista) {
    const k = e.fk || e.fn;
    const o = m.get(k) || { nome: e.fn, valor: 0, empenhos: 0, cnpj: e.fk || null };
    o.valor += e.v; o.empenhos += 1;
    m.set(k, o);
  }
  return [...m.values()]
    .map((o) => ({ ...o, valor: Math.round(o.valor * 100) / 100 }))
    .filter((o) => o.valor !== 0)
    .sort((a, b) => b.valor - a.valor);
}

/** Liga/desliga um filtro de drill-down e repinta os gráficos. */
function alternarFiltroPerfil(dim, payload) {
  const f = estado.filtros;
  if (f[dim] && f[dim].v === payload.v) delete f[dim];
  else f[dim] = payload;
  pintarGraficosPerfil();
  document.getElementById('perfil').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function pintarGraficosPerfil() {
  const d = estado.perfil;
  // drill-down só onde há array de empenhos (parlamentar individual abaixo do teto)
  const drill = Array.isArray(d.empenhos_lista) && d.empenhos_lista.length > 0;
  const dica = document.querySelector('.dica-filtro');
  if (dica) dica.hidden = !drill;
  if (!drill) estado.filtros = {};
  const { v, filtrado, n } = computarView(d, estado.filtros);

  // destaque
  const cancelado = Math.abs(v.total_cancelado || 0);
  $('#p-total').textContent = fmtBRL.format(v.total_bruto);
  if (filtrado) {
    $('#p-nota-total').textContent =
      `Recorte filtrado: ${fmtBRL.format(v.total_bruto)} em ${fmtNum.format(n)} ` +
      `${n === 1 ? 'empenho' : 'empenhos'}` +
      (cancelado ? `, líquido de ${fmtBRL.format(v.total)}.` : '.');
  } else {
    let nota;
    if (cancelado === 0) {
      nota = 'Soma dos empenhos vinculados às emendas deste autor. '
           + 'Nenhum cancelamento registrado no período.';
    } else if (v.total >= 0) {
      nota = `Descontados ${fmtBRL.format(cancelado)} em cancelamentos e anulações, `
           + `o valor líquido é ${fmtBRL.format(v.total)}.`;
    } else {
      nota = `Os cancelamentos registrados (${fmtBRL.format(cancelado)}) superam os `
           + `empenhos deste autor no período, o que deixa o líquido em `
           + `${fmtBRL.format(v.total)}. Isso costuma indicar que o empenho original `
           + `é anterior a 2015 ou consta na fonte sob outro autor.`;
    }
    $('#p-nota-total').textContent = nota;
  }

  // tiles
  const areas = (v.por_funcao || []).filter((f) => f.valor > 0);
  const somaAreas = areas.reduce((s, f) => s + f.valor, 0);
  const topArea = areas.slice().sort((a, b) => b.valor - a.valor)[0];
  const elArea = $('#p-area');
  if (topArea) {
    const pct = somaAreas > 0 ? Math.round((topArea.valor / somaAreas) * 100) : 0;
    elArea.innerHTML = `<span class="tile-nome">${escapar(topArea.nome)}</span>` +
      `<span class="tile-valor">${fmtBRL.format(topArea.valor)}${pct ? ` · ${pct}%` : ''}</span>`;
  } else { elArea.textContent = '—'; }

  const maior = (v.top_favorecidos || [])[0];
  const alvoMaior = $('#p-maior-destino');
  if (maior) {
    alvoMaior.innerHTML = `<span class="tile-nome">${escapar(maior.nome)}</span>` +
      `<span class="tile-valor">${fmtBRL.format(maior.valor)}</span>`;
  } else { alvoMaior.textContent = '—'; }

  // breadcrumb dos filtros ativos
  pintarBreadcrumbPerfil();

  // blocos que não se recalculam por empenho: só no perfil inteiro
  const soInteiro = (bloco, mostra) => { const b = $(bloco); if (b) b.hidden = !mostra; };
  if (filtrado) {
    soInteiro('#bloco-apadrinhamento', false);
    soInteiro('#bloco-executores', false);
    soInteiro('#bloco-brutos', false);
  } else {
    pintarApadrinhamento(d);
    pintarExecutores(d.executores);
    pintarDownload(d);
  }

  // gráficos (clicáveis: cada barra adiciona um filtro)
  barras('favorecidos', (v.top_favorecidos || []).map((f) => ({
    nome: f.nome, valor: f.valor, nota: f.detalhe, cnpj: f.cnpj,
    extra: `${fmtNum.format(f.empenhos)} empenho(s)`,
    // sem CNPJ não há página própria: aí o clique filtra o perfil
    _f: drill ? { dim: 'favorecido', v: f.cnpj || f.nome, rot: f.nome, cnpj: f.cnpj || null } : null
  })), {
    // com CNPJ, o clique abre a página do favorecido — igual ao bloco do
    // orçamento secreto —, com o recorte deste parlamentar no topo
    aoClicar: (item) => {
      if (item.cnpj) abrirFavorecidoDoPerfil(item.cnpj);
      else if (drill && item._f) alternarFiltroPerfil('favorecido', item._f);
    }
  });

  barras('funcao', (v.por_funcao || []).map((f) => ({
    nome: f.nome, valor: f.valor, extra: `${fmtNum.format(f.empenhos)} empenho(s)`,
    nota: /encargos especiais/i.test(f.nome)
      ? 'Não é uma área de política pública, e sim um agrupamento contábil: '
        + 'transferências a estados e municípios, dívida, sentenças judiciais e '
        + 'ressarcimentos. Em emendas, costuma ser repasse direto a fundos e prefeituras.'
      : null,
    _f: { dim: 'funcao', v: f.nome, rot: f.nome }
  })), { aoClicar: drill ? (item) => alternarFiltroPerfil('funcao', item._f) : undefined });

  const ufs = Object.entries(v.por_uf_destino || {}).sort((a, b) => b[1] - a[1]);
  barras('uf', ufs.map(([uf, val]) => ({
    nome: NOMES_UF[uf] || uf, valor: val,
    _f: { dim: 'uf', v: uf, rot: NOMES_UF[uf] || uf }
  })), {
    rodape: filtrado ? null : rodapeEscopo(d.por_escopo_destino),
    aoClicar: drill ? (item) => alternarFiltroPerfil('uf', item._f) : undefined
  });

  const anos = Object.entries(v.por_ano || {}).sort((a, b) => Number(a[0]) - Number(b[0]));
  barras('ano', anos.map(([ano, val]) => ({
    nome: ano, valor: val, _f: { dim: 'ano', v: Number(ano), rot: `Ano ${ano}` }
  })), { ordenar: false, aoClicar: drill ? (item) => alternarFiltroPerfil('ano', item._f) : undefined });

  barras('orgao', (v.por_orgao || []).map((o) => ({
    nome: o.nome, valor: o.valor, extra: `${fmtNum.format(o.empenhos)} empenho(s)`,
    _f: { dim: 'orgao', v: o.nome, rot: o.nome }
  })), { aoClicar: drill ? (item) => alternarFiltroPerfil('orgao', item._f) : undefined });

  barras('acao', (v.por_acao || []).map((a) => {
    const cod = a.codigo || a.extra;   // no recorte filtrado o código vem em extra
    const info = (cod && descricoesAcao) ? descricoesAcao[cod] : null;
    return {
      nome: a.nome, valor: a.valor, extra: `${fmtNum.format(a.empenhos)} empenho(s)`,
      nota: info && info.d ? info.d : null,
      _f: { dim: 'acao', v: a.nome, rot: a.nome }
    };
  }), { aoClicar: drill ? (item) => alternarFiltroPerfil('acao', item._f) : undefined });
}

/** Migalhas dos filtros ativos + atalho para a página do favorecido. */
function pintarBreadcrumbPerfil() {
  const cont = $('#perfil-filtros');
  if (!cont) return;
  const f = estado.filtros;
  const chaves = Object.keys(f);
  if (!chaves.length) { cont.hidden = true; cont.innerHTML = ''; return; }
  cont.hidden = false;

  let html = '<span class="pf-rotulo">Filtrando:</span>';
  for (const dim of chaves) {
    html += `<button type="button" class="pf-chip" data-dim="${dim}">` +
            `${escapar(f[dim].rot)} <span aria-hidden="true">✕</span></button>`;
  }
  html += '<button type="button" class="pf-limpar" id="pf-limpar">Limpar filtros</button>';
  // atalho para a página completa do favorecido filtrado, quando tem CNPJ
  if (f.favorecido && f.favorecido.cnpj) {
    html += `<a href="#/empresa/${f.favorecido.cnpj}" class="pf-ir-favorecido" ` +
            `data-cnpj="${f.favorecido.cnpj}">Ver página completa do favorecido →</a>`;
  }
  cont.innerHTML = html;

  cont.querySelectorAll('.pf-chip').forEach((b) =>
    b.addEventListener('click', () => { delete estado.filtros[b.dataset.dim]; pintarGraficosPerfil(); }));
  const limpar = $('#pf-limpar');
  if (limpar) limpar.addEventListener('click', () => { estado.filtros = {}; pintarGraficosPerfil(); });
  const ir = cont.querySelector('.pf-ir-favorecido');
  if (ir) ir.addEventListener('click', (e) => { e.preventDefault(); abrirFavorecidoDoPerfil(ir.dataset.cnpj); });
}

/**
 * Aviso de emenda remanejada de ex-parlamentar. Diz sempre a fatia atingida:
 * varia de uma emenda entre trinta empenhos até a totalidade do perfil, e
 * sem essa proporção o leitor atribuiria a ressalva ao valor inteiro.
 */
function pintarRessalva(r) {
  const el = $('#p-ressalva');
  if (!r) { el.hidden = true; el.textContent = ''; return; }

  const quem = r.origens.length === 1
    ? `do(a) ex-parlamentar ${r.origens[0]}`
    : `dos(as) ex-parlamentares ${listar(r.origens)}`;
  const lei = 'nos termos do art. 78 da LDO 2025';

  if (r.emendas >= r.emendas_total) {
    const n = r.emendas_total;
    el.textContent = n === 1
      ? `A única emenda deste autor foi remanejada ${quem}, ${lei}.`
      : `Todas as ${n} emendas deste autor foram remanejadas ${quem}, ${lei}.`;
  } else {
    el.textContent =
      `Inclui ${fmtBRL.format(r.valor)} remanejados ${quem}, ${lei} — ` +
      `${r.emendas} de ${r.emendas_total} emendas deste autor.`;
  }
  el.hidden = false;
}

/** "A e B" / "A, B e C" */
function listar(itens) {
  if (itens.length === 1) return itens[0];
  return `${itens.slice(0, -1).join(', ')} e ${itens[itens.length - 1]}`;
}

/** "54ª e 55ª" / "55ª, 56ª e 57ª" — vírgulas com "e" antes do último. */
function listarLegislaturas(legs) {
  const rotulos = legs.map((l) => `${l}ª`);
  if (rotulos.length === 1) return rotulos[0];
  return `${rotulos.slice(0, -1).join(', ')} e ${rotulos[rotulos.length - 1]}`;
}

/**
 * Uma linha por período contínuo em cada cargo. Mandato interrompido vira
 * linhas separadas — juntar tudo num intervalo só afirmaria uma continuidade
 * que não existiu.
 */
function pintarMandatos(d) {
  const ul = $('#p-legislaturas');
  ul.innerHTML = '';

  const itens = (d.mandatos || []).map((m) => {
    const plural = m.legislaturas.length > 1 ? 'legislaturas' : 'legislatura';
    return `${m.cargo} na ${listarLegislaturas(m.legislaturas)} ${plural} ` +
           `<span class="anos">(${m.inicio}–${m.fim})</span>`;
  });

  // bancadas, comissões e relator não têm mandato: mostra o alcance na base
  if (!itens.length) {
    const legs = Object.keys(d.por_legislatura || {}).map(Number).sort((a, b) => a - b);
    if (legs.length) {
      itens.push(`Emendas empenhadas na ${listarLegislaturas(legs)} ` +
                 `${legs.length > 1 ? 'legislaturas' : 'legislatura'}`);
    }
  }

  for (const texto of itens) {
    const li = document.createElement('li');
    li.innerHTML = texto;
    ul.appendChild(li);
  }
}

/* ---------------------------------------------------------- busca empresa */

/**
 * Entrada da home: a pessoa escolhe primeiro O QUE quer fazer (parlamentar,
 * favorecido ou busca avançada) e só então abre o campo correspondente.
 */
function escolherEntrada(entrada) {
  estado.entrada = entrada;
  $('#entradas').hidden = true;
  $('#dados-prontos').hidden = true;
  $('#voltar-entradas').hidden = false;
  for (const p of document.querySelectorAll('.painel-entrada')) p.hidden = true;
  const titulos = {
    parlamentar: 'Encontre um parlamentar',
    favorecido: 'Busque por favorecido',
    avancada: 'Busca avançada',
  };
  $('#tit-seletor').textContent = titulos[entrada] || 'O que você quer descobrir?';
  if (entrada === 'parlamentar') {
    $('#painel-parlamentar').hidden = false;
    setTimeout(() => $('#busca').focus(), 30);
  } else if (entrada === 'favorecido') {
    $('#painel-empresa').hidden = false;
    garantirIndiceEmpresas();
    setTimeout(() => $('#busca-empresa').focus(), 30);
  } else if (entrada === 'avancada') {
    $('#painel-avancada').hidden = false;
  }
}

/** Volta da entrada escolhida para os três botões iniciais. */
function voltarEntradas() {
  estado.entrada = null;
  for (const p of document.querySelectorAll('.painel-entrada')) p.hidden = true;
  $('#voltar-entradas').hidden = true;
  $('#entradas').hidden = false;
  $('#dados-prontos').hidden = false;
  $('#tit-seletor').textContent = 'O que você quer descobrir?';
}

/** Ponte para o código antigo (deep links, clique em favorecido). */
function trocarModo(modo) {
  escolherEntrada(modo === 'empresa' ? 'favorecido' : 'parlamentar');
  if (modo === 'empresa') $('#perfil').hidden = true;
  else $('#perfil-empresa').hidden = true;
  atualizarVazio();
}

function atualizarVazio() {
  const algumPerfil = !$('#perfil').hidden || !$('#perfil-empresa').hidden
    || !$('#rankings').hidden;
  $('#estado-vazio').hidden = algumPerfil;
  // Com um perfil aberto, a página é dele: os seletores saem de cena e
  // entra a barra de retorno.
  document.querySelector('.seletor').hidden = algumPerfil;
  $('#voltar-barra').hidden = !algumPerfil;
}

/** Fecha o perfil aberto e devolve a pessoa à busca. */
function voltarParaHome() {
  estado.selecionado = null;
  $('#perfil').hidden = true;
  $('#perfil-empresa').hidden = true;
  $('#rankings').hidden = true;
  if (location.hash) history.replaceState(null, '', location.pathname + location.search);
  atualizarVazio();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

let indiceEmpresas = null;

async function garantirIndiceEmpresas() {
  if (indiceEmpresas) return indiceEmpresas;
  const resp = await fetch(dados('data/empresas.json'));
  indiceEmpresas = (await resp.json()).empresas;
  // pré-computa a forma normalizada uma vez só (são milhares)
  for (const e of indiceEmpresas) e._n = semAcento(e.n);
  return indiceEmpresas;
}

// Descrições oficiais das ações orçamentárias (Cadastro de Ações — SIOP),
// indexadas pelo código da ação: { "2000": { t: título, d: descrição }, ... }
let descricoesAcao = null;

async function garantirDescricoesAcao() {
  if (descricoesAcao) return descricoesAcao;
  try {
    const resp = await fetch(dados('data/acao_descricoes.json'));
    descricoesAcao = resp.ok ? await resp.json() : {};
  } catch { descricoesAcao = {}; }
  return descricoesAcao;
}

function ligarBuscaEmpresa() {
  const inp = $('#busca-empresa');
  inp.addEventListener('input', async () => {
    const lista = await garantirIndiceEmpresas();
    mostrarResultadosEmpresa(buscarEmpresa(inp.value, lista));
  });
  inp.addEventListener('blur', () => {
    setTimeout(() => { $('#busca-empresa-resultados').hidden = true; }, 150);
  });
  $('#busca-empresa-resultados').addEventListener('mousedown', (e) => {
    const li = e.target.closest('li[data-cnpj]');
    if (li) selecionarEmpresa(li.dataset.cnpj);
  });
}

function buscarEmpresa(termo, lista) {
  const soDigitos = termo.replace(/\D/g, '');
  if (soDigitos.length >= 3) {
    return lista.filter((e) => e.c.includes(soDigitos)).slice(0, 10);
  }
  const t = semAcento(termo).trim();
  if (t.length < 2) return [];
  return lista
    .filter((e) => e._n.includes(t))
    .sort((a, b) => (a._n.startsWith(t) ? 0 : 1) - (b._n.startsWith(t) ? 0 : 1) || b.v - a.v)
    .slice(0, 10);
}

function mostrarResultadosEmpresa(itens) {
  const ul = $('#busca-empresa-resultados');
  ul.innerHTML = '';
  if (!itens.length) { ul.hidden = true; return; }
  for (const e of itens) {
    const li = document.createElement('li');
    li.setAttribute('role', 'option');
    li.dataset.cnpj = e.c;
    li.innerHTML = `<strong>${escapar(e.n)}</strong><br>` +
      `<span class="r-meta">${e.a} parlamentar(es) · ${moedaCurta(e.v)} · ` +
      `${formatarCnpj(e.c)}</span>`;
    ul.appendChild(li);
  }
  ul.hidden = false;
}

async function selecionarEmpresa(cnpj, { origem = null } = {}) {
  // os detalhes vêm em fatias por prefixo de CNPJ (os 3 primeiros dígitos);
  // baixa só a fatia e pega o favorecido dela.
  let d;
  try {
    const prefixo = String(cnpj).slice(0, 3);
    const resp = await fetch(dados(`data/empresas/${encodeURIComponent(prefixo)}.json`));
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    d = (await resp.json())[cnpj];
    if (!d) throw new Error(`CNPJ ${cnpj} ausente na fatia ${prefixo}`);
  } catch (erro) { console.error('empresa', cnpj, erro); return; }

  // alinha a entrada só depois de os dados chegarem, para o seletor não piscar
  if (estado.entrada !== 'favorecido') estado.entrada = 'favorecido';

  estado.empresaAtual = cnpj;
  location.hash = `#/empresa/${cnpj}`;
  $('#busca-empresa-resultados').hidden = true;
  $('#busca-empresa').value = '';

  $('#e-nome').textContent = d.nome;
  $('#e-cnpj').textContent = `${d.eh_empresa ? 'Empresa' : 'Favorecido'} · CNPJ ${formatarCnpj(d.cnpj)}`;
  // busca geral do Portal: cobre empresas e entes públicos, e já lista os
  // empenhos do CNPJ. A busca de pessoa jurídica só acha entidades empresariais.
  $('#e-portal').href = `https://portaldatransparencia.gov.br/busca?termo=${d.cnpj}`;
  $('#e-total').textContent = fmtBRL.format(d.total);
  $('#e-nota').textContent =
    `Soma dos empenhos de emenda que tiveram este favorecido como destinatário, ` +
    `em ${fmtNum.format(d.empenhos)} ${d.empenhos === 1 ? 'empenho' : 'empenhos'}.`;

  pintarOrigem(d, origem);
  pintarPortalLocal(d.portal_local);
  pintarDownloadFavorecido(d);

  const contr = $('#e-contratada');
  if (d.como_contratada) {
    const c = d.como_contratada;
    contr.textContent =
      `Também foi contratada para executar serviços na ponta: ` +
      `${fmtNum.format(c.contratos)} ${c.contratos === 1 ? 'contrato' : 'contratos'} ` +
      `em ${fmtNum.format(c.convenios)} ${c.convenios === 1 ? 'convênio' : 'convênios'} ` +
      `que receberam emenda, somando ${fmtBRL.format(c.valor)}. ` +
      `Esse é o valor cheio dos contratos — o convênio costuma ter outras ` +
      `fontes além da emenda, como a contrapartida do município.`;
    contr.hidden = false;
  } else { contr.hidden = true; }

  // de quais parlamentares recebeu — barras clicáveis
  barras('e-autores', d.autores.map((a) => ({
    nome: a.nome + (a.partido || a.uf ? ` (${[a.partido, a.uf].filter(Boolean).join('-')})` : ''),
    valor: a.valor, slug: a.slug,
    extra: `${fmtNum.format(a.empenhos)} empenho(s)`
  })), { aoClicar: (item) => { if (item.slug) selecionar(item.slug); } });

  barras('e-orgao', (d.orgaos || []).map((o) => ({ nome: o.nome, valor: o.valor })));

  const anos = Object.entries(d.anos || {}).sort((a, b) => Number(a[0]) - Number(b[0]));
  barras('e-ano', anos.map(([ano, v]) => ({ nome: ano, valor: v })), { ordenar: false });

  $('#perfil').hidden = true;
  $('#rankings').hidden = true;
  $('#perfil-empresa').hidden = false;
  atualizarVazio();
  $('#perfil-empresa').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

/**
 * Aviso de que o gasto de um ente municipal/estadual é executado e detalhado
 * no portal de transparência da própria prefeitura ou do estado — não só no
 * Portal federal, que registra apenas o repasse.
 */
function pintarPortalLocal(p) {
  const bloco = $('#e-portal-local');
  if (!p || !p.url) { bloco.hidden = true; return; }
  bloco.hidden = false;
  $('#e-portal-nota').textContent = p.nota;
  const onde = p.esfera === 'municipal'
    ? `Portal de ${p.municipio}/${p.uf}`
    : `Portal do governo de ${NOMES_UF[p.uf] || p.uf}`;
  $('#e-portal-rotulo').textContent = onde;
  $('#e-portal-link').href = p.url;
}

/** Tamanho de arquivo legível. */
function tamanhoLegivel(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} MB`;
  return `${Math.round(bytes / 1024).toLocaleString('pt-BR')} KB`;
}

/**
 * Download do recorte bruto por FAVORECIDO. Diferente do bruto por autor (um
 * arquivo por autor), aqui os empenhos vêm numa fatia por prefixo de CNPJ
 * (são ~57 mil favorecidos — um arquivo cada estouraria o host). No clique,
 * baixa a fatia, descomprime no navegador e recorta o CNPJ, gerando o CSV.
 */
function pintarDownloadFavorecido(d) {
  const bloco = $('#e-bloco-brutos');
  const btn = $('#e-link-brutos');
  const rotulo = $('#e-brutos-rotulo');
  bloco.hidden = false;
  $('#e-brutos-meta').textContent =
    `${fmtNum.format(d.empenhos)} ${d.empenhos === 1 ? 'empenho' : 'empenhos'}`;

  btn.onclick = async () => {
    if (btn.dataset.baixando) return;
    btn.dataset.baixando = '1';
    rotulo.textContent = 'Preparando…';
    try {
      const pref = String(d.cnpj).slice(0, 3);
      const resp = await fetch(dados(`data/brutos_favorecido/${pref}.json.gz`));
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const buf = new Uint8Array(await resp.arrayBuffer());
      let txt;
      if (buf[0] === 0x1f && buf[1] === 0x8b && typeof DecompressionStream !== 'undefined') {
        const ds = new DecompressionStream('gzip');
        txt = await new Response(new Blob([buf]).stream().pipeThrough(ds)).text();
      } else {
        txt = new TextDecoder('utf-8').decode(buf);  // host já serviu descomprimido
      }
      const csv = JSON.parse(txt)[d.cnpj];
      if (!csv) throw new Error(`CNPJ ${d.cnpj} ausente na fatia`);
      // BOM p/ Excel abrir os acentos certos
      const blob = new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `emendas-favorecido-${d.cnpj}.csv`;
      document.body.appendChild(a); a.click(); a.remove();
      URL.revokeObjectURL(url);
    } catch (erro) {
      console.error('download favorecido', erro);
      alert('Não foi possível preparar o CSV agora. Tente de novo em instantes.');
    } finally {
      rotulo.textContent = 'Baixar CSV';
      delete btn.dataset.baixando;
    }
  };
}

/** Link para o recorte bruto da base, com todas as colunas da fonte. */
function pintarDownload(d) {
  const bloco = $('#bloco-brutos');
  const b = d.dados_brutos;
  if (!b) { bloco.hidden = true; return; }
  bloco.hidden = false;

  const link = $('#link-brutos');
  link.href = dados(`data/${b.arquivo}`);
  // o arquivo é .csv.gz; preserva a extensão no nome do download
  const ext = b.arquivo.endsWith('.gz') ? '.csv.gz' : '.csv';
  link.setAttribute('download', `emendas-${d.slug}${ext}`);
  $('#brutos-meta').textContent =
    `${fmtNum.format(b.linhas)} ${b.linhas === 1 ? 'empenho' : 'empenhos'} · ` +
    `${b.colunas} colunas · ${tamanhoLegivel(b.bytes)}`;
}

/** CNPJ 14 dígitos -> 00.000.000/0000-00 */
function formatarCnpj(c) {
  const s = String(c || '').replace(/\D/g, '').padStart(14, '0');
  if (s.length !== 14) return c || '';
  return `${s.slice(0,2)}.${s.slice(2,5)}.${s.slice(5,8)}/${s.slice(8,12)}-${s.slice(12)}`;
}

/**
 * Empresas contratadas para executar as obras e serviços, via TransfereGov.
 * Só alcança emendas executadas por convênio — transferência fundo a fundo,
 * que é a maioria, não gera contrato rastreável nessa base.
 */
function pintarExecutores(ex) {
  const bloco = $('#bloco-executores');
  if (!ex || !ex.contratos || !ex.contratos.length) {
    bloco.hidden = true;
    return;
  }
  bloco.hidden = false;

  $('#executores-desc').textContent =
    'Empresas contratadas nos convênios que estas emendas ajudaram a financiar, ' +
    'seguindo a trilha empenho → convênio → licitação → contrato. Os valores são ' +
    'o total de cada contrato: o convênio costuma ter outras fontes além da ' +
    'emenda, como a contrapartida do município.';

  const ol = $('#lista-executores');
  ol.innerHTML = '';
  // remove "Ver todos" de uma abertura anterior (senão empilha a cada perfil)
  bloco.querySelectorAll('.ver-todos').forEach((b) => b.remove());
  for (const c of ex.contratos) {
    const li = document.createElement('li');
    li.className = 'executor';
    li.innerHTML =
      `<div class="executor-topo">` +
        `<span class="executor-nome">${escapar(c.fornecedor)}</span>` +
        `<span class="executor-valor">${fmtBRL.format(c.valor)}</span>` +
      `</div>` +
      `<p class="executor-objeto">${escapar(c.objeto)}</p>` +
      `<p class="executor-meta">` +
        `<a class="link-externo" target="_blank" rel="noopener noreferrer" ` +
        `href="https://portaldatransparencia.gov.br/busca?termo=${encodeURIComponent(c.cnpj)}">` +
        `CNPJ ${formatarCnpj(c.cnpj)}<span class="ext" aria-hidden="true">↗</span></a>` +
        // O TransfereGov não tem link direto por convênio: só a palavra
        // "TransfereGov" é link, e o texto diz para copiar o número e buscar lá.
        ` · convênio <span class="num-convenio" title="Clique para selecionar e copiar">` +
        `${escapar(String(c.convenio))}</span> — copie o número e consulte no ` +
        `<a class="link-externo" target="_blank" rel="noopener noreferrer" ` +
        `href="https://www.gov.br/transferegov/pt-br/sistemas/acesso-livre">` +
        `TransfereGov<span class="ext" aria-hidden="true">↗</span></a>` +
        (c.contratos > 1 ? ` · ${c.contratos} contratos` : '') +
      `</p>`;
    ol.appendChild(li);
  }
  // mostra 5 executores; "Ver todos" revela o resto, antes da nota de rodapé
  colapsarLista([...ol.children], bloco, { antesDe: $('#executores-nota') });

  $('#executores-nota').textContent =
    `Rastreados ${fmtNum.format(ex.empenhos_rastreados)} dos ` +
    `${fmtNum.format(ex.empenhos_total)} empenhos deste autor, em ` +
    `${fmtNum.format(ex.convenios)} ${ex.convenios === 1 ? 'convênio' : 'convênios'}. ` +
    `O restante foi por transferência direta a fundos municipais e estaduais, ` +
    `que não gera contrato federal rastreável.`;
}

/**
 * Orçamento secreto (ADPF 854 / CMO): ESTIMATIVA das emendas de relator (RP9)
 * que o parlamentar indicou informalmente, comparada às próprias emendas
 * oficiais. Oficiais em vermelho (a cor de dado do site); o orçamento secreto
 * em laranja, para separar visualmente. Valor é estimativa — sempre rotulado.
 */
function pintarApadrinhamento(d) {
  const bloco = $('#bloco-apadrinhamento');
  const ap = d.apadrinhamento;
  if (!ap || !ap.valor) { bloco.hidden = true; return; }
  bloco.hidden = false;

  const proprio = d.total_bruto || 0;
  const secreto = ap.valor || 0;
  const maxv = Math.max(proprio, secreto) || 1;
  const barra = (rotulo, valor, classe) => {
    const larg = Math.max((valor / maxv) * 100, 1.5);
    return `<div class="apad-linha"><div class="apad-topo"><span>${rotulo}</span>` +
      `<span class="apad-valor">${fmtBRL.format(valor)}</span></div>` +
      `<div class="barra-trilho"><div class="barra-preenchida ${classe}" ` +
      `style="width:${larg}%"></div></div></div>`;
  };
  $('#apad-comparacao').innerHTML =
    barra('Emendas próprias (oficiais)', proprio, 'apad-propria') +
    barra('Orçamento secreto (estimativa)', secreto, 'apad-secreto');

  const anos = Object.keys(ap.por_ano || {}).sort();
  const faixa = anos.length ? (anos.length === 1 ? `em ${anos[0]}`
    : `entre ${anos[0]} e ${anos[anos.length - 1]}`) : '';
  $('#apad-detalhe').innerHTML =
    `Estimativa de <strong>${fmtBRL.format(secreto)}</strong> em emendas de ` +
    `relator (RP9) indicadas informalmente ${faixa} — ` +
    `${fmtNum.format(ap.emendas)} ${ap.emendas === 1 ? 'indicação' : 'indicações'}. ` +
    `É uma estimativa: 2022 vem do registro de indicações da CMO; 2020–2021, ` +
    `dos apoiamentos da ADPF (valor rateado entre os padrinhos de cada emenda). ` +
    `<a href="https://portaldatransparencia.gov.br/emendas/adpf854" target="_blank" ` +
    `rel="noopener noreferrer" class="link-externo">Conferir na ADPF 854 do Portal ` +
    `da Transparência<span class="ext" aria-hidden="true">↗</span></a>`;

  // principais destinos do orçamento secreto, em laranja (clicáveis quando têm CNPJ)
  barras('apad-favorecidos', (ap.top_beneficiarios || []).map((b) => ({
    nome: b.nome, valor: b.valor, cnpj: b.cnpj,
    extra: `${fmtNum.format(b.empenhos)} empenho(s)`
  })), { aoClicar: (item) => { if (item.cnpj) abrirFavorecidoDoPerfil(item.cnpj); } });
}

/**
 * Abre a página do favorecido a partir do perfil de um parlamentar, levando
 * junto quem é o parlamentar — a página mostra no topo o recorte dele.
 */
function abrirFavorecidoDoPerfil(cnpj) {
  const p = estado.perfil;
  const origem = p && estado.selecionado ? { slug: estado.selecionado, perfil: p } : null;
  selecionarEmpresa(cnpj, { origem });
}

/** Quanto das emendas próprias do perfil foi para o CNPJ (líquido, como no perfil). */
function _valorDoPerfilPara(p, cnpj) {
  if (Array.isArray(p.empenhos_lista) && p.empenhos_lista.length) {
    let valor = 0, empenhos = 0;
    for (const e of p.empenhos_lista) if (e.fk === cnpj) { valor += e.v; empenhos += 1; }
    return empenhos ? { valor: Math.round(valor * 100) / 100, empenhos } : null;
  }
  const f = (p.top_favorecidos || []).find((x) => x.cnpj === cnpj);
  return f ? { valor: f.valor, empenhos: f.empenhos } : null;
}

/** Quadro "você veio do perfil de Fulano" na página do favorecido. */
function pintarOrigem(emp, origem) {
  const box = $('#e-origem');
  if (!origem) { box.hidden = true; box.innerHTML = ''; return; }
  const p = origem.perfil;
  const nome = escapar(p.nome);

  // emendas próprias: do perfil (mesmo número da barra clicada); se o CNPJ
  // não estiver lá, cai no que a página do favorecido registra para o autor
  let dele = _valorDoPerfilPara(p, emp.cnpj);
  if (!dele) {
    const a = (emp.autores || []).find((x) => x.slug === origem.slug);
    if (a) dele = { valor: a.valor, empenhos: a.empenhos };
  }
  const sec = ((p.apadrinhamento || {}).top_beneficiarios || [])
    .find((b) => b.cnpj === emp.cnpj);

  const partes = [];
  if (dele && dele.valor) {
    partes.push(`Das emendas de <strong>${nome}</strong>, ` +
      `<strong>${fmtBRL.format(dele.valor)}</strong> vieram para cá ` +
      `(${fmtNum.format(dele.empenhos)} ${dele.empenhos === 1 ? 'empenho' : 'empenhos'}).`);
  } else {
    partes.push(`Nenhuma emenda própria de <strong>${nome}</strong> teve este favorecido como destinatário.`);
  }
  if (sec && sec.valor) {
    partes.push(`Pelo orçamento secreto, ${dele && dele.valor ? 'mais ' : ''}` +
      `<strong class="origem-secreto">${fmtBRL.format(sec.valor)}</strong> ` +
      `foram indicados por ${nome} ` +
      `(estimativa a partir da ADPF 854 e da CMO; no Portal, esses empenhos aparecem em nome do relator-geral).`);
  }

  const podeFiltrar = dele && dele.valor && Array.isArray(p.empenhos_lista) && p.empenhos_lista.length;
  box.innerHTML =
    `<p class="origem-texto">${partes.join(' ')}</p>` +
    `<p class="origem-links">` +
    `<a href="#/${origem.slug}" data-acao="voltar">← Voltar ao perfil de ${nome}</a>` +
    (podeFiltrar ? `<a href="#/${origem.slug}" data-acao="filtrar">Filtrar o perfil por este favorecido</a>` : '') +
    `</p>`;
  box.hidden = false;

  box.querySelectorAll('a[data-acao]').forEach((link) => {
    link.addEventListener('click', async (ev) => {
      ev.preventDefault();
      await selecionar(origem.slug);
      if (link.dataset.acao === 'filtrar') {
        alternarFiltroPerfil('favorecido',
          { dim: 'favorecido', v: emp.cnpj, rot: emp.nome, cnpj: emp.cnpj });
      }
    });
  });
}

function tipoLegivel(tipo) {
  return { bancada: 'Bancada estadual', comissao: 'Comissão',
           relator: 'Relator-geral', parlamentar: 'Parlamentar' }[tipo] || '';
}

function rodapeEscopo(escopos) {
  if (!escopos) return '';
  const itens = Object.entries(escopos).sort((a, b) => b[1] - a[1])
    .map(([e, v]) => `${ROTULO_ESCOPO[e] || e}: ${moedaCurta(v)}`);
  return itens.length ? `Alcance dos empenhos — ${itens.join(' · ')}.` : '';
}

/* ----------------------------------------------------------------- gráficos */

/**
 * Barras horizontais de uma única série (slot 1). Valores negativos —
 * quando os cancelamentos superam os empenhos — usam o vermelho de status.
 */
/**
 * Colapsa uma lista: mostra os primeiros `limite` elementos e acrescenta um
 * botão "Ver todos" que revela o resto (e volta com "Ver menos"). O botão é
 * anexado a `destino`. Reutilizado pelos gráficos de barras e pela lista de
 * executores.
 */
function colapsarLista(elementos, destino, { limite = 5, antesDe = null } = {}) {
  if (!elementos || elementos.length <= limite) return;
  const ocultar = (esconder) => {
    for (let i = limite; i < elementos.length; i++) elementos[i].hidden = esconder;
  };
  ocultar(true);
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'ver-todos';
  btn.setAttribute('aria-expanded', 'false');
  btn.textContent = 'Ver todos';
  btn.addEventListener('click', () => {
    const abrir = btn.getAttribute('aria-expanded') === 'false';
    ocultar(!abrir);
    btn.setAttribute('aria-expanded', String(abrir));
    btn.textContent = abrir ? 'Ver menos' : 'Ver todos';
  });
  if (antesDe) destino.insertBefore(btn, antesDe);
  else destino.appendChild(btn);
}

function barras(chave, dados, opcoes = {}) {
  const alvo = document.querySelector(`[data-chart="${chave}"]`);
  if (!alvo) return;
  const bloco = alvo.closest('.bloco');
  alvo.innerHTML = '';

  if (!dados || !dados.length) {
    if (bloco) bloco.hidden = true;
    return;
  }
  if (bloco) bloco.hidden = false;

  const itens = opcoes.ordenar === false ? dados : [...dados].sort((a, b) => b.valor - a.valor);
  const maximo = Math.max(...itens.map((i) => Math.abs(i.valor))) || 1;

  const cont = document.createElement('div');
  cont.className = 'barras';

  for (const item of itens) {
    const clicavel = opcoes.aoClicar && (item.slug || item.cnpj || item._f);
    const linha = document.createElement(clicavel ? 'button' : 'div');
    linha.className = 'barra-linha' + (clicavel ? ' barra-clicavel' : '');
    if (clicavel) { linha.type = 'button'; } else { linha.tabIndex = 0; }

    const larg = (Math.abs(item.valor) / maximo) * 100;
    const negativa = item.valor < 0;

    const dica = [item.nome, fmtBRL.format(item.valor), item.extra]
      .filter(Boolean).join(' — ');

    linha.innerHTML =
      `<div class="barra-topo">` +
        `<span class="barra-nome" title="${escapar(item.nome)}">${escapar(item.nome)}</span>` +
        `<span class="barra-valor">${moedaCurta(item.valor)}</span>` +
      `</div>` +
      `<div class="barra-trilho">` +
        `<div class="barra-preenchida${negativa ? ' negativa' : ''}" style="width:${larg}%"></div>` +
      `</div>` +
      (item.nota ? `<p class="barra-nota">${escapar(item.nota)}</p>` : '') +
      `<span class="barra-dica" role="tooltip">${escapar(dica)}</span>`;

    if (clicavel) linha.addEventListener('click', () => opcoes.aoClicar(item));
    cont.appendChild(linha);
  }
  alvo.appendChild(cont);

  // Listas longas cansam: mostra as 5 maiores e deixa expandir. Só nos
  // gráficos ordenados por valor — séries cronológicas (ano) ficam inteiras.
  if (opcoes.ordenar !== false) colapsarLista([...cont.children], alvo);

  // A cor nunca carrega sentido sozinha: onde houver barra azul, explica.
  if (itens.some((i) => i.valor < 0)) {
    const nota = document.createElement('p');
    nota.className = 'legenda-negativa';
    nota.innerHTML = '<span class="amostra-negativa" aria-hidden="true"></span>' +
      'Barras em azul: os cancelamentos superaram os empenhos, ' +
      'e o saldo do período ficou negativo.';
    alvo.appendChild(nota);
  }

  if (opcoes.rodape) {
    const p = document.createElement('p');
    p.className = 'sem-dados';
    p.style.marginTop = '12px';
    p.textContent = opcoes.rodape;
    alvo.appendChild(p);
  }

  alvo.appendChild(criarAlternadorTabela(itens));
}

/** Toda visualização tem uma tabela equivalente (requisito de acessibilidade). */
function criarAlternadorTabela(itens) {
  const frag = document.createDocumentFragment();

  const botao = document.createElement('button');
  botao.type = 'button';
  botao.className = 'alternar-tabela';
  botao.textContent = 'Ver como tabela';
  botao.setAttribute('aria-expanded', 'false');

  const envolucro = document.createElement('div');
  envolucro.className = 'tabela-envolucro';
  envolucro.hidden = true;
  envolucro.innerHTML =
    '<table class="tabela-dados"><thead><tr>' +
    '<th scope="col">Destino</th><th scope="col">Valor</th><th scope="col">Detalhe</th>' +
    '</tr></thead><tbody>' +
    itens.map((i) =>
      `<tr><td>${escapar(i.nome)}</td>` +
      `<td class="num">${fmtBRL.format(i.valor)}</td>` +
      `<td>${escapar(i.extra || '—')}</td></tr>`).join('') +
    '</tbody></table>';

  botao.addEventListener('click', () => {
    const aberto = !envolucro.hidden;
    envolucro.hidden = aberto;
    botao.setAttribute('aria-expanded', String(!aberto));
    botao.textContent = aberto ? 'Ver como tabela' : 'Ocultar tabela';
  });

  frag.appendChild(botao);
  frag.appendChild(envolucro);
  return frag;
}

function escapar(s) {
  const div = document.createElement('div');
  div.textContent = s == null ? '' : String(s);
  return div.innerHTML;
}

document.addEventListener('DOMContentLoaded', iniciar);
