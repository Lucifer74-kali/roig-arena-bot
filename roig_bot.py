#!/usr/bin/env python3
"""
Bot de Telegram «EntradasRoig Lucifer»: avisa cuando salen a la venta entradas para los conciertos del
Roig Arena (València).

Fuente que vigila: la agenda de conciertos de www.roigarena.com (categoría «Música»). En cada concierto la web
publica la fecha y hora de apertura de la venta («saleStart»), si está agotado («soldOut») y el enlace de compra
(la taquilla propia del Roig Arena, venta.ticketing.roigarena.com, o la del promotor: Ticketmaster, OneBox…).

Avisos que manda:
  🎤 Nuevo concierto anunciado (con la fecha de venta, si ya está publicada)
  📢 Fecha de venta publicada / cambiada
  ⏰ Mañana abre la venta (la víspera a las 20:00)
  🟢 ¡YA A LA VENTA!  -> 1 hora antes de que abra la venta (sin hora publicada: la víspera a las 23:00), con el
                         enlace «Comprar»: EntradasRoig lo recoge, espera recargando y entra sola
  🟢 ¡YA A LA VENTA!  -> en el momento en que abre la venta (o cuando aparece un concierto que ya se vende)
  🔴 Agotado
  🔁 ¡VUELVE A HABER ENTRADAS!  -> con el enlace «Comprar»
  🔄 Próximos conciertos: información actualizada (concierto nuevo o quitado, cambio de fecha o de venta)

Uso:
  python roig_bot.py                 # una pasada (lo que hace GitHub Actions)
  python roig_bot.py --loop 60       # en bucle cada 60 s (para tu PC/servidor)
  python roig_bot.py --dry-run       # imprime los avisos en vez de enviarlos
  python roig_bot.py --test          # manda un mensaje de prueba a Telegram
  python roig_bot.py --get-chat-id   # te dice tu chat_id (escríbele antes al bot)
  python roig_bot.py --status        # manda un resumen de los próximos conciertos y sus ventas
  python roig_bot.py --reenviar      # vuelve a mandar un aviso «¡YA A LA VENTA!» (para probar la app)

Variables de entorno:
  TELEGRAM_BOT_TOKEN   token que te da @BotFather
  TELEGRAM_OWNER_ID    chat_id del propietario: el bot es privado y SOLO le escribe a él (por defecto 854134820)
  REMINDER_MINUTES     minutos de antelación del aviso previo cuando se sabe la hora (por defecto 60)
  CATEGORIAS           categorías de la agenda que vigila, separadas por comas (por defecto «Música»)
  STATE_FILE           fichero de estado (por defecto state.json junto al script)
"""

import argparse
import hashlib
import html
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlparse, parse_qs
from zoneinfo import ZoneInfo

import requests

WEB = "https://www.roigarena.com"
AGENDA = WEB + "/es/eventos/"
TAQUILLA = "https://venta.ticketing.roigarena.com/buy/?id="
RECINTO = "Roig Arena · València"
CATEGORIAS = [c.strip() for c in os.environ.get("CATEGORIAS", "Música").split(",") if c.strip()]
POR_PAGINA = 8   # la agenda enseña 8 eventos por página

TZ = ZoneInfo("Europe/Madrid")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept-Language": "es-ES,es;q=0.9",
}
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]

SCRIPT_DIR = Path(__file__).resolve().parent
STATE_FILE = Path(os.environ.get("STATE_FILE", SCRIPT_DIR / "state.json"))
CACHE_FILE = Path(os.environ.get("CACHE_FILE", SCRIPT_DIR / ".cache.json"))
REMINDER_MINUTES = int(os.environ.get("REMINDER_MINUTES", "60"))
CADA_AGENDA_MIN = 2      # cada cuántos minutos se relee la agenda entera (entre medias se usa la caché)
ESPERA_MAX_MIN = 2       # si un aviso previo toca dentro de 2 min, la pasada espera al minuto exacto
HORA_SIN_HORA = 23       # venta sin hora publicada: aviso previo la víspera a las 23:00 (1 h antes de las 00:00)
FIN_SIN_HORA = 14        # …y ya no se manda si son las 14:00 del día de la venta
ABIERTA_HORAS = 6        # el aviso «ya se puede comprar» solo si la venta abrió hace menos de 6 h


