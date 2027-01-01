package it.mull2five.app.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonPrimitive

/*
 * I dati come li dà l'API (backend/app/schemas.py), solo con i campi che l'app
 * usa: il resto lo ignora il parser. I nomi seguono gli schemi del server.
 */

/** La città, se il luogo non la dice già. La sede scelta dal negozio porta la
 *  città in fondo ("Sala, Via Roma 1, Torino"): aggiungerla di nuovo scriveva
 *  "Torino, Torino". Come placeLabel in frontend/js/catalog.js. */
fun cityBeyond(venue: String, city: String): String? {
    val c = city.trim()
    val v = venue.trim()
    if (c.isEmpty() || v.equals(c, ignoreCase = true) || v.endsWith(", $c", ignoreCase = true)) return null
    return c
}

/** TournamentRefOut. */
@Serializable
data class TournamentRef(val id: Int)

/** TournamentOut. */
@Serializable
data class Tournament(
    val id: Int,
    /** Il torneo nei link: se manca, ci va il numero. */
    @SerialName("public_id") val publicId: String? = null,
    val name: String,
    val format: String = "",
    val game: String = "mtg",
    @SerialName("best_of") val bestOf: Int = 3,
    @SerialName("allow_intentional_draws") val allowIntentionalDraws: Boolean = true,
    @SerialName("organizer_name") val organizerName: String? = null,
    @SerialName("organization_name") val organizationName: String? = null,
    @SerialName("organization_slug") val organizationSlug: String? = null,
    @SerialName("event_slug") val eventSlug: String? = null,
    @SerialName("event_name") val eventName: String? = null,
    @SerialName("season_id") val seasonId: Int? = null,
    @SerialName("rules_enforcement_level") val rel: String = "",
    @SerialName("distance_km") val distanceKm: Double? = null,
    @SerialName("pairings_public") val pairingsPublic: Boolean = true,
    @SerialName("standings_public") val standingsPublic: Boolean = true,
    @SerialName("decklists_public") val decklistsPublic: Boolean = false,
    @SerialName("event_type") val eventType: String = "locals",
    val venue: String = "",
    val city: String = "",
    val latitude: Double? = null,
    val longitude: Double? = null,
    @SerialName("starts_on") val startsOn: String,
    @SerialName("start_time") val startTime: String? = null,
    val capacity: Int = 0,
    @SerialName("entry_fee_cents") val entryFeeCents: Int = 0,
    @SerialName("entry_fee_now_cents") val entryFeeNowCents: Int = 0,
    val currency: String = "EUR",
    val status: String = "published",
    val structure: String = "",
    @SerialName("swiss_rounds") val swissRounds: Int = 0,
    @SerialName("top_cut_size") val topCutSize: Int = 0,
    @SerialName("top_cut_auto") val topCutAuto: Boolean = false,
    @SerialName("table_size") val tableSize: Int = 2,
    @SerialName("round_timer_minutes") val roundTimerMinutes: Int = 50,
    @SerialName("can_manage") val canManage: Boolean = false,
    @SerialName("decklist_required") val decklistRequired: Boolean = false,
    @SerialName("decklist_locked") val decklistLocked: Boolean = false,
    @SerialName("decklist_formats") val decklistFormats: List<String> = listOf(""),
    @SerialName("check_in_required") val checkInRequired: Boolean = false,
    @SerialName("self_check_in_enabled") val selfCheckInEnabled: Boolean = false,
    @SerialName("registration_mode") val registrationMode: String = "open",
    @SerialName("refund_policy") val refundPolicy: String = "",
    val description: String = "",
    @SerialName("pay_at_event") val payAtEvent: Boolean = true,
    @SerialName("pay_stripe") val payStripe: Boolean = false,
    @SerialName("pay_paypal") val payPaypal: Boolean = false,
    @SerialName("registered_players") val registeredPlayers: Int = 0,
    val invites: Int = 0,
    val source: String = "",
    @SerialName("external_url") val externalUrl: String = "",
    @SerialName("is_online") val isOnline: Boolean = false,
    @SerialName("online_platform") val onlinePlatform: String = "",
    @SerialName("online_link") val onlineLink: String = "",
) {
    val place: String get() = listOf(venue, cityBeyond(venue, city).orEmpty()).filter { it.isNotBlank() }.joinToString(", ")

    /** I tornei vetrina importati dal Locator di Wizards: ci si iscrive altrove. */
    val isShowcase: Boolean get() = source == "wizards"

    val isFull: Boolean get() = capacity in 1..registeredPlayers

    /** Negli eventi ufficiali l'ID Wizards serve: risultati e inviti arrivano lì. */
    val needsPublisherId: Boolean
        get() = eventType in setOf("rcq", "store_championship", "premier") || invites > 0

    /** I modi di pagare che il torneo accetta (event.js, paymentMethods). */
    fun paymentMethods(onlineEnabled: Boolean): List<String> = buildList {
        if (payAtEvent) add("at_event")
        if (onlineEnabled && payStripe) add("stripe")
        if (onlineEnabled && payPaypal) add("paypal")
    }
}

