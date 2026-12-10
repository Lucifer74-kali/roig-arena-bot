package es.lucifer74.entradasroig;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Datos guardados SOLO en el móvil (almacenamiento privado de la app, sin copias de seguridad). */
final class Prefs {
    /** Agenda de conciertos del Roig Arena. */
    static final String HOME = "https://www.roigarena.com/es/eventos/?category=M%C3%BAsica";

    /** Enlace «Comprar» de los avisos del bot: taquilla del Roig Arena (venta.ticketing.roigarena.com/buy/?id=…),
     *  OneBox (tickets.oneboxtds.com / entradas.roigarena.com), ficha del concierto o web del promotor. */
    static final Pattern URL = Pattern.compile(
            "https://(?:venta\\.ticketing\\.roigarena\\.com/buy/?\\?id=\\d+|(?:tickets\\.oneboxtds\\.com|entradas\\.roigarena\\.com)/"
            + "|www\\.roigarena\\.com/[a-z]{2}/event/|www\\.ticketmaster\\.es/|www\\.livenation\\.es/|www\\.enterticket\\.es/"
            + "|www\\.notikumi\\.com/)[^\\s<>\"']*");

    /** Solo cuentan los avisos del bot del Roig Arena (los de EntradasRM, EntradasTeatro o EntradasTM no). */
    static final Pattern ROIG = Pattern.compile("Roig Arena", Pattern.CASE_INSENSITIVE);

    static String buscarUrl(String s) {
        if (s == null) return null;
        Matcher m = URL.matcher(s);
        return m.find() ? m.group().replaceAll("[).,;]+$", "") : null;
    }

    static SharedPreferences get(Context c) {
        return c.getSharedPreferences("roig", Context.MODE_PRIVATE);
    }

    static String s(Context c, String k) { return get(c).getString(k, ""); }

    private Prefs() {}
}
