// EntradasRoig · automático de las taquillas de los conciertos del Roig Arena.
// Lo usan la app Android y la de Windows: se ejecuta cada ~300 ms en la página y devuelve en qué paso está.
// Pasos: rechaza las cookies no necesarias, entra en la venta del concierto y se para en la ELECCIÓN DE ENTRADAS
// (zonas, plano o cantidad). La zona, la cantidad y el pago los eliges tú.
//   · Taquilla del Roig Arena (venta.ticketing.roigarena.com/buy/?id=…)
//   · OneBox (tickets.oneboxtds.com/roigarena/… y entradas.roigarena.com/…)
//   · Ficha del concierto en www.roigarena.com (sigue el botón «Entradas» cuando aparece)
//   · Otras webs (Ticketmaster, Live Nation…): la abre y te deja seguir a ti
// Respuestas: cargando · siguiente · agotado · sinventa · listo · externo
(function (cfg) {
  var R = window.ROIG || {};
  function visible(el) { return !!(el && (el.offsetWidth || el.offsetHeight || el.getClientRects().length)); }
  function txt(el) { return ((el && (el.innerText || el.textContent)) || "").replace(/\s+/g, " ").trim(); }
  function listo(n) {
    if (!window.__roigListo) {
      window.__roigListo = true;
      if (R.listo) R.listo(n);
    }
    return "listo";
  }
  function ir(href) {
    if (!window.__roigIr) { window.__roigIr = true; location.href = href; }
    return "siguiente";
  }
  if (!window.__roigT0) window.__roigT0 = Date.now();

  if (document.readyState === "loading") return "cargando";

  // Cookies: solo las necesarias.
  var botones = document.querySelectorAll("button, a[role=button], a.btn");
  for (var b = 0; b < botones.length; b++) {
    if (visible(botones[b]) && /^(Rechazar( todas| todo| cookies)?|Rebutjar( totes)?|Reject all|Solo necesarias)$/i.test(txt(botones[b]))) {
      try { botones[b].click(); } catch (e) { }
      break;
    }
  }

  var host = location.hostname;

  // 1) Taquilla propia del Roig Arena (Enterticket)
  if (/venta\.ticketing\.roigarena\.com$/.test(host)) {
    var bloque = document.getElementById("entradas-seleccion");
    if (!bloque) return "sinventa";  // aún no está abierta la venta (o la página no ha cargado bien)
    var libres = 0;
    var sels = bloque.querySelectorAll("select.et-entrada-cantidad");
    for (var i = 0; i < sels.length; i++) if (!sels[i].disabled && sels[i].options.length > 1) libres++;
    var mapa = document.getElementById("seleccionAsientos");
    var hayMapa = mapa && !/\bhide\b/.test(mapa.className) && mapa.children.length > 0;
    var sinMapa = document.getElementById("alert_mapa_sin_entradas");
    var mapaAgotado = sinMapa && !/\bhide\b/.test(sinMapa.className);
    var numeradas = bloque.querySelectorAll("li.et-entrada.numerada").length;
    if (libres || hayMapa) {
      if (!window.__roigScroll) {
        window.__roigScroll = true;
        try { bloque.scrollIntoView({ block: "start" }); } catch (e) { }
      }
      return listo(libres + (hayMapa ? 1 : 0));
    }
    // El plano de butacas numeradas se carga un poco después: se espera hasta 10 s.
    if (numeradas && !mapaAgotado && Date.now() - window.__roigT0 < 10000) return "cargando";
    if (bloque.querySelectorAll("li.et-entrada").length) return "agotado";
    return "sinventa";
  }

  // 2) OneBox (Roig Arena y promotores): plano de zonas con precios o selector de entradas
  if (/oneboxtds\.com$|^entradas\.roigarena\.com$/.test(host)) {
    var precios = document.querySelectorAll(".ob-price-min");
    if (!precios.length) precios = document.querySelectorAll(".ob-main-prices, [class*='ob-session-price'], [class*='ob-rate']");
    var agotados = document.querySelectorAll(".ob-sold-out").length;
    var plano = document.querySelector(".ob-graphic-venue-container, [class*='ob-quantity'], [class*='ob-ticket-selector']");
    if (precios.length && agotados >= precios.length && !plano) return "agotado";
    if (precios.length || plano) return listo(Math.max(1, precios.length - agotados));
    var t = txt(document.body).slice(0, 4000);
    if (/agotad|sold out|esgotad/i.test(t) && !/cargando|loading/i.test(t)) return "agotado";
    // Cola virtual: se espera sin recargar (si se recarga, se pierde el turno).
    if (/cola virtual|queue|en la cola|tu turno|waiting room/i.test(t) || /queue-it\.net$/.test(host)) return "cargando";
    if (Date.now() - window.__roigT0 < 8000) return "cargando";
    return "sinventa";
  }
  if (/queue-it\.net$/.test(host)) return "cargando";

  // 3) Ficha del concierto en www.roigarena.com: entra en la taquilla en cuanto aparece el botón «Entradas»
  if (/(^|\.)roigarena\.com$/.test(host)) {
    var marco = document.querySelector("iframe[src*='venta.ticketing.roigarena.com']");
    if (marco && marco.src) return ir(marco.src);
    var enlaces = document.querySelectorAll("main a[href], article a[href]");
    for (var j = 0; j < enlaces.length; j++) {
      var a = enlaces[j];
      if (/^Entradas$/i.test(txt(a)) && /^https?:/.test(a.href) && a.href.split("#")[0] !== location.href.split("#")[0]) return ir(a.href);
    }
    if (/\/tickets\/?$/.test(location.pathname) && Date.now() - window.__roigT0 < 6000) return "cargando";
    return "sinventa";  // aún no hay venta: la app recarga
  }

  // 4) Otras webs de venta (Ticketmaster, Live Nation, Enterticket, Notikumi…): sigue tú
  if (!window.__roigListo) { window.__roigListo = true; if (R.listo) R.listo(-1); }
  return "externo";
})