/** UserOut. */
@Serializable
data class User(
    val id: Int,
    val email: String,
    @SerialName("display_name") val displayName: String,
    val role: String = "player",
    @SerialName("public_id") val publicId: String = "",
)

/** RegistrationOut. */
@Serializable
data class Registration(
    val id: Int,
    @SerialName("tournament_id") val tournamentId: Int,
    @SerialName("wizards_account") val wizardsAccount: String = "",
    @SerialName("checked_in") val checkedIn: Boolean = false,
    val dropped: Boolean = false,
    val waitlisted: Boolean = false,
    @SerialName("decklist_status") val decklistStatus: String = "missing",
    @SerialName("payment_status") val paymentStatus: String = "pending",
    @SerialName("amount_due_cents") val amountDueCents: Int = 0,
    @SerialName("discount_code") val discountCode: String = "",
    /** Il nome del biglietto, vuoto per la quota del torneo. */
    @SerialName("entry_option") val entryOption: String = "",
    @SerialName("fixed_table") val fixedTable: Int? = null,
    @SerialName("team_name") val teamName: String? = null,
    @SerialName("game_handle") val gameHandle: String = "",
    @SerialName("online_link") val onlineLink: String = "",
    @SerialName("payment_due_by") val paymentDueBy: String? = null,
    @SerialName("checkout_url") val checkoutUrl: String = "",
) {
    val isPaid: Boolean get() = paymentStatus == "paid" || paymentStatus == "confirmed"
}

/** MyRegistrationOut: un'iscrizione con il suo torneo. */
@Serializable
data class MyRegistration(val tournament: Tournament, val registration: Registration)

/** SeatOut: un posto a un tavolo da tre o da quattro. */
@Serializable
data class Seat(
    @SerialName("registration_id") val registrationId: Int,
    val name: String,
    val handle: String = "",
)

/** PairingOut. */
@Serializable
data class Pairing(
    val id: Int,
    @SerialName("table_number") val tableNumber: Int = 0,
    @SerialName("player_a") val playerA: String,
    @SerialName("player_a_registration_id") val playerARegistrationId: Int,
    @SerialName("player_b") val playerB: String? = null,
    @SerialName("player_b_registration_id") val playerBRegistrationId: Int? = null,
    val result: String = "",
    @SerialName("match_wins_a") val matchWinsA: Int = 0,
    @SerialName("match_wins_b") val matchWinsB: Int = 0,
    @SerialName("extra_seconds") val extraSeconds: Int = 0,
    @SerialName("assigned_judge_id") val assignedJudgeId: Int? = null,
    @SerialName("assigned_judge_name") val assignedJudgeName: String = "",
    @SerialName("table_status") val tableStatus: String = "playing",
    @SerialName("report_status") val reportStatus: String = "",
    @SerialName("report_score") val reportScore: String = "",
    @SerialName("report_reporter_registration_id") val reportReporterRegistrationId: Int? = null,
    @SerialName("report_reporter_name") val reportReporterName: String = "",
    @SerialName("player_a_handle") val playerAHandle: String = "",
    @SerialName("player_b_handle") val playerBHandle: String = "",
    @SerialName("judge_called_by_me") val judgeCalledByMe: Boolean = false,
    /** Solo ai tavoli da tre o da quattro: lì non c'è un punteggio, c'è il posto di chi ha vinto (da 1, 0 è patta). */
    val seats: List<Seat> = emptyList(),
    @SerialName("winner_seat") val winnerSeat: Int? = null,
    @SerialName("lost_seats") val lostSeats: List<Int> = emptyList(),
    @SerialName("report_winner_seat") val reportWinnerSeat: Int? = null,
) {
    val isMultiplayer: Boolean get() = seats.isNotEmpty()

    /** Chi siede al tavolo, in ordine di posto: due, tre o quattro. Chi riposa è solo (table-seats.js). */
    val seated: List<Seat>
        get() = if (isMultiplayer) seats else listOfNotNull(
            Seat(playerARegistrationId, playerA, playerAHandle),
            playerBRegistrationId?.let { Seat(it, playerB.orEmpty(), playerBHandle) },
        )

    /** Il posto di un iscritto, da 1; zero se a questo tavolo non c'è. */
    fun seatOf(registrationId: Int): Int = seated.indexOfFirst { it.registrationId == registrationId } + 1

    /** I posti ancora in gioco: chi ha perso a tavolino è fuori mentre gli altri continuano. */
    val seatsInPlay: List<Int> get() = seated.indices.map { it + 1 } - lostSeats.toSet()

    /** Il risultato scritto, come si rimanda al server; `null` se non c'è. */
    val savedResult: ResultIn?
        get() = when {
            result.isBlank() -> null
            isMultiplayer -> ResultIn(winnerSeat = winnerSeat ?: 0)
            else -> ResultIn(matchWinsA, matchWinsB)
        }

    /** Quello proposto e non ancora confermato; `null` se non c'è. */
    val reportedResult: ResultIn?
        get() = if (isMultiplayer) reportWinnerSeat?.let { ResultIn(winnerSeat = it) }
        else reportScore.split('-').mapNotNull(String::toIntOrNull).takeIf { it.size == 2 }?.let { ResultIn(it[0], it[1]) }
}

