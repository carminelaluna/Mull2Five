package it.mull2five.app.ui.manage

import androidx.annotation.StringRes
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import it.mull2five.app.AppContainer
import it.mull2five.app.R
import it.mull2five.app.data.Api
import it.mull2five.app.data.ApiException
import it.mull2five.app.data.DeskRegistration
import it.mull2five.app.data.NoShowIn
import it.mull2five.app.data.Pairing
import it.mull2five.app.data.Penalty
import it.mull2five.app.data.PenaltyIn
import it.mull2five.app.data.ResultIn
import it.mull2five.app.data.Round
import it.mull2five.app.data.StaffIn
import it.mull2five.app.data.StaffMember
import it.mull2five.app.data.Standing
import it.mull2five.app.data.StartCheck
import it.mull2five.app.data.TableDeckCheck
import it.mull2five.app.data.TableDeckCheckIn
import it.mull2five.app.data.Tournament
import it.mull2five.app.data.TournamentRole
import it.mull2five.app.data.hasResults
import it.mull2five.app.data.isOpen
import it.mull2five.app.data.nextBracketMatches
import it.mull2five.app.data.seats
import it.mull2five.app.data.toWarnAbout
import it.mull2five.app.data.topCutIsNext
import it.mull2five.app.ui.Load
import it.mull2five.app.ui.UiText
import kotlinx.coroutines.launch

/** Tutto quello che si vede gestendo un torneo. */
data class Managed(
    val tournament: Tournament,
    val role: TournamentRole,
    val rounds: List<Round>,
    val penalties: List<Penalty>,
    val deckChecks: List<TableDeckCheck>,
    val staff: List<StaffMember>,
    /** Chi si è ritirato. Si sa solo a svizzera finita, quando decide quanti entrano nella Top cut. */
    val dropped: Set<Int> = emptySet(),
) {
    val running: Boolean get() = tournament.status == "running"
    val lastRound: Round? get() = rounds.lastOrNull()

    /** Il turno dopo si può generare: tutti i tavoli dell'ultimo hanno un risultato. */
    val roundDone: Boolean get() = lastRound?.pairings.orEmpty().none { it.isOpen }

    /** 2 sono le semifinali; `null` se si gioca ancora la svizzera. */
    val nextBracketMatches: Int? get() = tournament.nextBracketMatches(rounds, dropped)

    /** Dopo la finale non c'è altro da generare: chiederlo al server chiude il torneo. */
    val canCreateRound: Boolean get() = running && role.canRunRounds && nextBracketMatches != 0

    /**
     * Il turno che chi guarda può rifare: l'ultimo, prima che un tavolo abbia un
     * risultato. Quelli solo segnati dai giocatori non fermano: la conferma dice che si perdono.
     */
    val redoable: Round? get() = lastRound?.takeIf { running && role.canRunRounds && !it.hasResults }

    /** Il turno abbinato prima di una correzione. A torneo chiuso non c'è più niente da rifare. */
    val outdatedRound: Round? get() = if (running) rounds.toWarnAbout() else null

    /** Con uno scorekeeper, il risultato di un judge aspetta la sua conferma. */
    val judgeProposes: Boolean get() = role.role == "judge" && staff.any { it.role == "scorekeeper" }
}

enum class ManageTab { TABLES, STANDINGS, PLAYERS, STAFF }

/** La Regia nell'app: le stesse azioni di control.html, con gli stessi permessi. */
class ManageViewModel(private val c: AppContainer, private val id: Int) : ViewModel() {
    private val api: Api get() = c.staffApi

    var state by mutableStateOf<Load<Managed>>(Load.Loading)
        private set
    var standings by mutableStateOf<Load<List<Standing>>>(Load.Loading)
        private set
    var players by mutableStateOf<Load<List<DeskRegistration>>>(Load.Loading)
        private set
    var busy by mutableStateOf(false)
        private set
    var message by mutableStateOf<UiText?>(null)
        private set
    var messageIsError by mutableStateOf(false)
        private set

    /** Un turno oltre quelli previsti: il server chiede conferma. */
    var askExtraRound by mutableStateOf(false)
        private set

