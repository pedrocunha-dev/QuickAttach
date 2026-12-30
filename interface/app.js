'use strict';
// Textos vindos de arquivos e do SIENGE entram sempre como texto (textContent), nunca como HTML.
const $ = id => document.getElementById(id);
const PADRAO = ['NF', 'NFS', 'REC', 'FAT'];
let api, rodando = '', estado = null, sugestoes = [], alerta = '', cruzamento = null, nomesTipos = {};

function el(tag, props = {}, ...filhos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k in e ? e[k] = v : e.setAttribute(k, v);
  e.append(...filhos.filter(f => f !== null && f !== undefined && f !== ''));
  return e;
}
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
const dataBR = iso => iso.split('-').reverse().join('/');
const dataISO = br => br.trim().split('/').reverse().join('-');   // o Python confere se é uma data válida
for (const c of document.querySelectorAll('input.data')) c.addEventListener('input', () => {
  if (c.selectionStart < c.value.length) return;   // corrigindo no meio: não mexe
  const d = c.value.replace(/\D/g, '').slice(0, 8);
  c.value = [d.slice(0, 2), d.slice(2, 4), d.slice(4)].filter(Boolean).join('/');
});

function perguntar(titulo, texto, { sim = 'Sim', nao = 'Não', campo = null } = {}) {
  $('d-titulo').textContent = titulo; $('d-texto').textContent = texto;
  $('d-sim').textContent = sim; $('d-nao').textContent = nao; $('d-nao').hidden = !nao;
  $('d-campo').hidden = campo === null; $('d-campo').value = campo || '';
  const d = $('dialogo'); d.returnValue = 'nao'; d.showModal();
  $(campo === null ? 'd-sim' : 'd-campo').focus();
  return new Promise(ok => d.addEventListener('close',
    () => ok(d.returnValue === 'sim' ? (campo === null ? true : $('d-campo').value) : false), { once: true }));
}
const avisar = (titulo, texto) => perguntar(titulo, texto, { sim: 'Entendi', nao: '' });
$('d-campo').addEventListener('keydown', e => {   // Enter confirma (o 1º botão do formulário é o "não")
  if (e.key === 'Enter') { e.preventDefault(); $('d-sim').click(); }
});

function mostrarTela(nome) {
  for (const s of document.querySelectorAll('main > section')) s.hidden = s.id !== `tela-${nome}`;
  for (const b of document.querySelectorAll('[data-tela]'))
    b.dataset.tela === nome ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current');
  document.querySelector('main').scrollTop = 0;
}

function travar() {
  for (const b of document.querySelectorAll('main button, main input')) {
    if (!b.closest('.resultado') && !b.dataset.ir) b.disabled = !!rodando;
  }
  $('andamento').hidden = !rodando && !$('detalhes').textContent;
  $('giro').hidden = $('parar').hidden = !rodando;
  if (estado) $('c-data').disabled = !!rodando || estado.etapa > 0;
}

function resultado(onde, classe, titulo, ...partes) {
  const r = el('div', { className: `resultado ${classe}` }, el('h2', { textContent: titulo }), ...partes);
  $(onde).replaceChildren(r);
  r.scrollIntoView({ block: 'nearest' });
}
const paragrafo = t => el('p', { textContent: t });
function tabela(titulos, linhas) {
  return el('table', {}, el('tr', {}, ...titulos.map(t => el('th', { textContent: t }))),
    ...linhas.map(l => el('tr', {}, ...l.map(c => el('td', { textContent: c, className: /^R\$ [\d.,]+$/.test(c) ? 'valor' : '' })))));
}

async function iniciar(modulo, texto, chamada, onde) {
  const r = await chamada();
  if (r.erro) {
    if (r.erro.includes('Configurações')) mostrarTela('config');
    return avisar('Falta uma informação', r.erro);
  }
  $(onde).replaceChildren();
  rodando = modulo; alerta = '';
  $('detalhes').textContent = ''; $('status').textContent = texto;
  $('barra').firstElementChild.style.width = '0';
  travar();
}