/** RoundOut. */
@Serializable
data class Round(
    val id: Int,
    val number: Int,
    val phase: String = "swiss",
    @SerialName("is_published") val isPublished: Boolean = true,
    @SerialName("ends_at") val endsAt: String? = null,
    /** Abbinato prima della correzione di un risultato: gli incontri possono essere sbagliati. */
    val outdated: Boolean = false,
    val pairings: List<Pairing> = emptyList(),
)

/** StandingOut. */
@Serializable
data class Standing(
    val position: Int,
    @SerialName("registration_id") val registrationId: Int,
    val name: String,
    val dropped: Boolean = false,
    val points: Int = 0,
    val record: String = "",
)

/** RegistrationFieldOut: le domande in più che l'organizzatore mette al torneo. */
@Serializable
data class RegistrationField(
    val id: Int,
    val label: String,
    val kind: String = "text",
    val options: List<String> = emptyList(),
    val required: Boolean = false,
)

/** SavedDeckOut: le liste salvate nel profilo. */
@Serializable
data class SavedDeck(
    val id: Int,
    val name: String,
    val game: String = "mtg",
    val format: String = "",
    val archetype: String = "",
    @SerialName("raw_text") val rawText: String = "",
    @SerialName("main_count") val mainCount: Int = 0,
    @SerialName("side_count") val sideCount: Int = 0,
    /** Le regole del formato non rispettate (numero di carte, copie): vuoto, è a posto. */
    val errors: List<String> = emptyList(),
)

@Serializable
data class Payment(@SerialName("checkout_url") val checkoutUrl: String = "")

@Serializable
data class PaymentOptions(val online: Boolean = false)

@Serializable
data class AuthRules(
    @SerialName("min_account_age") val minAccountAge: Int = 14,
    @SerialName("google_login") val googleLogin: Boolean = false,
)

@Serializable
data class TokenOut(@SerialName("access_token") val accessToken: String)

/** GoogleFinishOut: il token, o i dati per completare la registrazione. */
@Serializable
data class GoogleFinish(
    @SerialName("access_token") val accessToken: String? = null,
    @SerialName("linked_existing") val linkedExisting: Boolean = false,
    @SerialName("signup_email") val signupEmail: String? = null,
    @SerialName("signup_name") val signupName: String? = null,
)

// ── Quello che l'app manda ────────────────────────────────────────────────

@Serializable
data class LoginIn(val email: String, val password: String)

@Serializable
data class SignupIn(
    val email: String,
    @SerialName("display_name") val displayName: String,
    val password: String,
    @SerialName("age_confirmed") val ageConfirmed: Boolean,
    @SerialName("terms_accepted") val termsAccepted: Boolean,
    val language: String,
)

@Serializable
data class ForgotPasswordIn(val email: String, val language: String)

@Serializable
data class LanguageIn(val language: String)

@Serializable
data class GoogleCodeIn(val code: String, val verifier: String)

@Serializable
data class GoogleSignupIn(
    val code: String,
    val verifier: String,
    @SerialName("display_name") val displayName: String,
    @SerialName("age_confirmed") val ageConfirmed: Boolean,
    @SerialName("terms_accepted") val termsAccepted: Boolean,
    val language: String,
)

/** EntryOptionOut: un biglietto in vendita oltre alla quota, «Torneo e cena». */
@Serializable
data class EntryOption(
    val id: Int,
    val name: String,
    @SerialName("price_cents") val priceCents: Int,
    @SerialName("sold_out") val soldOut: Boolean = false,
)

/** RegistrationCreate. */
@Serializable
data class RegistrationIn(
    @SerialName("wizards_account") val wizardsAccount: String = "",
    @SerialName("discount_code") val discountCode: String = "",
    @SerialName("game_handle") val gameHandle: String = "",
    val answers: Map<String, JsonPrimitive> = emptyMap(),
    @SerialName("payment_method") val paymentMethod: String? = null,
    /** Il biglietto scelto. Null: la quota del torneo. */
    @SerialName("entry_option_id") val entryOptionId: Int? = null,
)

/** PairingResultIn: i game vinti da A e da B, come li vede il pairing. In tre o in quattro solo `winnerSeat`. */
@Serializable
data class ResultIn(
    @SerialName("match_wins_a") val matchWinsA: Int? = null,
    @SerialName("match_wins_b") val matchWinsB: Int? = null,
    val draws: Int = 0,
    @SerialName("winner_seat") val winnerSeat: Int? = null,
)

@Serializable
data class RejectIn(val note: String = "")

@Serializable
data class CheckoutIn(val provider: String)

/** DeckNamesOut. */
@Serializable
data class DeckNames(val names: List<String> = emptyList())

/** DecklistCreate. */
@Serializable
data class DecklistIn(
    @SerialName("raw_text") val rawText: String,
    val archetype: String = "",
    val format: String = "",
)