# --------------------------------------------------------------------------- utilidades

def log(*a):
    print(datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def fetch(url, retries=3):
    last = None
    for i in range(retries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=30)
            if r.status_code == 200:
                return r.text
            last = f"HTTP {r.status_code}"
            if r.status_code == 404:
                return None
        except requests.RequestException as e:
            last = str(e)
        time.sleep(3 * (i + 1))
    log(f"No se pudo descargar {url}: {last}")
    return None


def esc(s):
    return html.escape(str(s or ""), quote=False)


def parse_iso(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def fmt_dia(dt):
    d = dt.astimezone(TZ)
    return f"{DIAS[d.weekday()]} {d.day} {MESES[d.month - 1]} {d.year}"


def fmt_dt(dt):
    return f"{fmt_dia(dt)} a las {dt.astimezone(TZ):%H:%M} h"


# --------------------------------------------------------------------------- agenda (www.roigarena.com)

def nuxt_data(page):
    """Datos de la página (formato «devalue» de Nuxt: una lista donde los objetos apuntan por índice)."""
    m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        return None
    arr = json.loads(m.group(1))
    memo = {}
    envoltorios = {"ShallowReactive", "Reactive", "Ref", "ShallowRef", "EmptyRef", "EmptyShallowRef"}

    def rev(i):
        if i in memo:
            return memo[i]
        v = arr[i]
        if isinstance(v, list):
            if v and isinstance(v[0], str) and v[0] in envoltorios:
                r = rev(v[1]) if len(v) > 1 and isinstance(v[1], int) else None
            elif v and isinstance(v[0], str) and v[0] in ("Set", "Map"):
                r = [rev(x) if isinstance(x, int) else x for x in v[1:]]
            elif v and isinstance(v[0], str) and v[0] == "Date":
                r = v[1] if len(v) > 1 else None
            else:
                r = []
                memo[i] = r
                r.extend(rev(x) if isinstance(x, int) else x for x in v)
                return r
        elif isinstance(v, dict):
            r = {}
            memo[i] = r
            for k, x in v.items():
                r[k] = rev(x) if isinstance(x, int) else x
            return r
        else:
            r = v
        memo[i] = r
        return r

    return rev(0)


def buscar(o, cond):
    """Recorre los datos y devuelve los objetos que cumplen cond."""
    pila, vistos = [o], set()
    while pila:
        x = pila.pop()
        if id(x) in vistos:
            continue
        vistos.add(id(x))
        if isinstance(x, dict):
            if cond(x):
                yield x
                continue
            pila.extend(x.values())
        elif isinstance(x, list):
            pila.extend(x)


def leer_pagina(categoria, n):
    url = AGENDA + "?category=" + quote(categoria) + (f"&page={n}" if n > 1 else "")
    page = fetch(url)
    if not page:
        return None, None
    datos = nuxt_data(page)
    if datos is None:
        raise RuntimeError("La agenda del Roig Arena no trae datos: puede que la web haya cambiado")
    eventos = list(buscar(datos, lambda d: "slug" in d and "start" in d and "name" in d))
    total = next((d["total"] for d in buscar(datos, lambda d: "total" in d and "data" in d)
                  if isinstance(d.get("total"), int)), None)
    return eventos, total


def get_eventos():
    """Conciertos publicados de la agenda: {id: evento} (solo los que aún no se han celebrado)."""
    out = {}
    for cat in CATEGORIAS:
        eventos, total = leer_pagina(cat, 1)
        if eventos is None:
            raise RuntimeError("No se pudo leer la agenda del Roig Arena")
        paginas = min(40, math.ceil((total or len(eventos)) / POR_PAGINA)) if eventos else 0
        for n in range(1, paginas + 1):
            if n > 1:
                eventos, _ = leer_pagina(cat, n)
                if not eventos:
                    break
            for e in eventos:
                ev = normaliza(e)
                if ev:
                    out[ev["id"]] = ev
    if not out:
        raise RuntimeError("La agenda del Roig Arena está vacía: puede que la web haya cambiado")
    return out


def normaliza(e):
    if not e.get("published", True) or e.get("isPrivate"):
        return None
    inicio = parse_iso(e.get("start"))
    if not inicio:
        return None
    venta = parse_iso(e.get("saleStart"))
    return {
        "id": str(e.get("id") or e["slug"]),
        "slug": e["slug"],
        "nombre": re.sub(r"\s+", " ", str(e.get("name") or e["slug"])).strip(),
        "inicio": inicio.isoformat(),
        "hora": bool(e.get("startTimeAvailable", True)),
        "sala": "Sala Auditorio" if re.search(r"auditori", str(e.get("locationName") or ""), re.I) else "",
        "venta": venta.isoformat() if venta else None,
        "venta_hora": bool(e.get("saleStartTimeAvailable")) if venta else False,
        "agotado": bool(e.get("soldOut")),
        "precio": precio(e.get("startingPrice")),
        "compra": enlace_compra(e),
        "info": f"{WEB}/es/event/{e['slug']}/",
    }


def precio(p):
    p = str(p or "").replace("€", "").strip()
    if p in ("", "-", "0", "0.00"):
        return ""
    try:
        return f"{float(p):.2f}".replace(".", ",")
    except ValueError:
        return p


def enlace_compra(e):
    """Enlace «Comprar»: la taquilla del Roig Arena si la hay; si no, la del promotor; si no, la ficha."""
    for link in (e.get("purchaseLink"), e.get("nativePurchaseLink")):
        if link and "venta.ticketing.roigarena.com" in link:
            q = parse_qs(urlparse(link).query).get("id")
            return TAQUILLA + q[0] if q else link
    if (e.get("provider") or "").upper() == "ENTERTICKET" and str(e.get("externalId") or "").isdigit():
        return TAQUILLA + str(e["externalId"])
    for link in (e.get("purchaseLink"), e.get("nativePurchaseLink")):
        if link and link.startswith("http"):
            return link
    externos = [l for l in (e.get("externalPurchaseLinks") or []) if isinstance(l, str) and l.startswith("http")]
    externos.sort(key=lambda l: 0 if "oneboxtds.com/roigarena" in l else 1 if "ticketmaster" in l else 2)
    if externos:
        return re.sub(r"\?hl=[a-zA-Z-]+$", "", externos[0])
    return f"{WEB}/es/event/{e['slug']}/"


# --------------------------------------------------------------------------- telegram

# Bot PRIVADO: los avisos solo van al chat del propietario. Aunque otra persona encuentre el bot y
# pulse «Iniciar», nunca recibe nada (el bot no contesta a nadie). Se puede cambiar con TELEGRAM_OWNER_ID.
PROPIETARIO = os.environ.get("TELEGRAM_OWNER_ID", "").strip() or "854134820"


def trozos(text, limite=3900):
    """Telegram no admite mensajes de más de 4096 caracteres: se parten por líneas (cada línea cierra sus etiquetas)."""
    out, actual = [], ""
    for linea in text.split("\n"):
        if actual and len(actual) + len(linea) + 1 > limite:
            out.append(actual)
            actual = linea
        else:
            actual = f"{actual}\n{linea}" if actual else linea
    if actual:
        out.append(actual)
    return out


def send(text, dry_run=False):
    if len(text) > 3900:
        ok = True
        for t in trozos(text):
            ok &= send(t, dry_run)
            time.sleep(0.5)
        return ok
    if dry_run:
        print("\n----- AVISO -----\n" + html.unescape(re.sub(r"<[^>]+>", "", text)) + "\n-----------------")
        return True
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        log("Falta TELEGRAM_BOT_TOKEN")
        return False
    try:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": PROPIETARIO, "text": text, "parse_mode": "HTML",
                                "disable_web_page_preview": True}, timeout=30)
        if not r.ok:
            log("Error de Telegram:", r.status_code, r.text[:300])
        return r.ok
    except requests.RequestException as e:
        log("Error de Telegram:", e)
        return False


