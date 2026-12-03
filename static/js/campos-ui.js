/* Campos numéricos no padrão brasileiro (item 1 dos testes de uso).
 *
 * Uso: <input data-formato="moeda|quantidade|percentual"> — ou qualquer <input inputmode="decimal">
 * (vira "decimal"). Só formata a exibição: o servidor recebe "1.234.567,89" e converte com
 * core.importacao.numero (Decimal). Nenhum cálculo financeiro acontece aqui.
 *
 * - milhares com ponto, decimais com vírgula, enquanto digita, sem pular o cursor;
 * - "." digitado sem vírgula no campo vira "," (teclado numérico);
 * - colar do Excel: "1.234,56", "1,234.56", "R$ 1.234", "1234.5", "(1.234,56)" → formato BR;
 * - moeda completa 2 casas ao sair do campo; alinhamento à direita (CSS).
 */
(function () {
  "use strict";
  var CASAS = { moeda: 2, quantidade: 4, percentual: 4, decimal: 4 };
  var COMPLETA = { moeda: true };

  function tipo(el) { return el.getAttribute("data-formato") || "decimal"; }

  function agrupar(inteiro) {
    inteiro = inteiro.replace(/^0+(?=\d)/, "");
    return inteiro.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  }

  /* Texto qualquer (inclusive colado) → "1234567.89" (ponto decimal), ou "" */
  function normalizar(texto) {
    var t = String(texto || "").replace(/R\$|\s| |%/g, "");
    var negativo = /^\(.*\)$/.test(t) || /^-/.test(t);
    t = t.replace(/[()\-]/g, "");
    if (!t) return "";
    var ultPonto = t.lastIndexOf("."), ultVirg = t.lastIndexOf(",");
    var dec = "";
    if (ultPonto >= 0 && ultVirg >= 0) dec = ultPonto > ultVirg ? "." : ",";
    else if (ultVirg >= 0) dec = ",";
    else if (ultPonto >= 0) {
      var depois = t.length - ultPonto - 1, pontos = (t.match(/\./g) || []).length;
      dec = (pontos === 1 && depois !== 3) ? "." : "";  // "1.500" = mil e quinhentos (padrão BR)
    }
    var partes = dec ? [t.slice(0, t.lastIndexOf(dec)), t.slice(t.lastIndexOf(dec) + 1)] : [t, ""];
    var inteiro = partes[0].replace(/\D/g, ""), fracao = partes[1].replace(/\D/g, "");
    if (!inteiro && !fracao) return "";
    return (negativo ? "-" : "") + (inteiro || "0") + (fracao ? "." + fracao : "");
  }

  /* Durante a digitação: mantém o que o usuário escreveu, só reagrupa os milhares */
  function formatarDigitando(valor, casas) {
    var negativo = /^\s*-/.test(valor);
    var v = valor.replace(/[^\d,]/g, "");
    var i = v.indexOf(",");
    var inteiro = i >= 0 ? v.slice(0, i) : v;
    var fracao = i >= 0 ? v.slice(i + 1).replace(/,/g, "").slice(0, casas) : null;
    if (!inteiro && fracao === null) return negativo ? "-" : "";
    return (negativo ? "-" : "") + agrupar(inteiro || "0") + (fracao !== null ? "," + fracao : "");
  }

  function formatarFinal(normal, casas, completa) {
    if (normal === "" || normal === "-") return "";
    var negativo = normal[0] === "-";
    var p = normal.replace("-", "").split(".");
    var fracao = (p[1] || "").slice(0, casas);
    if (completa) while (fracao.length < casas) fracao += "0";
    return (negativo ? "-" : "") + agrupar(p[0]) + (fracao ? "," + fracao : "");
  }

  function significativos(texto, ate) {  // dígitos e vírgula antes do cursor
    return (texto.slice(0, ate).match(/[\d,-]/g) || []).length;
  }

  function posicionar(el, alvo) {
    var n = 0, v = el.value;
    for (var i = 0; i < v.length; i++) {
      if (n >= alvo) { el.setSelectionRange(i, i); return; }
      if (/[\d,-]/.test(v[i])) n++;
    }
    el.setSelectionRange(v.length, v.length);
  }

  function ligar(el) {
    if (el.dataset.mascara) return;
    el.dataset.mascara = "1";
    var t = tipo(el), casas = CASAS[t] || 4;
    el.classList.add("campo-numero", "campo-" + t);
    if (!el.getAttribute("inputmode")) el.setAttribute("inputmode", "decimal");
    if (t === "moeda" && !el.getAttribute("placeholder")) el.setAttribute("placeholder", "0,00");
    if (el.value) el.value = formatarFinal(normalizar(el.value), casas, COMPLETA[t]);

    el.addEventListener("beforeinput", function (e) {
      if (e.data === "." && el.value.indexOf(",") < 0 && casas > 0) {  // ponto do teclado numérico
        e.preventDefault();
        var a = el.selectionStart, b = el.selectionEnd;
        el.setRangeText(",", a, b, "end");
        el.dispatchEvent(new Event("input", { bubbles: true }));
      }
    });
    el.addEventListener("input", function () {
      var alvo = significativos(el.value, el.selectionStart || 0);
      var novo = formatarDigitando(el.value, casas);
      if (novo !== el.value) { el.value = novo; posicionar(el, alvo); }
    });
    el.addEventListener("paste", function (e) {
      var texto = (e.clipboardData || window.clipboardData).getData("text");
      var tudo = el.selectionStart === 0 && el.selectionEnd === el.value.length;
      if (!tudo && el.value) return;  // colar no meio: deixa o navegador e reformata no input
      e.preventDefault();
      el.value = formatarFinal(normalizar(texto.split(/[\t\n]/)[0]), casas, COMPLETA[t]);
      el.dispatchEvent(new Event("input", { bubbles: true }));
    });
    el.addEventListener("blur", function () {
      var final = formatarFinal(normalizar(el.value), casas, COMPLETA[t]);
      if (final !== el.value) { el.value = final; el.dispatchEvent(new Event("change", { bubbles: true })); }
    });
  }

  function iniciar(raiz) {
    (raiz || document).querySelectorAll('input[data-formato], input[inputmode="decimal"]').forEach(ligar);
  }

  window.CamposUI = { iniciar: iniciar, normalizar: normalizar, formatarFinal: formatarFinal, formatarDigitando: formatarDigitando };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { iniciar(); });
  else iniciar();
  document.addEventListener("htmx:afterSwap", function (e) { iniciar(e.target); });
})();

/* Ícone de ajuda (ⓘ): abre ao passar o mouse, ao focar pelo teclado e ao clicar/tocar (Safari e celular);
 * Esc ou clique fora fecha. Só exibe texto: nenhum cálculo. */
(function () {
  "use strict";
  function fecharTodos(exceto) {
    document.querySelectorAll(".ajuda.aberta").forEach(function (a) {
      if (a !== exceto) { a.classList.remove("aberta"); var b = a.querySelector(".ajuda-icone"); if (b) b.setAttribute("aria-expanded", "false"); }
    });
  }
  document.addEventListener("click", function (ev) {
    var botao = ev.target.closest && ev.target.closest(".ajuda-icone");
    if (botao) {
      ev.preventDefault(); ev.stopPropagation();
      var caixa = botao.parentElement, abrir = !caixa.classList.contains("aberta");
      fecharTodos(caixa);
      caixa.classList.toggle("aberta", abrir);
      botao.setAttribute("aria-expanded", abrir ? "true" : "false");
      return;
    }
    if (!(ev.target.closest && ev.target.closest(".ajuda-texto"))) fecharTodos(null);
  });
  document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") fecharTodos(null); });
})();