    /** "Avvia il torneo" è stato toccato: chi resterebbe fuori, da confermare prima di partire. */
    var askStart by mutableStateOf<StartCheck?>(null)
        private set
    var tab by mutableStateOf(ManageTab.TABLES)
        private set

    /** I turni da rifare di cui si è scelto di non vedere più l'avviso. */
    var leftAsIs by mutableStateOf(emptySet<Int>())
        private set

    val userId: Int? get() = c.session.user.value?.id

    /** Cambia a ogni azione: una lettura partita prima non copre quello che l'azione ha fatto. */
    private var version = 0

    fun select(value: ManageTab) {
        tab = value
        message = null
        viewModelScope.launch { loadTab() }
    }

    fun load() {
        viewModelScope.launch {
            val started = version
            c.attempt {
                val role = api.myRole(id)
                // Non più nello staff: la schermata non ha niente da mostrare.
                if (!role.isStaff) throw ApiException(403, c.texts.translate("Torneo non trovato"))
                val tournament = api.tournament(id)
                val rounds = rounds()
                Managed(
                    tournament, role, rounds, api.penalties(id), api.tableDeckChecks(id), api.staff(id),
                    dropped(tournament, rounds),
                )
            }.onSuccess { if (started == version) state = Load.Ready(it) }
                .onFailure { if (state !is Load.Ready) state = Load.Failed(c.messageOf(it)) }
            loadTab()
        }
    }

    /** Il giro ogni pochi secondi: solo quello che cambia mentre si gioca. */
    suspend fun poll() {
        val current = (state as? Load.Ready)?.value ?: return
        if (busy || !current.running) return
        val started = version
        c.attempt {
            val tournament = api.tournament(id)
            val rounds = rounds()
            current.copy(
                tournament = tournament,
                rounds = rounds,
                penalties = api.penalties(id),
                deckChecks = api.tableDeckChecks(id),
                dropped = dropped(tournament, rounds),
            )
        }.onSuccess { if (started == version) state = Load.Ready(it) }
    }

    private suspend fun rounds(): List<Round> = api.rounds(id).sortedBy { it.number }

    private suspend fun dropped(t: Tournament, rounds: List<Round>): Set<Int> =
        if (!t.topCutIsNext(rounds)) emptySet()
        else api.standings(id).filter { it.dropped }.map { it.registrationId }.toSet()

    private suspend fun loadTab() {
        when (tab) {
            ManageTab.STANDINGS -> c.attempt { api.standings(id) }
                .onSuccess { standings = Load.Ready(it) }
                .onFailure { if (standings !is Load.Ready) standings = Load.Failed(c.messageOf(it)) }
            ManageTab.PLAYERS -> c.attempt { allPlayers() }
                .onSuccess { players = Load.Ready(it) }
                .onFailure { if (players !is Load.Ready) players = Load.Failed(c.messageOf(it)) }
            else -> Unit
        }
    }

    private suspend fun allPlayers(): List<DeskRegistration> {
        val all = mutableListOf<DeskRegistration>()
        do {
            val page = api.players(id, page = all.size / Api.PLAYERS_PAGE + 1)
            all += page
        } while (page.size == Api.PLAYERS_PAGE)
        return all.sortedBy { it.player.displayName.lowercase() }
    }

    // ── Il torneo e il turno ──────────────────────────────────────────────

    fun checkStart() = act { askStart = api.startCheck(id) }

    fun dismissStart() {
        askStart = null
    }

    fun start() {
        askStart = null
        act(R.string.manage_started) { api.startTournament(id) }
    }

    fun reopen() = act(R.string.manage_reopened) { api.reopenTournament(id) }

    fun close() = act(R.string.manage_closed) { api.closeTournament(id) }

    fun createRound(force: Boolean = false) {
        askExtraRound = false
        act(R.string.manage_round_created) {
            try {
                api.createRound(id, force)
            } catch (e: ApiException) {
                // "EXTRA_SWISS_ROUND: …": il messaggio lo spiega la finestra di conferma.
                if (e.status != 409 || !e.message.orEmpty().startsWith("EXTRA_SWISS_ROUND")) throw e
                askExtraRound = true
                throw Asked
            }
        }
    }