def cabecera(e):
    ini = parse_iso(e["inicio"])
    lineas = [f"🎤 <b>{esc(e['nombre'])}</b>",
              f"🏟️ {RECINTO}" + (f" · {e['sala']}" if e.get("sala") else ""),
              f"📅 {fmt_dt(ini) if e.get('hora', True) else fmt_dia(ini)}"]
    if e.get("precio"):
        lineas.append(f"💶 Desde {esc(e['precio'])}" + ("" if "€" in e["precio"] else " €"))
    return "\n".join(lineas)


def comprar(url):
    return f"🎟️ Comprar: <a href=\"{html.escape(url)}\">{esc(url)}</a>"


def linea_venta(e):
    v = parse_iso(e.get("venta"))
    if not v:
        return "🗓️ Fecha de venta: aún no publicada"
    if e.get("venta_hora"):
        return f"🗓️ Venta: {fmt_dt(v)}"
    return f"🗓️ Venta: {fmt_dia(v)} (hora no publicada)"


def ventana_previa(e):
    """(cuándo sale el aviso previo, hasta cuándo tiene sentido mandarlo, víspera a las 20:00)."""
    v = parse_iso(e["venta"]).astimezone(TZ)
    vispera = (v - timedelta(days=1)).replace(hour=20, minute=0, second=0, microsecond=0)
    if e.get("venta_hora"):
        return v - timedelta(minutes=REMINDER_MINUTES), v, vispera
    return ((v - timedelta(days=1)).replace(hour=HORA_SIN_HORA, minute=0, second=0, microsecond=0),
            v.replace(hour=FIN_SIN_HORA, minute=0, second=0, microsecond=0), vispera)


