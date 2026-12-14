# Bot de Telegram: entradas de los conciertos del Roig Arena («EntradasRoig Lucifer»)

Funciona igual que el bot del Teatre Principal (repositorio `entradas-teatro-bot`), pero para los **conciertos del
Roig Arena** de València (agenda de `www.roigarena.com`, categoría «Música»).

## Qué avisos recibes

| Aviso | Cuándo llega |
|---|---|
| 🎤 Nuevo concierto en el Roig Arena | Aparece un concierto nuevo en la agenda (con su fecha de venta, si ya está publicada) |
| 📢 Fecha de venta publicada / cambiada | El Roig Arena publica o cambia cuándo abre la venta |
| ⏰ Mañana abre la venta | La víspera a las 20:00 |
| 🟢 ¡YA A LA VENTA! (previo) | **1 hora antes de que abra la venta** de cada concierto. Si la web no da la hora, la víspera a las 23:00. Lleva el enlace **Comprar** para que la app espere y entre sola |
| 🟢 ¡YA A LA VENTA! | En el momento en que abre la venta (o cuando aparece un concierto que ya se vende), con el enlace **Comprar** |
| 🔴 Agotado | El concierto se agota |
| 🔄 Información actualizada | Cuando cambia la lista de próximos conciertos (concierto nuevo o quitado, cambio de fecha/hora o de la fecha de venta): te manda lo que ha cambiado y la lista completa |
| 🟢 ¡VUELVE A HABER ENTRADAS! | Vuelven a quedar entradas de un concierto agotado |

El enlace **Comprar** es el de la taquilla del propio Roig Arena (`venta.ticketing.roigarena.com`) o, si el concierto
se vende en otra, el de OneBox (`tickets.oneboxtds.com/roigarena`) o el del promotor (Ticketmaster, Live Nation…).

El bot mira la web **cada minuto**, las 24 horas, en GitHub Actions (workflow *Vigilar entradas…*).
La primera vez manda un resumen de los próximos conciertos y no repite lo que ya estaba publicado.
Es **privado**: solo te escribe a ti (chat_id 854134820), aunque otra persona encuentre el bot.

## Puesta en marcha (una sola vez)

1. En Telegram, abre **@BotFather**, escribe `/newbot`, ponle de nombre `EntradasRoig Lucifer` y un usuario
   que acabe en `bot`. Copia el **token** que te da.
2. Abre tu bot nuevo y pulsa **Iniciar**.
3. En este repositorio de GitHub: **Settings → Secrets and variables → Actions → New repository secret**
   - Nombre: `TELEGRAM_BOT_TOKEN` · Valor: el token de BotFather.
4. Pestaña **Actions → Vigilar entradas… → Run workflow**. En un minuto llega el resumen de bienvenida.

## Apps EntradasRoig (Android y Windows)

- **Android:** https://github.com/Lucifer74-kali/roig-arena-bot/releases/download/apk/EntradasRoig.apk
- **Windows:** https://github.com/Lucifer74-kali/roig-arena-bot/releases/download/windows/EntradasRoig.exe

Recogen solas el enlace del aviso «¡YA A LA VENTA!» (en el móvil, leyendo la notificación de Telegram; en el PC,
vigilando el chat del bot en una ventana de Telegram Web dentro de la app) y **entran solas a comprar**, como si
pulsaras **ENTRAR A COMPRAR**: abren la venta del concierto y se paran en la **elección de entradas** (plano de zonas
o cantidad). Si aún no se puede comprar o está agotado, recargan solas cada 4 segundos; si hay cola virtual, esperan
sin recargar. La zona, la cantidad y el pago los haces tú. Si el enlace es de otra web (Ticketmaster…), la abren y
sigues tú.

En el móvil, para que la app pueda abrirse sola, dale una vez el permiso **«Mostrar sobre otras apps»** con el
botón «Permitir que se abra sola» de la app. Sin él, el aviso sale a pantalla completa y hay que tocarlo.

Las apps solo hacen caso a los avisos que dicen «Roig Arena», así que no se confunden con EntradasRM,
EntradasTeatro o EntradasTM aunque las tengas instaladas a la vez.

Para probarlas: **Actions → Reenviar aviso o resumen → Run workflow → reenviar**.

## En tu PC (opcional)

```bash
pip install requests
export TELEGRAM_BOT_TOKEN="123456789:AAH..."
python roig_bot.py --test        # mensaje de prueba
python roig_bot.py --status      # resumen de los próximos conciertos
python roig_bot.py --dry-run     # muestra los avisos sin enviarlos
python roig_bot.py --loop 60     # vigila cada minuto
```

Para vigilar también otros eventos de la agenda, pon la variable `CATEGORIAS` (por ejemplo `Música,Entretenimiento`).

## Límites conocidos

- La hora de apertura la publica el Roig Arena en su web; si la cambia a última hora, el bot lo ve en un par de
  minutos y avisa del cambio.
- Si el concierto se vende solo en la web de un promotor (Ticketmaster, Live Nation…), la app abre esa página pero
  no automatiza la compra: sigues tú.
- Si el Roig Arena cambia el diseño de su web o de la taquilla, puede que haya que ajustar el script.
