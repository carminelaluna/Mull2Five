package it.mull2five.app.data

import it.mull2five.app.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.Cache
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Un errore dell'API, col messaggio già pronto da mostrare. `status` 0: niente rete. */
class ApiException(val status: Int, message: String) : Exception(message)

/**
 * L'API del sito, la stessa che usano le pagine (session.js): il token va
 * nell'intestazione Authorization. Un 401 con un token in mano vuol dire
 * sessione scaduta o chiusa altrove: la sessione si svuota e l'app lo vede.
 */
class Api(
    siteUrl: String,
    private val session: Session,
    private val texts: ServerText,
    /** Falso per chi lavora a un torneo: lo fa a nome suo, anche con il profilo di un figlio aperto. */
    private val actsForProfiles: Boolean = true,
    imageCache: Cache? = null,
) {
    private val base = "$siteUrl/api"
    private val client = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(40, TimeUnit.SECONDS)
        .build()

    /** Solo le immagini restano sul telefono: le risposte del sito hanno dentro dati personali. */
    private val imageClient = client.newBuilder().cache(imageCache).build()

    // ── L'account ─────────────────────────────────────────────────────────

    suspend fun rules(): AuthRules = get("/auth/rules")
    suspend fun me(): User = get("/auth/me")
    suspend fun login(email: String, password: String): String =
        post<LoginIn, TokenOut>("/auth/login", LoginIn(email, password)).accessToken
    suspend fun signup(body: SignupIn): String = post<SignupIn, TokenOut>("/auth/register", body).accessToken
    suspend fun forgotPassword(email: String) {
        send("POST", "/auth/forgot-password", json.encodeToString(ForgotPasswordIn(email, texts.language)))
    }
    /** In che lingua il sito scrive le email a questo account. */
    suspend fun setLanguage(language: String) { send("PUT", "/auth/me/language", json.encodeToString(LanguageIn(language))) }
    suspend fun refresh(): String = decode<TokenOut>(send("POST", "/auth/refresh", null)).accessToken

    suspend fun googleFinish(code: String, verifier: String): GoogleFinish =
        post("/auth/google/app/finish", GoogleCodeIn(code, verifier))
    suspend fun googleSignup(body: GoogleSignupIn): String =
        post<GoogleSignupIn, TokenOut>("/auth/google/app/complete", body).accessToken

    /** Dove la scheda di Chrome comincia il giro con Google (routers/google_auth.py). */
    fun googleStartUrl(app: String, challenge: String): String =
        "$base/auth/google/app/start".toHttpUrl().newBuilder()
            .addQueryParameter("app", app).addQueryParameter("challenge", challenge).build().toString()

    // ── I tornei ──────────────────────────────────────────────────────────

    /**
     * La ricerca degli eventi, come events.js: in calendario fra oggi e `days`
     * giorni, oppure i conclusi degli ultimi `days`; vicino a un punto se c'è.
     */
    suspend fun tournaments(search: EventSearch): List<Tournament> {
        val today = java.time.LocalDate.now()
        val query = buildList {
            if (search.past) {
                add("status" to "completed")
                add("date_from" to today.minusDays(search.days.toLong()).toString())
                add("date_to" to today.toString())
            } else {
                add("status" to "published,running")
                add("days" to search.days.toString())
            }
            if (search.name.isNotBlank()) add("name" to search.name.trim())
            if (search.online != null) add("online" to search.online.toString())
            if (search.formats.isNotEmpty()) add("formats" to search.formats.joinToString(","))
            if (search.eventTypes.isNotEmpty()) add("event_types" to search.eventTypes.joinToString(","))
            if (search.rel.isNotEmpty()) add("rel" to search.rel.joinToString(","))
            search.near?.let { (lat, lng) ->
                add("near_lat" to lat.toString())
                add("near_lng" to lng.toString())
                add("radius_km" to search.radiusKm.toString())
            }
            add("limit" to "300")
        }
        return get("/tournaments", query)
    }

    suspend fun games(): List<Game> = get("/games")

    suspend fun tournament(id: Int): Tournament = get("/tournaments/$id")

    /** Il torneo di un link: il resto dell'API lo vuole col numero, i link hanno un codice. */
    suspend fun tournamentByRef(ref: String): TournamentRef = get("/tournaments/by-ref/$ref")
    suspend fun fields(id: Int): List<RegistrationField> = get("/tournaments/$id/fields")
    suspend fun entryOptions(id: Int): List<EntryOption> = get("/tournaments/$id/entry-options")
    suspend fun paymentOptions(): PaymentOptions = get("/payments/options")
    suspend fun publisherIds(): Map<String, String> = get("/auth/me/publisher-ids")
    suspend fun handles(): Map<String, String> = get("/auth/me/handles")

    /** La propria iscrizione al torneo, o null se non c'è. */
    suspend fun myRegistration(id: Int): Registration? = try {
        get("/tournaments/$id/my-registration")
    } catch (e: ApiException) {
        if (e.status == 404) null else throw e
    }

    suspend fun register(id: Int, body: RegistrationIn): Registration = post("/tournaments/$id/registrations", body)
    suspend fun myRegistrations(): List<MyRegistration> = get("/tournaments/me/registrations")
    suspend fun myPairings(id: Int): List<Round> = get("/tournaments/$id/my-pairings")
    suspend fun standings(id: Int): List<Standing> = get("/tournaments/$id/standings")
    suspend fun selfCheckIn(id: Int): Registration = decode(send("PATCH", "/tournaments/$id/self-check-in", null))
    suspend fun checkout(id: Int, provider: String): Payment = post("/tournaments/$id/checkout", CheckoutIn(provider))
    suspend fun drop(id: Int) { send("POST", "/tournaments/$id/my-registration/drop", null) }
    suspend fun cancel(id: Int) { send("POST", "/tournaments/$id/my-registration/cancel", null) }

    suspend fun reportResult(id: Int, pairingId: Int, body: ResultIn) {
        send("PATCH", "/tournaments/$id/pairings/$pairingId/player-result", json.encodeToString(body))
    }
    suspend fun confirmResult(id: Int, pairingId: Int) {
        send("POST", "/tournaments/$id/pairings/$pairingId/player-result/confirm", null)
    }
    suspend fun rejectResult(id: Int, pairingId: Int, note: String) {
        send("POST", "/tournaments/$id/pairings/$pairingId/player-result/reject", json.encodeToString(RejectIn(note)))
    }
    suspend fun callJudge(id: Int, pairingId: Int) {
        send("POST", "/tournaments/$id/pairings/$pairingId/judge-call", null)
    }
    suspend fun cancelJudgeCall(id: Int, pairingId: Int) {
        send("DELETE", "/tournaments/$id/pairings/$pairingId/judge-call", null)
    }

    suspend fun rounds(id: Int): List<Round> = get("/tournaments/$id/rounds")
    suspend fun abandonPayment(id: Int) { send("POST", "/tournaments/$id/my-registration/abandon-payment", null) }
    suspend fun setPublisherId(id: Int, value: String): Registration =
        decode(send("PUT", "/tournaments/$id/my-publisher-id", json.encodeToString(PublisherIdIn(value))))
    suspend fun setGameHandle(id: Int, value: String): Registration =
        decode(send("PUT", "/tournaments/$id/my-handle", json.encodeToString(GameHandleIn(value))))

    /** La lista consegnata per un segmento, o null se non c'è ancora. */
    suspend fun submittedDeck(id: Int, format: String): SubmittedDeck? = try {
        get("/tournaments/$id/decklist", listOf("format" to format))
    } catch (e: ApiException) {
        if (e.status == 404) null else throw e
    }

    suspend fun sendDecklist(id: Int, body: DecklistIn) {
        send("POST", "/tournaments/$id/decklist", json.encodeToString(body))
    }

    // ── Gestire un torneo: staff e judge (docs/regia.md) ──────────────────

    /** I tornei in cui si lavora: i propri, quelli del negozio e quelli in cui si è nello staff. */
    suspend fun workingTournaments(): List<Tournament> = get("/tournaments/mine", listOf("working" to "true"))
    suspend fun myRole(id: Int): TournamentRole = get("/tournaments/$id/my-role")

    /** Chi resterebbe fuori avviando adesso: solo per l'organizzatore. */
    suspend fun startCheck(id: Int): StartCheck = get("/tournaments/$id/start-check")
    suspend fun startTournament(id: Int) { send("POST", "/tournaments/$id/start", null) }
    suspend fun closeTournament(id: Int) { send("POST", "/tournaments/$id/close", null) }
    suspend fun reopenTournament(id: Int) { send("POST", "/tournaments/$id/reopen", null) }
    /** `force` per un turno oltre quelli previsti: senza, il server risponde 409. */
    suspend fun createRound(id: Int, force: Boolean) {
        send("POST", "/tournaments/$id/rounds", null, listOf("force" to "$force"))
    }
    /** Rifà gli abbinamenti dell'ultimo turno, finché nessun tavolo ha un risultato. */
    suspend fun redoRound(id: Int, roundId: Int): Round = post("/tournaments/$id/rounds/regenerate", RedoRoundIn(roundId))

    suspend fun restartTimer(id: Int, minutes: Int) {
        send("POST", "/tournaments/$id/timer/restart", json.encodeToString(MinutesIn(minutes)))
    }
    suspend fun extendTimer(id: Int, minutes: Int) {
        send("POST", "/tournaments/$id/timer/extend", json.encodeToString(MinutesIn(minutes)))
    }
    suspend fun stopTimer(id: Int) { send("POST", "/tournaments/$id/timer/stop", null) }

    suspend fun setResult(id: Int, pairingId: Int, body: ResultIn) {
        send("PATCH", "/tournaments/$id/pairings/$pairingId/result", json.encodeToString(body))
    }
    /** Cambiare un risultato già scritto: solo l'organizzatore, e resta nel registro. */
    suspend fun correctResult(id: Int, pairingId: Int, body: ResultIn) {
        send("PATCH", "/tournaments/$id/pairings/$pairingId/correct", json.encodeToString(body))
    }
    /** Una sconfitta a tavolino data per sbaglio, a un tavolo da tre o da quattro: il giocatore torna in partita. */
    suspend fun withdrawLoss(id: Int, pairingId: Int, registrationId: Int) {
        send("DELETE", "/tournaments/$id/pairings/$pairingId/lost-seats/$registrationId", null)
    }
    suspend fun confirmReport(id: Int, pairingId: Int) {
        send("POST", "/tournaments/$id/pairings/$pairingId/confirm-report", null)
    }
    suspend fun extendTable(id: Int, pairingId: Int, minutes: Int) {
        send("PATCH", "/tournaments/$id/pairings/$pairingId/extend", json.encodeToString(MinutesIn(minutes)))
    }
    suspend fun assignTable(id: Int, pairingId: Int, userId: Int?) {
        send("PATCH", "/tournaments/$id/pairings/$pairingId/assign", json.encodeToString(TableAssignIn(userId)))
    }
    suspend fun setTableStatus(id: Int, pairingId: Int, status: String) {
        send("PATCH", "/tournaments/$id/pairings/$pairingId/status", json.encodeToString(TableStatusIn(status)))
    }
    suspend fun noShow(id: Int, pairingId: Int, body: NoShowIn) {
        send("POST", "/tournaments/$id/pairings/$pairingId/tardiness", json.encodeToString(body))
    }

    suspend fun penalties(id: Int): List<Penalty> = get("/tournaments/$id/penalties")
    suspend fun pastPenalties(id: Int, registrationId: Int): List<PastPenalty> =
        get("/tournaments/$id/registrations/$registrationId/penalty-history")
    suspend fun playerDecks(id: Int, registrationId: Int): List<SubmittedDeck> =
        get("/tournaments/$id/registrations/$registrationId/decklists")
    suspend fun addPenalty(id: Int, body: PenaltyIn) {
        send("POST", "/tournaments/$id/penalties", json.encodeToString(body))
    }
    suspend fun tableDeckChecks(id: Int): List<TableDeckCheck> = get("/tournaments/$id/deck-checks")
    suspend fun addDeckCheck(id: Int, body: TableDeckCheckIn) {
        send("POST", "/tournaments/$id/deck-checks", json.encodeToString(body))
    }

    suspend fun staff(id: Int): List<StaffMember> = get("/tournaments/$id/staff")
    suspend fun addStaff(id: Int, body: StaffIn) { send("POST", "/tournaments/$id/staff", json.encodeToString(body)) }
    suspend fun removeStaff(id: Int, staffId: Int) { send("DELETE", "/tournaments/$id/staff/$staffId", null) }

    /** Gli iscritti, per il banco: li vede solo chi organizza. Duecento per pagina. */
    suspend fun players(id: Int, page: Int): List<DeskRegistration> =
        get("/tournaments/$id/registrations", listOf("page" to "$page", "page_size" to "$PLAYERS_PAGE"))
    suspend fun setCheckIn(id: Int, registrationId: Int, checkedIn: Boolean) {
        send("PATCH", "/tournaments/$id/registrations/$registrationId/check-in", null, listOf("checked_in" to "$checkedIn"))
    }
    suspend fun setDropped(id: Int, registrationId: Int, dropped: Boolean) {
        send("PATCH", "/tournaments/$id/registrations/$registrationId/drop", null, listOf("dropped" to "$dropped"))
    }
    /** Cancella l'iscrizione. Il server rifiuta chi ha pagato o ha già giocato, e dice perché. */
    suspend fun removeRegistration(id: Int, registrationId: Int) {
        send("DELETE", "/tournaments/$id/registrations/$registrationId", null)
    }
    suspend fun markPaid(id: Int, registrationId: Int) {
        send("POST", "/tournaments/$id/registrations/$registrationId/mark-paid", null)
    }

    // ── Le liste salvate ──────────────────────────────────────────────────

    suspend fun decks(): List<SavedDeck> = get("/decks")
    suspend fun createDeck(body: SavedDeckIn): SavedDeck = post("/decks", body)
    suspend fun updateDeck(id: Int, body: SavedDeckIn): SavedDeck =
        decode(send("PUT", "/decks/$id", json.encodeToString(body)))
    suspend fun deleteDeck(id: Int) { send("DELETE", "/decks/$id", null) }
    suspend fun checkDeck(body: DeckValidateIn): DeckCheck = post("/decks/validate", body)
    suspend fun searchCards(query: String, game: String): List<String> =
        get<CardNames>("/cards/search", listOf("q" to query, "game" to game)).names

    /** I nomi dei mazzi di un formato, da scegliere mandando una lista. */
    suspend fun deckNames(game: String, format: String): List<String> =
        get<DeckNames>("/decks/names", listOf("game" to game, "format" to format)).names

    // ── Scoprire: negozi, circuiti, manifestazioni, liste, risultati ──────

    suspend fun stores(near: Pair<Double, Double>?): List<Store> =
        get("/organizations", near?.let { (lat, lng) -> listOf("near_lat" to "$lat", "near_lng" to "$lng") }.orEmpty())
    suspend fun store(slug: String): StorePage = get("/organizations/$slug/profile")
    suspend fun circuits(): List<Circuit> = get("/seasons/public")
    suspend fun circuit(slug: String): CircuitPage = get("/seasons/by-slug/$slug")
    suspend fun manifestation(slug: String): ManifestationPage = get("/events/by-slug/$slug")

    /** L'archivio delle liste (decklists.html): `days` 0 è da sempre, `top` 0 tutte le posizioni. */
    suspend fun archive(filter: ArchiveFilter, page: Int): ArchivePage =
        get("/decklists", buildList {
            if (filter.format.isNotBlank()) add("format" to filter.format)
            if (filter.archetype.isNotBlank()) add("archetype" to filter.archetype.trim())
            if (filter.card.isNotBlank()) add("card" to filter.card.trim())
            add("days" to filter.days.toString())
            add("top" to filter.top.toString())
            add("page" to page.toString())
        })
    suspend fun archiveMeta(format: String, days: Int): ArchiveMeta =
        get("/decklists/meta", buildList {
            if (format.isNotBlank()) add("format" to format)
            add("days" to days.toString())
        })
    suspend fun archiveDeck(id: Int): ArchiveDeck = get("/decklists/$id")
    /** La matrice dei matchup fra gli archetipi più giocati (routers/archive.py). */
    suspend fun archiveMatchups(format: String, days: Int): ArchiveMatchups =
        get("/decklists/matchups", buildList {
            if (format.isNotBlank()) add("format" to format)
            add("days" to days.toString())
        })
    /** Tipo, costo e immagini delle carte: le chiede il sito a Scryfall e le tiene in cache. */
    suspend fun lookupCards(names: List<String>, game: String = "mtg"): List<CardInfo> =
        post("/cards/lookup", CardLookupIn(game, names))

    /**
     * Un'immagine da Scryfall (cards.scryfall.io). Fuori dal sito: niente token.
     * Scryfall vuole un User-Agent che dica chi chiede: quello di OkHttp
     * ("okhttp/4.x") lo rifiuta con un 400. Quelle già viste arrivano dal telefono,
     * anche dopo un riavvio: Scryfall le dà buone per un anno.
     */
    suspend fun image(url: String): ByteArray = withContext(Dispatchers.IO) {
        val request = Request.Builder().url(url)
            .header("User-Agent", "Mull2Five-Android/${BuildConfig.VERSION_NAME}")
            .header("Accept", "image/*")
            .build()
        val response = try {
            imageClient.newCall(request).execute()
        } catch (e: IOException) {
            throw ApiException(0, texts.offline)
        }
        response.use {
            if (!it.isSuccessful) throw ApiException(it.code, texts.generic(it.code))
            it.body?.bytes() ?: ByteArray(0)
        }
    }

    suspend fun results(id: Int): PublicResults = get("/tournaments/$id/public-results")
    suspend fun meta(id: Int): List<MetaRow> = get("/tournaments/$id/public-meta")
    suspend fun bracket(id: Int): List<BracketMatch> = get("/tournaments/$id/public-bracket")
    suspend fun player(publicId: String): PlayerProfile = get("/tournaments/players/$publicId/public-history")
    suspend fun myElo(): Elo = get("/tournaments/me/elo")
    suspend fun myHistory(): List<HistoryRow> = get("/tournaments/me/history")

    // ── L'account ─────────────────────────────────────────────────────────

    suspend fun logoutEverywhere(): String = decode<Detail>(send("POST", "/auth/logout-all", null)).detail
    /** Il token nuovo: gli altri dispositivi escono, questo resta dentro. */
    suspend fun changePassword(current: String, new: String): String =
        post<PasswordChangeIn, TokenOut>("/auth/me/password", PasswordChangeIn(current, new)).accessToken
    suspend fun changeEmail(newEmail: String, password: String) {
        send("POST", "/auth/me/email", json.encodeToString(EmailChangeIn(newEmail, password)))
    }
    suspend fun exportData(): String = send("GET", "/auth/me/export", null)
    suspend fun deleteAccount(): String = decode<Detail>(send("DELETE", "/auth/me", null)).detail
    suspend fun profiles(): List<ManagedProfile> = get("/auth/me/profiles")
    suspend fun deleteProfile(id: Int) { send("DELETE", "/auth/me/profiles/$id", null) }

    suspend fun googleStatus(): GoogleStatus = get("/auth/google/me")
    suspend fun googleUnlink(): GoogleStatus = decode(send("DELETE", "/auth/google/me", null))
    suspend fun googleLinkTicket(challenge: String): String =
        post<GoogleLinkIn, GoogleLinkTicket>("/auth/google/app/link", GoogleLinkIn(challenge)).ticket
    suspend fun googleLinkFinish(code: String, verifier: String): GoogleStatus =
        post("/auth/google/app/link/finish", GoogleCodeIn(code, verifier))

    /** La scheda che collega Google: come quella dell'accesso, col biglietto. */
    fun googleLinkUrl(app: String, challenge: String, ticket: String): String =
        "$base/auth/google/app/start".toHttpUrl().newBuilder()
            .addQueryParameter("app", app).addQueryParameter("challenge", challenge)
            .addQueryParameter("link", ticket).build().toString()

    // ── Le segnalazioni ───────────────────────────────────────────────────

    suspend fun tickets(): List<Ticket> = get("/tickets/mine")
    suspend fun ticket(id: Int): Ticket = get("/tickets/$id")
    suspend fun openTicket(body: TicketIn): Ticket = post("/tickets", body)
    suspend fun replyTicket(id: Int, body: String): Ticket = post("/tickets/$id/messages", TicketMessageIn(body))
    suspend fun closeTicket(id: Int): Ticket = decode(send("POST", "/tickets/$id/close", null))
    suspend fun reopenTicket(id: Int): Ticket = decode(send("POST", "/tickets/$id/reopen", null))

    // ── La campanella ─────────────────────────────────────────────────────
    // Sempre dell'account, anche agendo per un figlio: il server mette insieme
    // le sue e quelle dei profili che gestisce.

    suspend fun notifications(afterId: Int = 0, offset: Int = 0, limit: Int = 30): NotificationsPage =
        get("/notifications", listOf("after_id" to "$afterId", "offset" to "$offset", "limit" to "$limit"))
    suspend fun unreadNotifications(): UnreadCount = get("/notifications/unread")
    suspend fun markNotificationsRead(ids: List<Int>? = null): UnreadCount =
        post("/notifications/read", NotificationsReadIn(ids))
    suspend fun registerDevice(token: String) {
        send("POST", "/notifications/devices", json.encodeToString(DeviceIn(token)))
    }
    /** Dopo l'uscita: la sessione è già vuota, il token di chi è uscito lo passa chi chiama. */
    suspend fun forgetDevice(token: String, bearer: String) {
        send("POST", "/notifications/devices/forget", json.encodeToString(DeviceIn(token)), bearer = bearer)
    }

    // ── Il trasporto ──────────────────────────────────────────────────────

    private suspend inline fun <reified T> get(path: String, query: List<Pair<String, String>> = emptyList()): T =
        decode(send("GET", path, null, query))

    private suspend inline fun <reified B, reified T> post(path: String, body: B): T =
        decode(send("POST", path, json.encodeToString(body)))

    private inline fun <reified T> decode(text: String): T = json.decodeFromString(text)

    private suspend fun send(
        method: String,
        path: String,
        body: String?,
        query: List<Pair<String, String>> = emptyList(),
        bearer: String? = null,
    ): String = withContext(Dispatchers.IO) {
        val url = "$base$path".toHttpUrl().newBuilder()
            .apply { query.forEach { (key, value) -> addQueryParameter(key, value) } }
            .build()
        val content = when {
            body != null -> body.toRequestBody(JSON_TYPE)
            method == "GET" || method == "DELETE" -> null
            else -> ByteArray(0).toRequestBody(null)
        }
        val token = bearer ?: session.token
        // Per il profilo di un figlio: iscrizioni, pagamenti e liste (acting.js). L'account no.
        val acting = session.acting.value?.takeIf { actsForProfiles && token != null && ACTING_PATHS.any(path::startsWith) }
        val request = Request.Builder().url(url).method(method, content)
            .header("Accept", "application/json")
            .apply { if (token != null) header("Authorization", "Bearer $token") }
            .apply { if (acting != null) header("X-Act-As", acting.id.toString()) }
            .build()
        val response = try {
            client.newCall(request).execute()
        } catch (e: IOException) {
            throw ApiException(0, texts.offline)
        }
        response.use {
            val text = it.body?.string().orEmpty()
            // Con un token passato da fuori la sessione è un'altra: non è lei a essere scaduta.
            if (it.code == 401 && token != null && bearer == null) session.clear()
            if (!it.isSuccessful) throw ApiException(it.code, errorText(text, it.code))
            text
        }
    }

    /** Il `detail` di FastAPI: una frase, o la lista degli errori di validazione. */
    private fun errorText(body: String, status: Int): String {
        val detail = runCatching { json.parseToJsonElement(body).jsonObject["detail"] }.getOrNull()
        return when (detail) {
            is JsonPrimitive -> detail.contentOrNull?.let(texts::translate)
            is JsonArray -> detail.mapNotNull {
                (it as? JsonObject)?.get("msg")?.jsonPrimitive?.contentOrNull
            }.joinToString(" · ").ifBlank { null }
            else -> null
        } ?: texts.generic(status)
    }

    companion object {
        internal val json = Json {
            ignoreUnknownKeys = true
            coerceInputValues = true
            explicitNulls = false
            encodeDefaults = true
        }

        const val PLAYERS_PAGE = 200
        private val JSON_TYPE = "application/json; charset=utf-8".toMediaType()
        private val ACTING_PATHS = listOf("/tournaments", "/decks", "/payments", "/cards")
    }
}

/** I filtri dell'archivio delle liste (decklists.js, readState). */
data class ArchiveFilter(
    val format: String = "",
    val archetype: String = "",
    val card: String = "",
    val days: Int = 90,
    val top: Int = 0,
)

/** I filtri della ricerca degli eventi (events.js, readState). */
data class EventSearch(
    val name: String = "",
    val days: Int = 30,
    val past: Boolean = false,
    val online: Boolean? = null,
    val formats: List<String> = emptyList(),
    val eventTypes: List<String> = emptyList(),
    val rel: List<String> = emptyList(),
    val near: Pair<Double, Double>? = null,
    val radiusKm: Int = 50,
) {
    val filtered: Boolean
        get() = name.isNotBlank() || online != null || formats.isNotEmpty() || eventTypes.isNotEmpty() ||
            rel.isNotEmpty() || near != null
}