def cuando_previo(e):
    aviso_at, _, vispera = ventana_previa(e)
    dia = "esta noche" if aviso_at.date() == vispera.date() else "mañana"
    if e.get("venta_hora"):
        extra = " (1 hora antes)" if REMINDER_MINUTES == 60 else f" ({REMINDER_MINUTES} min antes)"
    else:
        extra = " (1 hora antes de las 00:00, por si abre a medianoche)"
    return f"{dia} a las {aviso_at:%H:%M} h{extra}", aviso_at


def aviso_previo(e, now):
    v = parse_iso(e["venta"])
    if e.get("venta_hora"):
        mins = max(1, round((v - now).total_seconds() / 60))
        abre = f"⏰ Abre en {mins} min ({v.astimezone(TZ):%H:%M} h)"
    else:
        dia = "mañana" if now.astimezone(TZ).date() < v.astimezone(TZ).date() else "hoy"
        abre = f"⏰ Abre {dia} (hora no publicada)"
    return (f"🟢 <b>¡YA A LA VENTA!</b>\n{abre}\n\n{cabecera(e)}\n\n"
            f"EntradasRoig entra sola al recibir este aviso: espera recargando y, en cuanto abra la venta, se para "
            f"en la elección de entradas. La zona, la cantidad y el pago los eliges tú.\n\n{comprar(e['compra'])}")


def aviso_abierta(e, titulo="¡YA A LA VENTA!", extra=""):
    return f"🟢 <b>{titulo}</b>\n{extra}\n{cabecera(e)}\n{linea_venta(e)}\n\n{comprar(e['compra'])}".replace("\n\n\n", "\n\n")


# --------------------------------------------------------------------------- estado

def load_json(path):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {}


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def recoger(now, cache, forzar=False):
    t = parse_iso(cache.get("agenda_ts"))
    if forzar or not t or now - t >= timedelta(minutes=CADA_AGENDA_MIN) or not cache.get("eventos"):
        eventos = get_eventos()
        cache["eventos"] = eventos
        cache["agenda_ts"] = now.isoformat()
        return eventos, True
    return cache["eventos"], False


