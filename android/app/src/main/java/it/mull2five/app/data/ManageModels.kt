package it.mull2five.app.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.time.Instant

/*
 * Gestire un torneo dall'app: staff del negozio, capojudge, scorekeeper e judge
 * (la Regia del sito, frontend/js/console.js). Creare un torneo no: quello resta
 * al sito.
 */

/** TournamentRoleOut: che cosa si è su questo torneo, e quindi cosa si può fare. */
@Serializable
data class TournamentRole(
    val role: String = "none",
    @SerialName("can_manage_judges") val canManageJudges: Boolean = false,
) {
    val isOrganizer: Boolean get() = role == "organizer"
    val canRunRounds: Boolean get() = role == "organizer" || role == "head_judge"
    val canConfirm: Boolean get() = canRunRounds || role == "scorekeeper"
    val isStaff: Boolean get() = canConfirm || role == "judge"

    /** La squalifica è di chi comanda la sala: il server rifiuta gli altri. */
    val canDisqualify: Boolean get() = canRunRounds
    val canReadDecks: Boolean get() = canRunRounds || role == "judge"
}

/** StaffOut. */
@Serializable
data class StaffMember(
    val id: Int,
    @SerialName("user_id") val userId: Int,
    @SerialName("display_name") val displayName: String,
    val role: String = "judge",
)

/** PenaltyOut. */
@Serializable
data class Penalty(
    val id: Int,
    @SerialName("registration_id") val registrationId: Int,
    @SerialName("round_id") val roundId: Int? = null,
    val kind: String = "warning",
    val note: String = "",
)

/** PenaltyHistoryOut: una penalità del giocatore in un altro torneo. */
@Serializable
data class PastPenalty(
    @SerialName("tournament_name") val tournamentName: String,
    @SerialName("starts_on") val startsOn: String,
    val kind: String = "warning",
    val note: String = "",
)

/** DeckCheckOut: il controllo di una lista al tavolo. */
@Serializable
data class TableDeckCheck(
    val id: Int,
    @SerialName("registration_id") val registrationId: Int,
    @SerialName("round_number") val roundNumber: Int? = null,
    @SerialName("judge_name") val judgeName: String = "",
    val result: String = "ok",
    val note: String = "",
)

/** UserOut, il nome di un iscritto. */
@Serializable
data class DeskPlayer(@SerialName("display_name") val displayName: String)

/** OrganizerRegistrationOut: un iscritto come lo vede il banco. */
@Serializable
data class DeskRegistration(
    val id: Int,
    val player: DeskPlayer,
    @SerialName("checked_in") val checkedIn: Boolean = false,
    val dropped: Boolean = false,
    val waitlisted: Boolean = false,
    @SerialName("decklist_status") val decklistStatus: String = "missing",
    @SerialName("payment_status") val paymentStatus: String = "pending",
    @SerialName("amount_due_cents") val amountDueCents: Int = 0,
    @SerialName("entry_option") val entryOption: String = "",
) {
    val isPaid: Boolean get() = paymentStatus == "paid" || paymentStatus == "confirmed"
    val owes: Boolean get() = !isPaid && amountDueCents > 0
}

/** LeftOutOut: chi resterebbe fuori avviando adesso, per un motivo. */
@Serializable
data class LeftOut(val reason: String, val names: List<String> = emptyList())

/** StartCheckOut: in quanti si giocherebbe avviando adesso. */
@Serializable
data class StartCheck(
    val playing: Int,
    @SerialName("left_out") val leftOut: List<LeftOut> = emptyList(),
)

/** In che stato è un tavolo: il risultato e il referto contano più dello stato messo a mano. */
enum class TableState { BYE, DONE, CONFLICT, PROPOSED, ATTENTION, CALLED, PLAYING }

val Pairing.state: TableState
    get() = when {
        playerBRegistrationId == null -> TableState.BYE
        result.isNotBlank() -> TableState.DONE
        reportStatus == "conflict" -> TableState.CONFLICT
        reportStatus == "pending" -> TableState.PROPOSED
        tableStatus == "attention" -> TableState.ATTENTION
        tableStatus == "called" -> TableState.CALLED
        else -> TableState.PLAYING
    }

/** Il tavolo aspetta ancora un risultato. */
val Pairing.isOpen: Boolean get() = state != TableState.BYE && state != TableState.DONE

/** Serve un judge: l'hanno chiamato, anche con un risultato già proposto, o i giocatori non sono d'accordo. */
val Pairing.callsJudge: Boolean get() = isOpen && (tableStatus == "attention" || state == TableState.CONFLICT)

/** I secondi che restano al turno, o a un tavolo: il tempo in più dato dal judge vale finché gioca. */
fun Round.secondsLeft(table: Pairing? = null, now: Instant = Instant.now()): Long? =
    endsAt?.let { Formats.secondsTo(it, now) }?.plus(table?.takeIf { it.isOpen }?.extraSeconds ?: 0)

/** Quante partite del turno mancano, e quante sono in tutto: un bye non si gioca (tables-left.js, tablesLeft). */
val Round.tablesLeft: Pair<Int, Int>
    get() = pairings.count { it.isOpen } to pairings.count { it.state != TableState.BYE }

/** Con un risultato scritto il turno non si rifà più. Un bye non conta. */
val Round.hasResults: Boolean get() = pairings.any { it.state == TableState.DONE }

/**
 * Gli incontri di un turno del tabellone, bye compresi: con 5 giocatori se ne gioca uno, ma sono i quarti.
 * Quattro tavoli da quattro però sono le semifinali: chi vince va in finale (console.js, bracketStep).
 */