// ── Comprovantes ──────────────────────────────────────────────────────────
function desenhar(e) {
  estado = e;
  const revisando = e.etapa === 2 && sugestoes.length > 0;
  [0, 1, 2].forEach(n => {
    $(`passo-${n}`).classList.toggle('ativo', e.etapa === n && !(n === 2 && revisando));
    $(`passo-${n}`).classList.toggle('pronto', e.etapa > n);
  });
  $('passo-revisao').hidden = !revisando;
  $('passo-revisao').classList.toggle('ativo', revisando);
  $('c-recomecar').hidden = e.etapa === 0;
  $('c-limpar').hidden = e.arquivos.length < 2;
  if (e.data) $('c-data').value = dataBR(e.data);
  $('c-arquivos').replaceChildren(...e.arquivos.map((a, i) => el('li', { className: a.atencao ? 'atencao' : '' },
    el('span', { textContent: a.nome }), el('span', { className: 'tipo', textContent: a.tipo }),
    el('button', { className: 'simples', textContent: 'Remover', 'aria-label': `Remover ${a.nome}`,
      onclick: async () => desenhar(await api.remover_arquivo(i)) }))));
  travar();
}

async function perguntasDosArquivos() {
  for (let i = 0; i < estado.arquivos.length; i++) {
    const nome = estado.arquivos[i].nome;
    if (estado.arquivos[i].pergunta === 'folha') {
      const sim = await perguntar('Este arquivo é a folha de pagamento?',
        `Não foi possível ler o conteúdo de:\n${nome}`, { sim: 'É a folha', nao: 'Não é' });
      desenhar(await api.responder_folha(i, sim));
    }
    let dica = '';
    while (estado.arquivos[i].pergunta === 'valor') {
      const valor = await perguntar('Qual é o valor total da folha?',
        `${dica}Ele aparece como "Valor Total" no comprovante e serve para encontrar o título no SIENGE.\n${nome}`,
        { sim: 'Confirmar', nao: 'Deixar sem valor', campo: '' });
      if (!valor) break;
      const r = await api.responder_folha(i, true, valor);
      dica = r.erro ? `${r.erro}\n\n` : '';
      desenhar(r);
    }
  }
}

$('c-adicionar').onclick = async () => {
  const antes = estado.arquivos.filter(a => a.usar).length, anterior = $('c-data').value;
  const quantos = estado.arquivos.length;
  const r = await api.adicionar_arquivos();
  if (r.arquivos.length === quantos) return;
  $('c-resultado').replaceChildren();
  desenhar(r);
  if (r.data_sugerida) {
    const nova = dataBR(r.data_sugerida);
    $('c-data').value = nova;
    if (antes && anterior && anterior !== nova)
      await avisar('A data do lote mudou', `Era ${anterior} e passou para ${nova}, ` +
        'por causa dos arquivos adicionados. Confira antes de continuar.');
  }
  await perguntasDosArquivos();
};
$('c-limpar').onclick = async () => desenhar(await api.recomecar());
$('c-recomecar').onclick = async () => {
  if (await perguntar('Recomeçar do início?', 'A lista de arquivos será limpa. O que ainda não foi anexado no SIENGE ' +
    'precisará ser enviado de novo.', { sim: 'Recomeçar', nao: 'Voltar' })) {
    sugestoes = []; $('c-resultado').replaceChildren(); desenhar(await api.recomecar());
  }
};
$('c-separar').onclick = () => iniciar('comprovantes', 'Separando os comprovantes…',
  () => api.separar(dataISO($('c-data').value)), 'c-resultado');
$('c-emitir').onclick = () => iniciar('comprovantes', 'Abrindo o SIENGE…',
  () => api.emitir($('c-empresa').value), 'c-resultado');
$('c-anexar').onclick = () => iniciar('comprovantes', 'Abrindo o SIENGE…', () => api.anexar(), 'c-resultado');