# --------------------------------------------------------------------------- lista de próximos eventos
# Cuando cambia la información de los próximos eventos (uno nuevo, uno que desaparece de la web, otra fecha u
# hora del evento o de su venta), el bot manda «🔄 … información actualizada» con lo que ha cambiado y la lista
# completa. Para no avisar por un fallo puntual de la web, el cambio tiene que verse en dos lecturas seguidas.
# Las líneas de venta dejan de contar cuando la venta ya ha abierto (de eso ya avisa «¡YA A LA VENTA!»).

def _fecha_lista(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00")) if s else None
    except ValueError:
        return None
    return d.replace(tzinfo=timezone.utc) if d and not d.tzinfo else d


def entrada_lista(nombre, fecha, lineas):
    """Un evento de la lista: nombre, fecha (para quitarlo cuando pase) y líneas [(texto, caduca)].
    El texto ya va escapado y sin etiquetas; «caduca» es cuándo deja de contar la línea (None = nunca)."""
    return {"n": nombre, "f": fecha.isoformat() if fecha else "",
            "l": [[t, c.isoformat() if c else ""] for t, c in lineas]}


def lista_viva(lista, now):
    """{id: (fecha, nombre, líneas vigentes)} sin los eventos ya pasados ni las líneas caducadas."""
    out = {}
    for k, e in (lista or {}).items():
        f = _fecha_lista(e.get("f"))
        if f and f <= now:
            continue
        vivas = []
        for t, c in e.get("l", []):
            fc = _fecha_lista(c)
            if not c or (fc and fc > now):
                vivas.append(t)
        out[k] = (e.get("f") or "9999", e.get("n") or k, tuple(vivas))
    return out


def mensaje_lista(antes, ahora, titulo):
    def orden(claves, d):
        return sorted(claves, key=lambda k: (d[k][0], d[k][1]))

    nuevos = [k for k in ahora if k not in antes]
    cambiados = [k for k in ahora if k in antes and ahora[k][1:] != antes[k][1:]]
    quitados = [k for k in antes if k not in ahora]
    lineas = [f"🔄 <b>{titulo}: información actualizada</b>", ""]
    for k in orden(nuevos, ahora):
        lineas.append(f"🆕 <b>{esc(ahora[k][1])}</b>")
        lineas += [f"   {t}" for t in ahora[k][2]]
    for k in orden(cambiados, ahora):
        _, n, ls = ahora[k]
        _, n0, ls0 = antes[k]
        lineas.append(f"✏️ <b>{esc(n)}</b>" + (f" (antes «{esc(n0)}»)" if n0 != n else ""))
        lineas += [f"   ➖ <s>{t}</s>" for t in ls0 if t not in ls]
        lineas += [f"   ➕ {t}" for t in ls if t not in ls0]
    for k in orden(quitados, antes):
        lineas.append(f"🗑️ <b>{esc(antes[k][1])}</b>: ya no aparece en la web")
    lineas += ["", f"📋 <b>{titulo} (lista completa)</b>"]
    for k in orden(ahora, ahora):
        lineas.append(f"• <b>{esc(ahora[k][1])}</b>")
        lineas += [f"   {t}" for t in ahora[k][2]]
    return "\n".join(lineas)


def cambios_lista(state, actual, now, titulo):
    """Mensaje con los cambios en la lista de próximos eventos, o None si no hay (o aún no se han confirmado)."""
    if "lista" not in state:
        state["lista"] = actual    # primera vez: se guarda sin avisar
        return None
    antes, ahora = lista_viva(state["lista"], now), lista_viva(actual, now)
    if antes == ahora:
        state.pop("lista_pend", None)
        return None
    firma = hashlib.sha1(json.dumps(sorted(ahora.items()), ensure_ascii=False).encode()).hexdigest()[:12]
    if state.get("lista_pend") != firma:
        state["lista_pend"] = firma   # se confirma en la próxima lectura
        return None
    return mensaje_lista(antes, ahora, titulo)


def guardar_lista(state, actual):
    state["lista"] = actual
    state.pop("lista_pend", None)


def enviar_largo(text, dry_run=False):
    ok = True
    for t in trozos(text):
        ok &= send(t, dry_run=dry_run)
        time.sleep(0.5)
    return ok

def lista_conciertos(eventos):
    """Foto de los próximos conciertos para el aviso «🔄 información actualizada»."""
    out = {}
    for e in eventos.values():
        ini = parse_iso(e["inicio"])
        fecha = fmt_dt(ini) if e.get("hora", True) else fmt_dia(ini)
        lineas = [(esc(f"📅 {fecha}" + (f" · {e['sala']}" if e.get("sala") else "")), None)]
        v = parse_iso(e.get("venta"))
        lineas.append((esc(linea_venta(e)), v))
        out[e["id"]] = entrada_lista(e["nombre"], ini, lineas)
    return out


# --------------------------------------------------------------------------- lógica principal

def check(dry_run=False, now=None):
    now = now or datetime.now(timezone.utc)
    state = load_json(STATE_FILE)
    cache = load_json(CACHE_FILE)
    first_run = not state.get("initialized")
    notified = set(state.get("notified", []))
    conocidos = dict(state.get("eventos", {}))   # id -> {venta, venta_hora, agotado}
    messages, pendientes = [], []

    eventos, fresca = recoger(now, cache, forzar=first_run)
    futuros = {k: e for k, e in eventos.items() if parse_iso(e["inicio"]) > now - timedelta(hours=6)}
    log(f"{len(futuros)} conciertos en la agenda{' (leída ahora)' if fresca else ' (caché)'}")

    for e in sorted(futuros.values(), key=lambda x: x["inicio"]):
        k = e["id"]
        antes = conocidos.get(k)
        v = parse_iso(e["venta"])
        clave = f"{k}|{e['venta'] or '-'}"
        abierta = bool(v and v <= now)

        # 1) Concierto nuevo en la agenda
        if antes is None:
            notified.add("new|" + k)
            if v and v > now:
                notified.add("ann|" + clave)
                cp, _ = cuando_previo(e)
                messages.append(f"🎤 <b>Nuevo concierto en el Roig Arena</b>\n\n{cabecera(e)}\n{linea_venta(e)}\n\n"
                                f"⏰ Te mando el aviso «¡YA A LA VENTA!» con el enlace de compra el "
                                f"{fmt_dt(ventana_previa(e)[0])}"
                                f"{' (1 hora antes)' if e['venta_hora'] else ' (víspera, 1 hora antes de las 00:00)'}."
                                f"\n🔗 {e['info']}")
            elif abierta and not e["agotado"]:
                notified.add("open|" + clave)
                messages.append(aviso_abierta(e, extra="🎤 Concierto nuevo que ya se puede comprar\n"))
            else:
                estado = "🔴 Agotado" if e["agotado"] else "🗓️ Fecha de venta: aún no publicada"
                messages.append(f"🎤 <b>Nuevo concierto en el Roig Arena</b>\n\n{cabecera(e)}\n{estado}\n\n"
                                f"Te aviso en cuanto se publique la venta o queden entradas.\n🔗 {e['info']}")
            if abierta:
                notified.add("open|" + clave)

        # 2) Fecha de venta publicada o cambiada
        elif v and v > now and "ann|" + clave not in notified:
            notified.add("ann|" + clave)
            cambio = bool(antes.get("venta")) and antes.get("venta") != e["venta"]
            cp, aviso_at = cuando_previo(e)
            messages.append(f"📢 <b>Fecha de venta {'cambiada' if cambio else 'publicada'}</b>\n\n{cabecera(e)}\n"
                            f"{linea_venta(e)}\n\n⏰ Aviso «¡YA A LA VENTA!» con el enlace de compra: {fmt_dt(aviso_at)}"
                            f"{' (1 hora antes)' if e['venta_hora'] else ' (víspera, 1 hora antes de las 00:00)'}."
                            f"\n🔗 {e['info']}")

        # 3) Víspera, aviso previo y apertura de la venta
        if v and not first_run:
            aviso_at, limite, vispera = ventana_previa(e)
            if "vis|" + clave not in notified and vispera <= now < v:
                notified.add("vis|" + clave)
                if now.astimezone(TZ).date() < v.astimezone(TZ).date():
                    cp, _ = cuando_previo(e)
                    messages.append(f"⏰ <b>Mañana abre la venta</b>\n\n{cabecera(e)}\n{linea_venta(e)}\n\n"
                                    f"Ten EntradasRoig abierta: {cp} te llega el aviso «¡YA A LA VENTA!» con el enlace "
                                    f"para que la app espere y entre sola en cuanto abra.")
            k_rem = "rem|" + clave
            if REMINDER_MINUTES > 0 and k_rem not in notified and now < limite and not e["agotado"]:
                if aviso_at <= now:
                    notified.add(k_rem)
                    messages.append(aviso_previo(e, now))
                elif aviso_at <= now + timedelta(minutes=ESPERA_MAX_MIN):
                    pendientes.append((aviso_at, k_rem, e))
            if abierta and "open|" + clave not in notified and now - v < timedelta(hours=ABIERTA_HORAS):
                notified.add("open|" + clave)
                if not e["agotado"]:
                    messages.append(aviso_abierta(e, extra="✅ La venta ya está abierta\n"))
            elif abierta:
                notified.add("open|" + clave)

        # 4) Agotado / vuelve a haber entradas (solo con la agenda recién leída)
        if antes is not None and fresca and abierta:
            if e["agotado"] and not antes.get("agotado"):
                messages.append(f"🔴 <b>Agotado</b>\n\n{cabecera(e)}\n\nTe aviso si vuelven a quedar entradas.\n🔗 {e['info']}")
            elif not e["agotado"] and antes.get("agotado"):
                messages.append(aviso_abierta(e, "¡VUELVE A HABER ENTRADAS!"))

        conocidos[k] = {"venta": e["venta"], "venta_hora": e["venta_hora"], "agotado": e["agotado"],
                        "inicio": e["inicio"]}

    # Limpieza: conciertos ya pasados
    conocidos = {k: c for k, c in conocidos.items()
                 if (parse_iso(c.get("inicio")) or now) > now - timedelta(days=2)}

    # 5) Cambios en la lista de próximos conciertos (solo con la agenda recién leída)
    actual = lista_conciertos(futuros)
    msg_lista = None
    if first_run:
        guardar_lista(state, actual)
    elif fresca:
        msg_lista = cambios_lista(state, actual, now, "Próximos conciertos en el Roig Arena")

    if first_run:
        messages = [build_status({k: e for k, e in futuros.items() if parse_iso(e["inicio"]) > now}, now,
                                 intro="✅ <b>Bot de entradas del Roig Arena activado</b>\n"
                                       "Te avisaré cuando salgan a la venta entradas de los conciertos, con el enlace "
                                       "«Comprar» 1 hora antes.\n")]

    sent_ok = True
    for msg in messages:
        sent_ok &= send(msg, dry_run=dry_run)
        time.sleep(1)
    if msg_lista and enviar_largo(msg_lista, dry_run=dry_run):
        guardar_lista(state, actual)
        messages.append(msg_lista)

    for aviso_at, k_rem, e in sorted(pendientes, key=lambda x: x[0]):
        falta = (aviso_at - datetime.now(timezone.utc)).total_seconds()
        if falta > 0 and not dry_run:
            time.sleep(falta)
        msg = aviso_previo(e, datetime.now(timezone.utc) if not dry_run else aviso_at)
        if send(msg, dry_run=dry_run):
            notified.add(k_rem)
            messages.append(msg)

    if sent_ok or dry_run:
        state.update({
            "initialized": True,
            "notified": sorted(notified)[-4000:],
            "eventos": conocidos,
        })
    hb = parse_iso(state.get("heartbeat"))
    if not hb or now - hb > timedelta(days=7):
        state["heartbeat"] = now.isoformat()   # actividad semanal para que GitHub no pare la tarea
    if not dry_run:
        save_json(STATE_FILE, state)
    save_json(CACHE_FILE, cache)
    log(f"{len(messages)} aviso(s) {'impresos' if dry_run else 'enviados'}")
    return messages


def build_status(eventos, now, intro="", maximo=80):
    lines = [intro] if intro else []
    lines.append("🏟️ <b>Próximos conciertos en el Roig Arena</b>\n")
    lista = sorted(eventos.values(), key=lambda x: x["inicio"])
    for e in lista[:maximo]:
        ini = parse_iso(e["inicio"])
        v = parse_iso(e["venta"])
        if e["agotado"]:
            estado = "🔴 agotado"
        elif v and v > now:
            estado = "⏳ " + linea_venta(e).replace("🗓️ ", "").lower()
        elif v:
            estado = f"✅ a la venta · <a href=\"{html.escape(e['compra'])}\">comprar</a>"
        else:
            estado = "🗓️ venta aún no publicada"
        lines.append(f"🎤 <b>{esc(e['nombre'])}</b> · {fmt_dia(ini)}\n   {estado}")
    if len(lista) > maximo:
        lines.append(f"\n… y {len(lista) - maximo} más: {AGENDA}")
    return "\n".join(lines).strip()


# --------------------------------------------------------------------------- CLI

def get_chat_id():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit("Define TELEGRAM_BOT_TOKEN primero.")
    r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=30).json()
    chats = {}
    for u in r.get("result", []):
        c = (u.get("message") or {}).get("chat") or {}
        if c:
            chats[c["id"]] = c.get("first_name") or c.get("username")
    if not chats:
        print("No hay mensajes. Abre tu bot en Telegram, pulsa Iniciar / escribe 'hola' y vuelve a ejecutar.")
    for cid, name in chats.items():
        print(f"chat_id = {cid}   ({name})")