    fun dismissExtraRound() {
        askExtraRound = false
    }

    fun redoRound(round: Round) = act {
        val redone = api.redoRound(id, round.id)
        message = UiText.Res(if (redone.seats == round.seats) R.string.manage_redo_same else R.string.manage_redo_changed)
        messageIsError = false
    }

    fun leaveAsIs(round: Round) {
        leftAsIs += round.id
    }

    fun restartTimer(minutes: Int) = act { api.restartTimer(id, minutes) }
    fun extendTimer(minutes: Int) = act { api.extendTimer(id, minutes) }
    fun stopTimer() = act { api.stopTimer(id) }

    // ── Il tavolo ─────────────────────────────────────────────────────────

    /** `correction`: cambia un risultato già scritto e resta nel registro, solo l'organizzatore. */
    fun saveResult(p: Pairing, body: ResultIn, correction: Boolean, proposed: Boolean) =
        act(if (proposed) R.string.manage_result_proposed else R.string.manage_result_saved) {
            if (correction) {
                api.correctResult(id, p.id, body)
                leftAsIs = emptySet()   // una correzione nuova merita un avviso nuovo
            } else {
                api.setResult(id, p.id, body)
            }
        }

    fun confirmReport(p: Pairing) = act(R.string.result_confirmed_now) { api.confirmReport(id, p.id) }
    fun extendTable(p: Pairing, minutes: Int) = act { api.extendTable(id, p.id, minutes) }
    fun assign(p: Pairing, user: Int?) = act { api.assignTable(id, p.id, user) }
    fun setStatus(p: Pairing, status: String) = act { api.setTableStatus(id, p.id, status) }

    fun noShow(p: Pairing, registrationId: Int, drop: Boolean) =
        act(R.string.manage_no_show_done) { api.noShow(id, p.id, NoShowIn(registrationId, drop)) }

    fun withdrawLoss(p: Pairing, registrationId: Int) =
        act(R.string.manage_loss_withdrawn) { api.withdrawLoss(id, p.id, registrationId) }

    fun penalty(roundId: Int, registrationId: Int, kind: String, note: String) =
        act(R.string.manage_penalty_done) { api.addPenalty(id, PenaltyIn(registrationId, roundId, kind, note.trim())) }

    fun deckCheck(registrationId: Int, result: String, note: String) =
        act(R.string.manage_deck_check_done) { api.addDeckCheck(id, TableDeckCheckIn(registrationId, result, note.trim())) }

    // ── Il banco e lo staff ───────────────────────────────────────────────

    fun checkIn(r: DeskRegistration, value: Boolean) = act { api.setCheckIn(id, r.id, value) }
    fun drop(r: DeskRegistration, value: Boolean) = act { api.setDropped(id, r.id, value) }
    fun remove(r: DeskRegistration) = act(R.string.manage_player_removed) { api.removeRegistration(id, r.id) }
    fun markPaid(r: DeskRegistration) = act { api.markPaid(id, r.id) }

    fun addStaff(email: String, role: String, onDone: () -> Unit) = act(R.string.manage_staff_added) {
        api.addStaff(id, StaffIn(email.trim(), role))
        onDone()
    }

    fun removeStaff(member: StaffMember) = act(R.string.manage_staff_removed) { api.removeStaff(id, member.id) }

    fun clearMessage() {
        message = null
    }

    private fun act(@StringRes done: Int? = null, block: suspend () -> Unit) {
        if (busy) return
        busy = true
        message = null
        version++
        viewModelScope.launch {
            c.attempt { block() }
                .onSuccess { done?.let { message = UiText.Res(it); messageIsError = false } }
                .onFailure { if (it !== Asked) { message = UiText.Raw(c.messageOf(it)); messageIsError = true } }
            busy = false
            load()
        }
    }

    /** L'azione si è fermata a chiedere conferma: non è un errore da mostrare. */
    private object Asked : Exception() {
        private fun readResolve(): Any = Asked
    }
}