function desenharSugestoes() {
  $('c-sugestoes').replaceChildren(...sugestoes.map((s, i) => {
    const opcao = (n, conteudo) => el('label', {},
      el('input', { type: 'radio', name: `s${i}`, value: n, checked: n === -1, onchange: contar }), conteudo);
    return el('fieldset', { className: 'sugestao' },
      el('legend', { textContent: [s.nome, s.valor].filter(Boolean).join('  ·  ') }),
      paragrafo(s.motivo.charAt(0).toUpperCase() + s.motivo.slice(1)),
      ...s.opcoes.map((o, n) => opcao(n, el('table', {},
        ...o.titulos.map(t => el('tr', {}, el('td', { textContent: `Título ${t.titulo}` }),
          el('td', { textContent: t.credor }), el('td', { className: 'valor', textContent: t.valor }))),
        ...o.extras.map(x => el('tr', {}, el('td', { textContent: '+ comprovante' }),
          el('td', { textContent: x.nome }), el('td', { className: 'valor', textContent: x.valor })))))),
      opcao(-1, el('span', { textContent: 'Não associar' })));
  }));
  contar();
}
function escolhas() {
  return sugestoes.map((_, i) => Number(document.querySelector(`input[name=s${i}]:checked`).value));
}
function contar() {
  $('c-contador').textContent = `${escolhas().filter(n => n >= 0).length} de ${sugestoes.length} associados`;
}
$('c-confirmar').onclick = async () => {
  const nenhum = escolhas().filter(n => n < 0).length;
  if (nenhum && !await perguntar('Concluir a conferência?',
    `${plural(nenhum, 'comprovante ficará', 'comprovantes ficarão')} sem associação e não ` +
    `${nenhum === 1 ? 'será anexado' : 'serão anexados'}.`, { sim: 'Concluir', nao: 'Voltar' })) return;
  const r = await api.confirmar(escolhas());
  if (r.erro) return avisar('Escolha repetida', r.erro);
  sugestoes = []; mostrarCruzamento(r.cruzamento); desenhar(estado);
};
function mostrarCruzamento(c) {
  cruzamento = c;
  $('c-resumo').textContent = `${plural(c.automaticos, 'comprovante pronto', 'comprovantes prontos')} para anexar.` +
    (c.sem_titulo.length ? ` Sem título: ${c.sem_titulo.join(', ')}.` : '');
}

function fimComprovantes(e) {
  if (!e.ok) {
    if (e.estado) desenhar(e.estado);
    return resultado('c-resultado', 'erro', 'Não foi possível concluir', paragrafo(e.erro));
  }
  if (e.acao === 'separar') {
    $('c-feito-0').textContent = `${plural(e.total, 'comprovante separado', 'comprovantes separados')} em ${dataBR(e.estado.data)}.`;
    if (e.avisos.length) resultado('c-resultado', 'atencao', 'Confira estes pontos',
      el('ul', {}, ...e.avisos.map(a => el('li', { textContent: a }))));
  } else if (e.acao === 'emitir') {
    sugestoes = e.cruzamento.sugestoes;
    mostrarCruzamento(e.cruzamento);
    $('c-feito-1').textContent = `${plural(e.cruzamento.automaticos, 'comprovante associado', 'comprovantes associados')} automaticamente.`;
    desenharSugestoes();
  } else if (e.acao === 'anexar') {
    const tudo = !e.pendentes.length && !e.falhas && !e.incertos;
    resultado('c-resultado', tudo ? 'bom' : 'atencao',
      tudo ? 'Todos os comprovantes foram anexados' : 'Alguns comprovantes precisam de atenção',
      paragrafo(`${e.confirmados} confirmados, ${e.incertos} sem confirmação, ${e.falhas} não anexados.`),
      tudo ? '' : tabela(['Título', 'Comprovante', 'Motivo'], e.pendentes.map(p => [p.titulo, p.nome, p.motivo])),
      tudo ? '' : paragrafo('Para tentar de novo, refaça os passos: a lista de arquivos foi mantida e o que já está anexado é pulado.'));
  }
  desenhar(e.estado);
}