def status(dry_run=False):
    now = datetime.now(timezone.utc)
    eventos = {k: e for k, e in get_eventos().items() if parse_iso(e["inicio"]) > now}
    return send(build_status(eventos, now), dry_run=dry_run)


def reenviar(dry_run=False):
    """Vuelve a mandar el aviso «¡YA A LA VENTA!» del próximo concierto que se pueda comprar."""
    now = datetime.now(timezone.utc)
    for e in sorted(get_eventos().values(), key=lambda x: x["inicio"]):
        v = parse_iso(e["venta"])
        if parse_iso(e["inicio"]) > now and v and v <= now and not e["agotado"]:
            return send(aviso_abierta(e, extra="🔁 Reenvío del aviso para probar EntradasRoig\n"), dry_run=dry_run)
    log("No hay ningún concierto a la venta ahora mismo")
    return False


def main():
    p = argparse.ArgumentParser(description="Avisos de entradas de los conciertos del Roig Arena")
    p.add_argument("--dry-run", action="store_true", help="imprime los avisos en vez de enviarlos")
    p.add_argument("--loop", type=int, metavar="SEGUNDOS", help="repetir cada N segundos")
    p.add_argument("--test", action="store_true", help="enviar mensaje de prueba")
    p.add_argument("--get-chat-id", action="store_true", help="mostrar tu chat_id")
    p.add_argument("--status", action="store_true", help="enviar resumen de los próximos conciertos")
    p.add_argument("--reenviar", action="store_true", help="volver a mandar un aviso «¡YA A LA VENTA!»")
    a = p.parse_args()

    if a.get_chat_id:
        return get_chat_id()
    if a.test:
        ok = send("👋 Prueba del bot de entradas del Roig Arena: ¡funciona!", dry_run=a.dry_run)
        sys.exit(0 if ok else 1)
    if a.status:
        sys.exit(0 if status(a.dry_run) else 1)
    if a.reenviar:
        sys.exit(0 if reenviar(a.dry_run) else 1)

    if a.loop:
        while True:
            try:
                check(dry_run=a.dry_run)
            except Exception as e:  # noqa: BLE001 - en bucle nunca nos paramos
                log("Error:", e)
            time.sleep(a.loop)
    else:
        check(dry_run=a.dry_run)


if __name__ == "__main__":
    main()
