// Dados fictícios para as telas do manual. Substitui a ponte com o Python (api.py).
(() => {
  const eventos = [], fim = d => eventos.push({ tipo: 'fim', ok: true, erro: '', ...d });
  const lista = [
    { nome: 'COMPROVANTE 05012027 PIX.pdf', tipo: 'PIX Santander (12)', usar: true, pergunta: '', atencao: false },
    { nome: 'COMPROVANTE 05012027 BOL.pdf', tipo: 'Boleto Santander (9)', usar: true, pergunta: '', atencao: false },
    { nome: 'FOLHA 45.000,00.pdf', tipo: 'Folha de pagamento, R$ 45.000,00', usar: true, pergunta: '', atencao: false },
    { nome: 'Contrato assinado.pdf', tipo: 'Não reconhecido, será ignorado', usar: false, pergunta: '', atencao: true }];
  const estado = (etapa, arquivos = lista) => ({ etapa, data: etapa ? '2027-01-05' : '', arquivos });
  const titulo = (t, credor, valor) => ({ titulo: t, credor, valor });
  const cruzamento = sugestoes => ({ automaticos: sugestoes.length ? 19 : 21, sem_titulo: ['PAPELARIA AURORA'], sugestoes });
  const sugestoes = [
    { nome: 'CASA DO CONSTRUTOR', valor: 'R$ 1.250,00', motivo: 'soma de 2 títulos do mesmo credor', opcoes: [
      { titulos: [titulo('80101', 'Casa do Construtor Ltda', 'R$ 800,00'), titulo('80102', 'Casa do Construtor Ltda', 'R$ 450,00')], extras: [] }] },
    { nome: 'JS SERVICOS', valor: 'R$ 640,00', motivo: 'valor igual, mas o credor tem outro nome', opcoes: [
      { titulos: [titulo('80115', 'José da Silva Reformas', 'R$ 640,00')], extras: [] }] }];
  window.__fim = fim;
  window.__eventos = eventos;
  window.pywebview = { api: {
    inicio: async () => ({ nome: 'Anexa Fácil', versao: window.__versao, aviso: '', login: 'maria.exemplo', hoje: '2027-01-05',
      fim_semana: '2027-01-11', tipos: { NF: 'Nota fiscal', NFS: 'Nota de serviço', REC: 'Recibo', FAT: 'Fatura', DAM: 'Guia municipal', BO: 'Boleto' },
      comprovantes: estado(0, []) }),
    eventos: async () => eventos.splice(0),
    adicionar_arquivos: async () => ({ ...estado(0), data_sugerida: '2027-01-05' }),
    separar: async () => (fim({ modulo: 'comprovantes', acao: 'separar', avisos: [], total: 22, estado: estado(1) }), { ok: true }),
    emitir: async () => (fim({ modulo: 'comprovantes', acao: 'emitir', cruzamento: cruzamento(sugestoes), estado: estado(2) }), { ok: true }),
    confirmar: async () => ({ confirmadas: 2, pares: [], cruzamento: cruzamento([]) }),
    anexar: async () => (fim({ modulo: 'comprovantes', acao: 'anexar', confirmados: 21, incertos: 0, falhas: 1,
      pendentes: [{ titulo: '80107', nome: 'FERRAGENS UNIAO', motivo: 'título não encontrado' }], estado: estado(0) }), { ok: true }),
    baixar_notas: async () => ({ ok: true }),
  } };
  const pdfs = {};
  const notas = acao => fim({ modulo: 'notas', acao, pdfs, pasta: '', retiradas: 24,
    contagem: { OK: 25, CONFERIR: 1, 'SEM DOCUMENTO': 1 }, pendentes: [
      { titulo: '80212', documento: 'FAT 3410', credor: 'Locadora Horizonte Ltda', valor: 'R$ 1.600,00', situacao: 'SEM DOCUMENTO', detalhe: 'nenhum anexo no SIENGE' },
      { titulo: '80220', documento: 'NF 574', credor: 'Cimentos Aurora Ltda', valor: 'R$ 4.300,00', situacao: 'CONFERIR', detalhe: 'confira se a página 2 é da nota ou de um boleto' }] });
  window.__notas = () => notas('notas');
  window.pywebview.api.gerar_notas = async f => {
    pdfs[f] = { caminho: '', paginas: f === 'completo' ? 31 : 30 }; notas('gerar'); return { ok: true };
  };
})();