// ── Notas ─────────────────────────────────────────────────────────────────
const origem = () => document.querySelector('input[name=origem]:checked').value;
function desenharTipos(tipos, marcados = PADRAO) {
  $('n-tipos').replaceChildren(...tipos.map(t => el('label', {},
    el('input', { type: 'checkbox', value: t.tipo, checked: marcados.includes(t.tipo) }),
    el('span', { textContent: !t.nome ? t.tipo : t.tipo === 'TODOS' ? t.nome : `${t.nome} (${t.tipo})` }),
    t.n ? el('small', { textContent: t.n }) : '')));
}
const tiposGerais = () => [...Object.entries(nomesTipos).map(([tipo, nome]) => ({ tipo, nome })),
  { tipo: 'TODOS', nome: 'Todos os títulos' }];
const tiposMarcados = () => [...document.querySelectorAll('#n-tipos input:checked')].map(i => i.value);
let periodoPdf = null;
function trocarOrigem() {
  const pdf = origem() === 'pdf';
  $('n-pdf').hidden = !pdf; $('n-sienge').hidden = pdf;
  if (pdf && periodoPdf) mostrarPeriodo(periodoPdf);
  else desenharTipos(tiposGerais());
}
function mostrarPeriodo(p, marcados) {
  periodoPdf = p;
  $('n-periodo').textContent = `${p.empresa}, vencimentos de ${p.inicio} a ${p.fim}: ${plural(p.total, 'título', 'títulos')}.`;
  desenharTipos(p.tipos, marcados);
}
for (const r of document.querySelectorAll('input[name=origem]')) r.onchange = trocarOrigem;
$('n-escolher').onclick = async () => {
  const r = await api.escolher_relatorio();
  if (r.erro) return avisar('Este relatório não pode ser usado', r.erro);
  if (r.empresa) { $('n-resultado').replaceChildren(); mostrarPeriodo(r); }
};
$('n-baixar').onclick = () => iniciar('notas', 'Abrindo o SIENGE…', () => api.baixar_notas({
  origem: origem(), inicio: dataISO($('n-inicio').value), fim: dataISO($('n-fim').value), empresa: $('n-empresa').value,
  tipos: tiposMarcados(), refazer: $('n-refazer').checked }), 'n-resultado');

const SITUACAO = { 'SEM DOCUMENTO': 'Sem documento', CONFERIR: 'Conferir', 'FALHA NO DOWNLOAD': 'Falha no download' };
const FORMATOS = [
  ['completo', 'PDF com relatório de conferências + documentos', 'Começa com as pendências e os títulos sem anexo. Para conferir e enviar à obra.'],
  ['documentos', 'PDF somente com documentos', 'Os mesmos documentos, na mesma ordem, sem o relatório.']];
function fimNotas(e) {
  if (!e.contagem) return resultado('n-resultado', 'erro', 'Não foi possível concluir', paragrafo(e.erro));
  $('n-refazer').checked = false;
  const total = Object.values(e.contagem).reduce((a, b) => a + b, 0), ok = e.contagem.OK || 0;
  const botao = (texto, classe, onclick) => el('button', { className: classe, textContent: texto, onclick });
  const abrir = alvo => async () => { const r = await api.abrir(alvo); if (r.erro) avisar('Não foi possível abrir', r.erro); };
  const opcoes = FORMATOS.map(([formato, nome, texto]) => {
    const pdf = e.pdfs[formato];
    return el('div', { className: 'formato' },
      el('div', {}, el('strong', { textContent: nome }), paragrafo(pdf ? `Pronto, com ${plural(pdf.paginas, 'página', 'páginas')}.` : texto)),
      pdf ? botao('Abrir PDF', 'principal', abrir(pdf.caminho))
        : botao('Gerar', 'secundario', () => iniciar('notas', 'Montando o PDF…', () => api.gerar_notas(formato), 'n-resultado')));
  });
  resultado('n-resultado', ok === total ? 'bom' : 'atencao',
    ok === total ? 'Conferência concluída' : `Conferência concluída, com ${plural(total - ok, 'título para conferir', 'títulos para conferir')}`,
    paragrafo(`${ok} de ${plural(total, 'título', 'títulos')} sem pendência.` +
      (e.retiradas ? ` ${plural(e.retiradas, 'página de boleto ou comprovante fica', 'páginas de boleto ou comprovante ficam')} de fora.` : '')),
    e.pendentes.length ? tabela(['Título', 'Documento', 'Credor', 'Valor', 'Situação'], e.pendentes.map(p =>
      [p.titulo, p.documento, p.credor, p.valor, SITUACAO[p.situacao] + (p.detalhe ? `: ${p.detalhe}` : '')])) : '',
    el('h2', { textContent: 'Escolha o formato do PDF' }), paragrafo('Você pode gerar um ou os dois.'), ...opcoes,
    el('div', { className: 'linha' }, botao('Abrir pasta', 'simples', abrir(e.pasta))));
  if (!e.ok) avisar('Não foi possível gerar o PDF', e.erro);
}

