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

/* Ajuda contextual: posicionamento de interface, sem alterar os textos do glossário. */
(function () {
  "use strict";
  var atual=null;
  function fechar(caixa) {
    if(!caixa)return;
    caixa.classList.remove("aberta");
    var b=caixa.querySelector(".ajuda-icone"),t=caixa.querySelector(".ajuda-texto");
    if(b)b.setAttribute("aria-expanded","false");
    if(t){t.style.removeProperty("left");t.style.removeProperty("top");}
    if(atual===caixa)atual=null;
  }
  function posicionar(caixa) {
    var b=caixa.querySelector(".ajuda-icone"),t=caixa.querySelector(".ajuda-texto");
    if(!b||!t)return;
    var r=b.getBoundingClientRect(),w=t.getBoundingClientRect().width,h=t.getBoundingClientRect().height;
    var vw=document.documentElement.clientWidth,vh=document.documentElement.clientHeight;
    var x=Math.max(12,Math.min(r.left+(r.width-w)/2,vw-w-12));
    var y=r.bottom+8;
    if(y+h>vh-12&&r.top-h-8>=12)y=r.top-h-8;
    y=Math.max(12,Math.min(y,vh-h-12));
    t.style.left=x+"px";t.style.top=y+"px";
  }
  function abrir(caixa) {
    if(atual&&atual!==caixa)fechar(atual);
    atual=caixa;caixa.classList.add("aberta");
    var b=caixa.querySelector(".ajuda-icone");if(b)b.setAttribute("aria-expanded","true");
    posicionar(caixa);
  }
  function alvo(e){return e.target.closest&&e.target.closest(".ajuda");}
  document.addEventListener("pointerover",function(e){
    var a=alvo(e);if(e.pointerType==="mouse"&&a&&!a.contains(e.relatedTarget)&&!a.classList.contains("ajuda-suprimida"))abrir(a);
  });
  document.addEventListener("pointerout",function(e){
    var a=alvo(e);if(e.pointerType==="mouse"&&a&&!a.contains(e.relatedTarget)){a.classList.remove("ajuda-suprimida");if(!a.contains(document.activeElement)&&!a.classList.contains("ajuda-fixada"))fechar(a);}
  });
  document.addEventListener("focusin",function(e){
    var a=alvo(e);if(a&&e.target.matches(".ajuda-icone:focus-visible")&&!a.classList.contains("ajuda-suprimida"))abrir(a);
  });
  document.addEventListener("focusout",function(e){
    var a=alvo(e);if(a&&!a.contains(e.relatedTarget)){a.classList.remove("ajuda-suprimida","ajuda-fixada");fechar(a);}
  });
  document.addEventListener("click",function(e){
    var b=e.target.closest&&e.target.closest(".ajuda-icone");
    if(b){e.preventDefault();e.stopPropagation();var a=b.closest(".ajuda");
      if(a.classList.contains("ajuda-fixada")){a.classList.remove("ajuda-fixada");a.classList.add("ajuda-suprimida");fechar(a);}
      else{a.classList.remove("ajuda-suprimida");a.classList.add("ajuda-fixada");abrir(a);}return;}
    if(atual&&!atual.contains(e.target)){atual.classList.remove("ajuda-fixada");fechar(atual);}
  });
  document.addEventListener("keydown",function(e){if(e.key==="Escape"&&atual){atual.classList.remove("ajuda-fixada");atual.classList.add("ajuda-suprimida");fechar(atual);}});
  window.addEventListener("resize",function(){if(atual)posicionar(atual);});
  window.addEventListener("scroll",function(){if(atual)posicionar(atual);},true);
})();
 
/* Filtros de compras: o select nativo continua sendo a fonte dos parâmetros GET.
   Checkboxes sem name apenas espelham option.selected. Nenhum cálculo financeiro. */
