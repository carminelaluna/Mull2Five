package it.mull2five.app.data

import android.app.Activity
import android.app.LocaleManager
import android.content.Context
import android.content.res.Configuration
import android.content.res.Resources
import android.os.Build
import android.os.LocaleList
import java.util.Locale

/**
 * La lingua dell'app, scelta dal Profilo: quella del telefono o una delle cinque
 * del sito. Da Android 13 la tiene il sistema (le "lingue delle app" delle
 * impostazioni, che vedono la stessa scelta); prima la tiene l'app, e ogni
 * schermata e il contesto dell'app la mettono al posto di quella del telefono.
 */
object AppLanguage {
    /** "" è "come il telefono". */
    val CHOICES = listOf("", "it", "en", "es", "fr", "de")

    private const val PREFS = "lingua"
    private const val KEY = "tag"

    /** La lingua scelta, o "" se segue il telefono. */
    fun chosen(context: Context): String =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            context.getSystemService(LocaleManager::class.java).applicationLocales
                .takeIf { !it.isEmpty }?.get(0)?.language.orEmpty()
        } else {
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, "").orEmpty()
        }

    /** Cambia lingua: le schermate si ridisegnano subito nella nuova. */
    fun choose(activity: Activity, tag: String) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            // Il sistema la ricorda e ricrea da solo l'attività.
            activity.getSystemService(LocaleManager::class.java).applicationLocales =
                if (tag.isEmpty()) LocaleList.getEmptyLocaleList() else LocaleList.forLanguageTags(tag)
        } else {
            activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY, tag).apply()
            // Date e cifre (Formats) seguono Locale.getDefault(): anche quella cambia.
            Locale.setDefault(if (tag.isEmpty()) Resources.getSystem().configuration.locales[0] else Locale.forLanguageTag(tag))
            activity.recreate()
        }
    }

    /** Prima di Android 13: il contesto con la lingua scelta (attachBaseContext). */
    fun wrap(base: Context): Context {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) return base
        val tag = chosen(base).ifEmpty { return base }
        val locale = Locale.forLanguageTag(tag)
        Locale.setDefault(locale)
        val config = Configuration(base.resources.configuration).apply { setLocales(LocaleList(locale)) }
        return base.createConfigurationContext(config)
    }

    /** La lingua in cui l'app sta parlando adesso: la scelta, o quella del telefono. */
    fun current(context: Context): String =
        chosen(context).ifEmpty { context.resources.configuration.locales[0].language }

    /** Un contesto che parla la lingua di adesso, anche fuori da una schermata. */
    fun localized(context: Context): Context {
        val language = current(context)
        if (context.resources.configuration.locales[0].language == language) return context
        val config = Configuration(context.resources.configuration)
            .apply { setLocales(LocaleList(Locale.forLanguageTag(language))) }
        return context.createConfigurationContext(config)
    }
}