// ── Configurações ─────────────────────────────────────────────────────────
$('f-credenciais').onsubmit = async ev => {
  ev.preventDefault();
  const r = await api.salvar_credenciais($('k-login').value, $('k-senha').value);
  if (r.erro) return avisar('Falta uma informação', r.erro);
  $('k-senha').value = '';
  avisar('Acesso salvo', `O programa vai entrar no SIENGE com o usuário ${r.login}.`);
};

// ── Andamento ─────────────────────────────────────────────────────────────
function tratar(e) {
  if (e.tipo === 'log') {
    const d = $('detalhes'), noFim = d.scrollHeight - d.scrollTop - d.clientHeight < 40;
    d.append(`${e.texto}\n`);
    if (noFim) d.scrollTop = d.scrollHeight;
    if (e.texto.startsWith('[2] Aguardando login') && !alerta)
      $('status').textContent = 'No navegador que abriu, digite o código que o SIENGE enviou por e-mail, se ele pedir.';
  } else if (e.tipo === 'alerta') {
    alerta = $('status').textContent = e.texto;
  } else if (e.tipo === 'login_ok') {
    alerta = ''; $('status').textContent = 'Trabalhando no SIENGE. Não feche o navegador que abriu.';
  } else if (e.tipo === 'progresso') {
    $('status').textContent = `${e.feito} de ${e.total} ${rodando === 'notas' ? 'títulos' : 'anexos'}. Não feche o navegador que abriu.`;
    $('barra').firstElementChild.style.width = `${100 * e.feito / e.total}%`;
  } else if (e.tipo === 'fim') {
    rodando = '';
    $('status').textContent = e.ok ? 'Concluído.' : e.erro;
    $('barra').firstElementChild.style.width = e.ok ? '100%' : '0';
    travar();
    (e.modulo === 'notas' ? fimNotas : fimComprovantes)(e);
  }
}
async function acompanhar() {
  try { (await api.eventos()).forEach(tratar); } catch (erro) { console.error(erro); }
  setTimeout(acompanhar, 250);
}
$('ver-detalhes').onclick = () => {
  const d = $('detalhes'); d.hidden = !d.hidden; d.scrollTop = d.scrollHeight;
  $('ver-detalhes').setAttribute('aria-expanded', !d.hidden);
};
$('parar').onclick = async () => {
  if (await perguntar('Parar agora?', 'O navegador do SIENGE será fechado. O que já foi feito fica salvo.',
    { sim: 'Parar', nao: 'Continuar' })) api.cancelar();
};

async function comecar() {
  if (api) return;
  api = window.pywebview.api;
  for (const b of document.querySelectorAll('[data-tela], [data-ir]'))
    b.onclick = () => mostrarTela(b.dataset.tela || b.dataset.ir);
  const i = await api.inicio();
  nomesTipos = i.tipos;
  document.title = $('nome').textContent = i.nome;
  $('versao').textContent = `Versão ${i.versao}`;
  $('aviso-geral').hidden = !i.aviso; $('aviso-geral').textContent = i.aviso;
  $('c-data').value = $('n-inicio').value = dataBR(i.hoje); $('n-fim').value = dataBR(i.fim_semana);
  $('k-login').value = i.login;
  desenhar(i.comprovantes); trocarOrigem(); mostrarTela(i.login ? 'inicio' : 'config');
  acompanhar();
}
if (window.pywebview?.api?.inicio) comecar(); else window.addEventListener('pywebviewready', comecar);