(function () {
  "use strict";
  function normal(s) { return String(s).normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase(); }
  function el(tag, cls, text) { var n=document.createElement(tag); if(cls)n.className=cls; if(text)n.textContent=text; return n; }
  function setup(select) {
    if(select.dataset.multifiltroAtivo)return;
    select.dataset.multifiltroAtivo="1";
    var box=el("div","multi-filtro"), trigger=el("button","multi-filtro-trigger"), panel=el("div","multi-filtro-painel");
    trigger.type="button"; trigger.setAttribute("aria-expanded","false"); panel.hidden=true;
    panel.id=select.id+"-opcoes"; trigger.setAttribute("aria-controls",panel.id);
    var label=document.querySelector('label[for="'+select.id+'"]');
    if(label){label.id=select.id+"-rotulo";trigger.setAttribute("aria-labelledby",label.id+" "+select.id+"-resumo");}
    var resumo=el("span","multi-filtro-resumo"); resumo.id=select.id+"-resumo";trigger.appendChild(resumo);
    trigger.appendChild(el("span","multi-filtro-seta","▾"));
    var busca=el("input","multi-filtro-busca"); busca.type="search";busca.placeholder="Buscar opções";busca.setAttribute("aria-label","Buscar "+(label?label.textContent:"opções"));
    var clear=el("button","btn mini","Limpar seleção");clear.type="button";
    var list=el("div","multi-filtro-lista"), empty=el("p","mut","Nenhuma opção encontrada.");empty.hidden=true;
    panel.appendChild(busca);panel.appendChild(clear);panel.appendChild(list);panel.appendChild(empty);
    var entries=Array.from(select.options).map(function(o){var row=el("label","multi-filtro-opcao"),check=el("input");check.type="checkbox";check.checked=o.selected;check.disabled=o.disabled;row.appendChild(check);row.appendChild(el("span","",o.textContent));list.appendChild(row);check.addEventListener("change",function(){o.selected=check.checked;sync();select.dispatchEvent(new Event("change",{bubbles:true}));});return {o:o,row:row,check:check};});
    function sync(){var chosen=entries.filter(function(e){e.check.checked=e.o.selected;return e.o.selected;});resumo.textContent=chosen.length===0?"Todos":chosen.length===1?chosen[0].o.textContent:chosen.length+" selecionados";trigger.classList.toggle("selecionado",chosen.length>0);}
    function close(){panel.hidden=true;trigger.setAttribute("aria-expanded","false");}
    function open(){document.querySelectorAll(".multi-filtro-trigger[aria-expanded=true]").forEach(function(b){if(b!==trigger)b.click();});panel.hidden=false;trigger.setAttribute("aria-expanded","true");busca.focus();}
    trigger.addEventListener("click",function(){if(panel.hidden)open();else close();});
    busca.addEventListener("input",function(){var term=normal(busca.value),found=false;entries.forEach(function(e){e.row.hidden=normal(e.o.textContent).indexOf(term)===-1;if(!e.row.hidden)found=true;});empty.hidden=found;});
    busca.addEventListener("keydown",function(e){if(e.key==="Enter")e.preventDefault();});
    clear.addEventListener("click",function(){entries.forEach(function(e){e.o.selected=false;});sync();select.dispatchEvent(new Event("change",{bubbles:true}));});
    box.addEventListener("keydown",function(e){if(e.key==="Escape"&&!panel.hidden){e.preventDefault();close();trigger.focus();}});
    document.addEventListener("click",function(e){if(!box.contains(e.target))close();});
    if(select.form)select.form.addEventListener("submit",close);
    select.addEventListener("change",sync);box.appendChild(trigger);box.appendChild(panel);select.insertAdjacentElement("afterend",box);select.hidden=true;sync();
  }
  function init(root){(root||document).querySelectorAll("select[data-multifiltro]").forEach(setup);
    (root||document).querySelectorAll(".custos-itens-form").forEach(function(form){if(form.dataset.selecaoAtiva)return;form.dataset.selecaoAtiva="1";var counter=form.querySelector("[data-selecao-itens]"),master=form.querySelector("thead input[type=checkbox]");if(!counter)return;function update(){var checks=Array.from(form.querySelectorAll("input[name=sel]")),selected=checks.filter(function(c){return c.checked;});counter.textContent=selected.length+" selecionado(s) nesta página";if(master){master.checked=checks.length>0&&selected.length===checks.length;master.indeterminate=selected.length>0&&selected.length<checks.length;}}form.addEventListener("change",update);update();});
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",function(){init();});else init();
  document.addEventListener("htmx:afterSwap",function(e){init(e.target);});
})();
