package it.mull2five.app.data

import android.content.Context
import it.mull2five.app.R
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject

/**
 * I messaggi del server sono in italiano ("Iscrizioni chiuse", "Torneo pieno"…).
 * Il sito li traduce con frontend/locales/<lingua>.json, dove la chiave è la
 * frase italiana: l'app usa gli stessi file, che Gradle copia negli asset.
 */
class ServerText(private val context: Context) {
    /** Il dizionario della lingua di adesso: si rilegge se dal Profilo se ne sceglie un'altra. */
    @Volatile
    private var table: Pair<String, Map<String, String>>? = null

    /** Una delle cinque del sito: in un'altra l'app parla italiano. */
    val language: String get() = AppLanguage.current(context).takeIf { it in AppLanguage.CHOICES } ?: "it"

    fun translate(text: String): String {
        val language = AppLanguage.current(context)
        val current = table?.takeIf { it.first == language } ?: (language to load(language)).also { table = it }
        return current.second[text] ?: text
    }

    val offline: String get() = AppLanguage.localized(context).getString(R.string.error_offline)

    val unexpected: String get() = AppLanguage.localized(context).getString(R.string.error_unexpected)

    fun generic(status: Int): String = AppLanguage.localized(context).getString(R.string.error_generic, status)

    private fun load(language: String): Map<String, String> {
        if (language == "it") return emptyMap()
        return runCatching {
            val text = context.assets.open("locales/$language.json").bufferedReader().use { it.readText() }
            Json.parseToJsonElement(text).jsonObject
                .mapNotNull { (key, value) -> (value as? JsonPrimitive)?.takeIf { it.isString }?.let { key to it.content } }
                .toMap()
        }.getOrDefault(emptyMap())
    }
}
