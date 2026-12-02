/* Aba Planejamento do contrato (D44): grade tipo Excel.
   A tela só prepara os valores: soma, saldo e cobertura aqui são PRÉVIA para o usuário ver enquanto digita.
   Quem calcula e grava é o servidor (faturamento/planejamento.py e painel.py), tudo de uma vez ao salvar.
   Valores em centavos inteiros para não errar soma com número quebrado. */
(function () {
  "use strict";
  var fonte = document.getElementById("plan-dados-iniciais");
  var grade = document.getElementById("plan-grade");
  if (!fonte || !grade) return;
  var D = JSON.parse(fonte.textContent);
  var corpo = grade.tBodies[0], form = document.getElementById("plan-form");
  var NOMES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"];
  var CHAVE_MES = {jan: 1, fev: 2, mar: 3, abr: 4, mai: 5, jun: 6, jul: 7, ago: 8, set: 9, out: 10, nov: 11, dez: 12};
  var meses = {}, movimentos = [], enviando = false;

  function $(id) { return document.getElementById(id); }
  function cents(txt) {
    var n = window.CamposUI ? CamposUI.normalizar(String(txt == null ? "" : txt)) : String(txt);
    if (!n || n === "-") return 0;
    var neg = n[0] === "-", p = n.replace("-", "").split(".");
    var c = parseInt(p[0] || "0", 10) * 100 + parseInt(((p[1] || "") + "00").slice(0, 2), 10);
    return neg ? -c : c;
  }
  function decimal(c) { var a = Math.abs(c); return (c < 0 ? "-" : "") + Math.floor(a / 100) + "." + String(a % 100).padStart(2, "0"); }
  function texto(c) { return c === 0 ? "" : CamposUI.formatarFinal(decimal(c), 2, true); }
  function texto0(c) { var r = Math.round(Math.abs(c) / 100); return (c < 0 ? "-" : "") + CamposUI.formatarFinal(String(r), 0, false); }
  function rotulo(k) { return NOMES[parseInt(k.slice(5), 10) - 1] + "/" + k.slice(2, 4); }
  function proximo(k) {
    var a = parseInt(k.slice(0, 4), 10), m = parseInt(k.slice(5), 10) + 1;
    if (m > 12) { m = 1; a += 1; }
    return a + "-" + String(m).padStart(2, "0");
  }
  function ordem() { return Object.keys(meses).sort(); }
  function linha(k) { return corpo.querySelector('tr[data-mes="' + k + '"]'); }

  D.meses.forEach(function (m) {
    var v = cents(m.projecao);
    meses[m.chave] = {orig: v, valor: v, cob: cents(m.cobertura), editavel: m.editavel, reprog: cents(m.a_reprogramar)};
  });

  function pintar(k) {
    var tr = linha(k); if (!tr) return;
    var inp = tr.querySelector(".plan-valor"), fixo = tr.querySelector(".plan-fixo");
    if (inp) inp.value = texto(meses[k].valor);
    if (fixo) fixo.textContent = CamposUI.formatarFinal(decimal(meses[k].valor), 2, true);
    tr.classList.toggle("plan-mudou", meses[k].valor !== meses[k].orig);
  }
  function ler(inp) { var k = inp.closest("tr").dataset.mes; meses[k].valor = cents(inp.value); linha(k).classList.toggle("plan-mudou", meses[k].valor !== meses[k].orig); }
  function sujo() { return movimentos.length > 0 || ordem().some(function (k) { return meses[k].valor !== meses[k].orig; }); }

  function recalcular() {
    var total = 0, programado = cents(D.fixo), saldo = cents(D.saldo_a_faturar);
    ordem().forEach(function (k) {
      var m = meses[k]; total += m.valor;
      if (k >= D.mes_atual) programado += Math.max(0, m.valor - m.cob);  // o BM do mês já cobre parte da projeção
    });
    var sem = saldo - programado, status, pct = saldo > 0 ? programado * 100 / saldo : null;
    if (Math.abs(saldo) <= 100 && Math.abs(programado) <= 100) { status = "sem_saldo"; pct = null; }
    else if (sem < -100) status = "acima_do_saldo";
    else if (Math.abs(sem) <= 100) status = "integral";
    else if (programado <= 100) status = "sem_programacao";
    else status = "parcial";
    $("plan-total").textContent = CamposUI.formatarFinal(decimal(total), 2, true) || "0,00";
    $("kpi-programado").textContent = "R$ " + texto0(programado);
    $("kpi-sem").textContent = "R$ " + texto0(sem);
    $("kpi-cobertura").textContent = pct === null ? "–" : pct.toFixed(1).replace(".", ",") + "%";
    var st = $("plan-status"), valor = "R$ " + CamposUI.formatarFinal(decimal(Math.abs(sem)), 2, true);
    st.className = "plan-status cob-" + status;
    st.innerHTML = {
      integral: "Todo o saldo a faturar está programado.",
      parcial: "Existe saldo sem programação: <b data-money>" + valor + "</b>.",
      sem_programacao: "Nenhum valor do saldo está programado.",
      acima_do_saldo: "O programado supera o saldo a faturar em <b data-money>" + valor + "</b>.",
      sem_saldo: "Não há saldo a faturar."
    }[status] + (sujo() ? " <small>(prévia: confirme salvando)</small>" : "");
    var aviso = $("plan-sujo"); if (aviso) aviso.hidden = !sujo();
    opcoesReprogramar();
    return sem;
  }

  /* --- linhas novas ----------------------------------------------------------------------------- */
  function criarLinha(k) {
    var tr = document.createElement("tr");
    tr.dataset.mes = k;
    tr.innerHTML = '<td><input type="checkbox" class="plan-marca" aria-label="Marcar ' + rotulo(k) + '"></td><td>' + rotulo(k) +
      '</td><td class="n">—</td><td class="n"><input class="plan-valor" data-formato="moeda" aria-label="Projeção de ' + rotulo(k) +
      '"></td><td class="n">—</td><td class="n">—</td><td class="n">—</td><td><span class="selo sp-vazio">Novo mês</span></td>' +
      '<td><button type="button" class="btn mini plan-zerar" title="Zerar a projeção deste mês">zerar</button></td>';
    corpo.appendChild(tr);
    if (window.CamposUI) CamposUI.iniciar(tr);
    meses[k] = {orig: 0, valor: 0, cob: 0, editavel: true, reprog: 0};
    return tr;
  }
  function garantir(k) {  // cria os meses que faltam até k (só para frente)
    var lista = ordem(), ultimo = lista[lista.length - 1];
    while (ultimo < k) { ultimo = proximo(ultimo); criarLinha(ultimo); }
    return meses[k];
  }
  function adicionar(n) {
    var lista = ordem(), k = lista[lista.length - 1];
    for (var i = 0; i < n; i++) { k = proximo(k); criarLinha(k); }
    recalcular();
  }

  /* --- teclado e colar do Excel ----------------------------------------------------------------- */
  function editaveis() { return Array.prototype.slice.call(corpo.querySelectorAll(".plan-valor")); }
  corpo.addEventListener("keydown", function (e) {
    if (!e.target.classList.contains("plan-valor")) return;
    var lista = editaveis(), i = lista.indexOf(e.target), alvo = null;
    if (e.key === "Enter" || e.key === "ArrowDown") alvo = lista[i + 1];
    else if (e.key === "ArrowUp") alvo = lista[i - 1];
    else return;
    e.preventDefault();
    if (!alvo && e.key !== "ArrowUp") { adicionar(1); alvo = editaveis()[i + 1]; }
    if (alvo) { alvo.focus(); alvo.select(); }
  });
  function mesDoTexto(t) {
    t = String(t || "").trim().toLowerCase(); var m;
    if ((m = t.match(/^(\d{4})-(\d{1,2})/))) return m[1] + "-" + m[2].padStart(2, "0");
    if ((m = t.match(/^\d{1,2}\/(\d{1,2})\/(\d{4})$/))) return m[2] + "-" + m[1].padStart(2, "0");
    if ((m = t.match(/^(\d{1,2})[\/.\-](\d{4}|\d{2})$/))) return (m[2].length === 2 ? "20" + m[2] : m[2]) + "-" + m[1].padStart(2, "0");
    if ((m = t.match(/^([a-zç]{3})[a-zç]*\.?[\/.\- ]*(\d{4}|\d{2})$/)) && CHAVE_MES[m[1]])
      return (m[2].length === 2 ? "20" + m[2] : m[2]) + "-" + String(CHAVE_MES[m[1]]).padStart(2, "0");
    return null;
  }
  corpo.addEventListener("paste", function (e) {
    if (!e.target.classList.contains("plan-valor")) return;
    var bruto = (e.clipboardData || window.clipboardData).getData("text");
    var linhas = bruto.replace(/\r/g, "").split("\n").filter(function (x, i, a) { return x.trim() !== "" || i < a.length - 1; });
    if (linhas.length <= 1 && bruto.indexOf("\t") < 0) return;  // um valor só: a máscara padrão resolve
    e.preventDefault(); e.stopPropagation();
    var ignorados = 0, k = e.target.closest("tr").dataset.mes;
    linhas.forEach(function (l) {
      var cel = l.split("\t"), mesTxt = cel.length > 1 ? mesDoTexto(cel[0]) : null, valor = cel[cel.length - 1];
      var alvo = mesTxt || k;
      if (alvo < D.mes_atual || (meses[alvo] && !meses[alvo].editavel)) { ignorados++; }
      else { garantir(alvo); meses[alvo].valor = cents(valor); pintar(alvo); }
      if (!mesTxt) k = proximo(k);
    });
    recalcular();
    if (ignorados) alert(ignorados + " valor(es) de meses já encerrados foram ignorados. Use Reprogramar para mover valores não realizados.");
  }, true);  // captura: roda antes da máscara do campo

  corpo.addEventListener("input", function (e) { if (e.target.classList.contains("plan-valor")) { ler(e.target); recalcular(); } });
  corpo.addEventListener("click", function (e) {
    var b = e.target.closest(".plan-zerar"); if (!b) return;
    var k = b.closest("tr").dataset.mes; meses[k].valor = 0; pintar(k); recalcular();
  });
  var todos = $("plan-todos");
  if (todos) todos.addEventListener("change", function () {
    corpo.querySelectorAll(".plan-marca").forEach(function (c) { c.checked = todos.checked; });
  });
  var add = $("plan-add");
  if (add) add.addEventListener("click", function () { adicionar(Math.max(1, Math.min(60, parseInt($("plan-n-meses").value, 10) || 1))); });

  /* --- distribuir (o servidor divide em centavos; a grade só soma) ------------------------------- */
  var dist = $("plan-dist");
  if (dist) dist.addEventListener("click", function () {
    var marcados = Array.prototype.map.call(corpo.querySelectorAll(".plan-marca:checked"), function (c) { return c.closest("tr").dataset.mes; });
    if (!marcados.length) { alert("Marque na primeira coluna os meses que vão receber o valor."); return; }
    var valor = cents($("plan-dist-valor").value);
    if (!valor) { valor = recalcular(); if (valor <= 0) { alert("Não há saldo sem programação. Informe o valor a distribuir."); return; } }
    var url = window.PLAN_URLS.distribuir + "?valor=" + decimal(valor) + marcados.map(function (k) { return "&mes=" + k; }).join("");
    fetch(url, {credentials: "same-origin"}).then(function (r) { return r.json(); }).then(function (j) {
      if (j.erro) { alert(j.erro); return; }
      Object.keys(j.partes).forEach(function (k) { meses[k].valor += cents(j.partes[k]); pintar(k); });
      $("plan-dist-valor").value = "";
      recalcular();
    });
  });

  /* --- reprogramar de um mês para outro --------------------------------------------------------- */
  function opcoesReprogramar() {
    var de = $("plan-de"), para = $("plan-para"); if (!de) return;
    var selDe = de.value, selPara = para.value;
    de.innerHTML = ""; para.innerHTML = "";
    ordem().forEach(function (k) {
      var m = meses[k];
      if (m.valor > 0) de.add(new Option(rotulo(k) + (k < D.mes_atual ? " (não realizado)" : "") + " · " + texto0(m.valor), k));
      if (m.editavel) para.add(new Option(rotulo(k), k));
    });
    if (selDe) de.value = selDe;
    if (selPara) para.value = selPara;
  }
  var mover = $("plan-mover");
  if (mover) {
    $("plan-de").addEventListener("change", function () {
      var m = meses[this.value]; if (!m) return;
      var sugestao = this.value < D.mes_atual ? Math.min(m.reprog || m.valor, m.valor) : m.valor;
      $("plan-mov-valor").value = texto(sugestao);
    });
    mover.addEventListener("click", function () {
      var de = $("plan-de").value, para = $("plan-para").value, v = cents($("plan-mov-valor").value);
      if (!de || !para || de === para) { alert("Escolha meses de origem e destino diferentes."); return; }
      if (v <= 0 || v > meses[de].valor) { alert("O valor deve ser maior que zero e no máximo o programado no mês de origem."); return; }
      meses[de].valor -= v; meses[para].valor += v;
      movimentos.push({de: de, para: para, valor: decimal(v)});
      pintar(de); pintar(para); $("plan-mov-valor").value = "";
      recalcular();
    });
  }

  /* --- salvar tudo de uma vez ------------------------------------------------------------------- */
  if (form) form.addEventListener("submit", function () {
    editaveis().forEach(ler);
    var valores = {};
    ordem().forEach(function (k) { if (meses[k].valor !== meses[k].orig) valores[k] = decimal(meses[k].valor); });
    var motivo = $("plan-motivo");
    $("plan-dados").value = JSON.stringify({valores: valores, movimentos: movimentos, motivo: motivo ? motivo.value : ""});
    enviando = true;
  });
  window.addEventListener("beforeunload", function (e) {
    if (!enviando && sujo()) { e.preventDefault(); e.returnValue = ""; }
  });

  /* --- erro ao salvar: a grade volta como o usuário deixou --------------------------------------- */
  if (D.pendente) {
    try {
      var p = JSON.parse(D.pendente);
      Object.keys(p.valores || {}).forEach(function (k) { if (garantir(k)) { meses[k].valor = cents(p.valores[k]); pintar(k); } });
      movimentos = p.movimentos || [];
      if ($("plan-motivo")) $("plan-motivo").value = p.motivo || "";
    } catch (err) { /* rascunho ilegível: começa da posição salva */ }
  }
  recalcular();
})();