val Round.bracketMatches: Int
    get() = when {
        phase == "swiss" -> 0
        pairings.size == 4 && pairings.any { it.isMultiplayer } -> 2
        else -> pairings.size
    }

/** Chi è a che tavolo: se un turno rifatto è uguale, gli abbinamenti non sono cambiati. */
val Round.seats: Set<Pair<Int, Set<Int>>>
    get() = pairings.map { p -> p.tableNumber to p.seated.map { it.registrationId }.toSet() }.toSet()

/**
 * Il turno abbinato prima di una correzione di cui avvisare, se c'è (console.js,
 * roundToWarnAbout). In svizzera solo l'ultimo: quello generato dopo tiene già
 * conto di tutto. Nel tabellone anche uno passato: chi doveva uscire sta ancora giocando.
 */
fun List<Round>.toWarnAbout(): Round? = lastOrNull { it.outdated && (it.id == last().id || it.phase != "swiss") }

/** I posti di un tabellone: la potenza di due che contiene questi giocatori. */
private fun bracketSize(players: Int): Int {
    var size = 2
    while (size < players) size *= 2
    return size
}

private val List<Round>.seated: Set<Int>
    get() = flatMap { it.pairings }.flatMap { it.seated }.map { it.registrationId }.toSet()

private val Tournament.atFour: Boolean get() = tableSize > 2

/** I turni di svizzera che bastano: a quattro sono meno, gli stessi di `default_rounds` (multiplayer.py). */
private fun Tournament.roundsFor(players: Int): Int =
    if (atFour) 3 + listOf(16, 34, 128, 208, 304, 540, 960).count { players > it }
    else bracketSize(players).countTrailingZeroBits()

/** La svizzera è finita: il prossimo turno è il primo della Top cut. */
fun Tournament.topCutIsNext(rounds: List<Round>): Boolean {
    if (structure != "swiss_topcut" || rounds.lastOrNull()?.phase != "swiss") return false
    // Senza un numero scelto i turni svizzeri sono quelli che bastano per i giocatori.
    val planned = if (swissRounds > 0) swissRounds else roundsFor(rounds.seated.size)
    return rounds.size >= planned
}

/**
 * Gli incontri del prossimo turno di tabellone, bye compresi: 2 sono le semifinali
 * (console.js, nextBracketMatches). `null` se si gioca ancora la svizzera, 0 se la
 * finale c'è già.
 */
fun Tournament.nextBracketMatches(rounds: List<Round>, dropped: Set<Int>): Int? {
    val last = rounds.lastOrNull() ?: return null
    if (last.phase != "swiss") return last.pairings.size / (if (atFour) 4 else 2)
    if (!topCutIsNext(rounds)) return null
    val playing = (rounds.seated - dropped).size
    if (atFour) return if (topCutSize >= 16 && playing >= 12) 2 else 1
    // Automatica: gli stessi numeri di `top_cut_for` (services/bracket.py), su chi ha giocato.
    val cut = if (!topCutAuto) topCutSize else if (rounds.seated.size <= 16) 4 else 8
    return bracketSize(minOf(cut, playing)) / 2
}

/** I tavoli da mostrare: uno dei filtri, e il numero del tavolo o un pezzo di nome. */
enum class TableFilter { ALL, OPEN, TO_CONFIRM, MINE }

fun List<Pairing>.filtered(filter: TableFilter, query: String, userId: Int?): List<Pairing> {
    val q = query.trim()
    return filter {
        when (filter) {
            TableFilter.ALL -> true
            TableFilter.OPEN -> it.isOpen
            TableFilter.TO_CONFIRM -> it.state == TableState.PROPOSED || it.state == TableState.CONFLICT
            TableFilter.MINE -> userId != null && it.assignedJudgeId == userId
        }
    }.filter {
        // Un numero è un tavolo: cercando il 2 non si vuole anche il 12.
        if (q.isNotEmpty() && q.all(Char::isDigit)) it.tableNumber.toString() == q
        else it.seated.any { seat -> seat.name.contains(q, ignoreCase = true) }
    }.sortedBy { it.tableNumber }
}

// ── Quello che l'app manda ────────────────────────────────────────────────

/** RegenerateRoundIn: il turno che si sta guardando. Se intanto ne è nato un altro, il server rifiuta. */
@Serializable
data class RedoRoundIn(@SerialName("round_id") val roundId: Int)

/** TimerRestartIn, TimerExtendIn, TableExtendIn. */
@Serializable
data class MinutesIn(val minutes: Int)

/** TableAssignIn: senza `userId` il tavolo torna libero. */
@Serializable
data class TableAssignIn(@SerialName("user_id") val userId: Int?)

@Serializable
data class TableStatusIn(val status: String)

/** TardinessIn: chi non si presenta perde il match, e si può anche ritirare. */
@Serializable
data class NoShowIn(
    @SerialName("registration_id") val registrationId: Int,
    val drop: Boolean,
    val penalty: String = "match_loss",
)

/** PenaltyCreate. */
@Serializable
data class PenaltyIn(
    @SerialName("registration_id") val registrationId: Int,
    @SerialName("round_id") val roundId: Int,
    val kind: String,
    val note: String,
)

/** DeckCheckIn. */
@Serializable
data class TableDeckCheckIn(
    @SerialName("registration_id") val registrationId: Int,
    val result: String,
    val note: String,
)

@Serializable
data class StaffIn(val email: String, val role: String)
