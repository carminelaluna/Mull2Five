package it.mull2five.app

import android.app.Application
import android.content.Context
import it.mull2five.app.data.Api
import it.mull2five.app.data.ApiException
import it.mull2five.app.data.AppLanguage
import it.mull2five.app.data.ServerText
import it.mull2five.app.data.Session
import it.mull2five.app.notify.Inbox
import it.mull2five.app.notify.InboxWorker
import it.mull2five.app.ui.UiText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import okhttp3.Cache
import java.io.File

class Mull2FiveApp : Application() {
    lateinit var container: AppContainer
        private set

    // Anche le notifiche del telefono nella lingua scelta, prima di Android 13.
    override fun attachBaseContext(base: Context) {
        super.attachBaseContext(AppLanguage.wrap(base))
    }

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
        // Il giro della campanella (notify/Inbox.kt): senza nessuno dentro non fa niente.
        InboxWorker.schedule(this)
    }
}

/** Quello che serve a tutte le schermate, creato una volta sola. */
class AppContainer(context: Context) {
    /** Il sito dell'ambiente, o l'API di sviluppo se l'app è stata compilata con -Api. */
    val siteUrl: String = BuildConfig.API_OVERRIDE.ifEmpty { BuildConfig.SITE_URL }
    val session = Session(context)
    val texts = ServerText(context)
    // 50 MB sono un centinaio di liste. Se manca spazio Android la svuota da sé.
    val api = Api(siteUrl, session, texts, imageCache = Cache(File(context.cacheDir, "carte"), 50L * 1024 * 1024))

    /** Per chi gestisce un torneo: le stesse chiamate, sempre a nome dell'account. */
    val staffApi = Api(siteUrl, session, texts, actsForProfiles = false)
    val inbox = Inbox(context, api, session)

    /** Un indirizzo arrivato da fuori, in attesa che l'interfaccia lo prenda. */
    val incoming = MutableStateFlow<Incoming?>(null)

    /**
     * Dice al server in che lingua scrivere le email. Una volta sola finché non cambia,
     * come il sito (tellLanguage in session.js): vince l'ultima lingua scelta.
     */
    suspend fun tellLanguage() {
        val user = session.user.value ?: return
        val now = "${user.id}:${texts.language}"
        if (session.toldLanguage == now) return
        staffApi.setLanguage(texts.language)   // a nome suo, anche con il profilo di un figlio aperto
        session.toldLanguage = now
    }

    /** Com'è andato il collegamento con Google chiesto dall'account: lo mostra la schermata dell'account. */
    val googleLink = MutableStateFlow<LinkOutcome?>(null)

    /** Il messaggio da mostrare per un errore: quello del server, o uno generico. */
    fun messageOf(error: Throwable): String = (error as? ApiException)?.message ?: texts.unexpected

    /** Come runCatching, ma lascia passare la cancellazione delle coroutine. */
    suspend fun <T> attempt(block: suspend () -> T): Result<T> = try {
        Result.success(block())
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        Result.failure(e)
    }
}

/** L'esito di un giro con Google per collegarlo all'account. */
data class LinkOutcome(val text: UiText, val isError: Boolean)

sealed interface Incoming {
    /**
     * Un link alla pagina di un torneo (event.html?id=…), anche dal QR dell'iscrizione.
     * `ref` è il codice casuale del torneo, o il numero nei link di prima del 15/12/2026.
     */
    data class OpenTournament(val ref: String, val register: Boolean) : Incoming

    /** Il ritorno dalla scheda di Google: il `code` da ritirare, o il motivo del rifiuto. */
    data class GoogleReturn(val code: String?, val error: String?) : Incoming

    /** Il tocco su una notifica del telefono: la pagina a cui porta e quale era. */
    data class FromBell(val url: String, val id: Int) : Incoming

    companion object {
        /** L'indirizzo arriva da fuori: nel percorso dell'API entra solo se ha la forma di un codice. */
        fun isTournamentRef(text: String) = text.matches(Regex("[a-z0-9]{1,16}"))
    }
}
