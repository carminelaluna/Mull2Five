package it.mull2five.app.ui.mine

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import it.mull2five.app.AppContainer
import it.mull2five.app.R
import it.mull2five.app.data.ApiException
import it.mull2five.app.data.DecklistIn
import it.mull2five.app.data.Formats
import it.mull2five.app.data.Pairing
import it.mull2five.app.data.Registration
import it.mull2five.app.data.ResultIn
import it.mull2five.app.data.Round
import it.mull2five.app.data.SavedDeck
import it.mull2five.app.data.Scores
import it.mull2five.app.data.Seat
import it.mull2five.app.data.Standing
import it.mull2five.app.data.SubmittedDeck
import it.mull2five.app.data.Tournament
import it.mull2five.app.data.isOpen
import it.mull2five.app.ui.Badge
import it.mull2five.app.ui.Countdown
import it.mull2five.app.ui.DeckView
import it.mull2five.app.ui.ErrorBox
import it.mull2five.app.ui.Load
import it.mull2five.app.ui.LoadingBox
import it.mull2five.app.ui.LocalContainer
import it.mull2five.app.ui.MainButton
import it.mull2five.app.ui.Panel
import it.mull2five.app.ui.Plate
import it.mull2five.app.ui.PlateBar
import it.mull2five.app.ui.SeatNames
import it.mull2five.app.ui.SectionTitle
import it.mull2five.app.ui.SoftButton
import it.mull2five.app.ui.Tone
import it.mull2five.app.ui.UiText
import it.mull2five.app.ui.appViewModel
import it.mull2five.app.ui.asString
import it.mull2five.app.ui.decks.DeckNameField
import it.mull2five.app.ui.event.Choice
import it.mull2five.app.ui.events.kindText
import it.mull2five.app.ui.login.SubmitButton
import it.mull2five.app.ui.manage.tablesLeftText
import it.mull2five.app.ui.openExternal
import it.mull2five.app.ui.openInTab
import it.mull2five.app.ui.rememberTextFilePicker
import it.mull2five.app.ui.resultText
import it.mull2five.app.ui.theme.Brand
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch

data class MyTournament(
    val tournament: Tournament,
    val registration: Registration,
    val round: Round?,
    val standings: List<Standing>,
    /** L'ultimo turno con tutti i tavoli, se l'organizzatore pubblica gli abbinamenti. */
    val allRound: Round? = null,
) {
    /** Negli eventi ufficiali l'ID presso l'editore serve per risultati e inviti. */
    val official: Boolean
        get() = tournament.eventType in setOf("rcq", "store_championship", "premier") || tournament.invites > 0

    /** Il proprio tavolo nell'ultimo turno: si cerca per iscrizione, i nomi possono ripetersi. */
    val pairing: Pairing?
        get() = round?.pairings?.firstOrNull { it.seatOf(registration.id) != 0 }

    /** Si sta giocando: il tavolo viene prima di tutto il resto. */
    val live: Boolean
        get() = tournament.status == "running" && pairing != null && !registration.dropped
}

sealed interface TournamentEffect {
    data class Open(val url: String) : TournamentEffect
    data object Closed : TournamentEffect
}

/** Il proprio torneo, mentre si gioca: check-in, pagamento, lista, tavolo, risultato, classifica. */
class MyTournamentViewModel(private val c: AppContainer, private val id: Int) : ViewModel() {
    var state by mutableStateOf<Load<MyTournament>>(Load.Loading)
        private set
    var busy by mutableStateOf(false)
        private set
    var message by mutableStateOf<UiText?>(null)
        private set
    var messageIsError by mutableStateOf(false)
        private set
    var decks by mutableStateOf<List<SavedDeck>?>(null)
        private set

    /** La lista già consegnata per ogni segmento, per ripartire da lì quando la si cambia. */
    var currentDecks by mutableStateOf<Map<String, String>>(emptyMap())
        private set

    /** Il nome del mazzo già consegnato. */
    var currentName by mutableStateOf("")
        private set

    /** La lista consegnata che si sta guardando. */
    var shownDeck by mutableStateOf<SubmittedDeck?>(null)
        private set

    private val _effects = Channel<TournamentEffect>(Channel.BUFFERED)
    val effects = _effects.receiveAsFlow()

    init {
        // A torneo in corso i turni cambiano da soli: ogni mezzo minuto si riguarda.
        viewModelScope.launch {
            while (true) {
                delay(30_000)
                if ((state as? Load.Ready)?.value?.tournament?.status == "running") load(quiet = true)
            }
        }
    }

    fun load(quiet: Boolean = false) {
        viewModelScope.launch {
            if (!quiet && state !is Load.Ready) state = Load.Loading
            c.attempt {
                val t = c.api.tournament(id)
                val registration = c.api.myRegistration(id)
                    ?: throw ApiException(404, c.texts.translate("Iscrizione non trovata"))
                val round = c.attempt { c.api.myPairings(id) }.getOrNull()?.lastOrNull()
                // La classifica può essere nascosta dall'organizzatore: allora non c'è.
                val started = t.status == "running" || t.status == "completed"
                val standings = if (started) c.attempt { c.api.standings(id) }.getOrDefault(emptyList()) else emptyList()
                // Anche gli abbinamenti possono essere nascosti: allora c'è solo il proprio tavolo.
                val allRound = if (started) c.attempt { c.api.rounds(id) }.getOrNull()?.maxByOrNull { it.number } else null
                MyTournament(t, registration, round, standings, allRound)
            }.onSuccess { state = Load.Ready(it) }
                .onFailure { if (!quiet || state !is Load.Ready) state = Load.Failed(c.messageOf(it)) }
        }
    }

    fun checkIn() = act(R.string.mine_checked_in_now) { c.api.selfCheckIn(id) }

    fun pay(provider: String) = act {
        val payment = c.api.checkout(id, provider)
        if (payment.checkoutUrl.isNotBlank()) _effects.send(TournamentEffect.Open(payment.checkoutUrl))
    }

    fun drop() = act(R.string.mine_dropped_now) { c.api.drop(id) }

    fun cancel() = act {
        c.api.cancel(id)
        _effects.send(TournamentEffect.Closed)
    }

    fun report(pairing: Pairing, result: ResultIn) =
        act(if (pairing.isMultiplayer) R.string.result_sent_table else R.string.result_sent) {
            c.api.reportResult(id, pairing.id, result)
        }

    fun confirm(pairing: Pairing) = act(R.string.result_confirmed_now) { c.api.confirmResult(id, pairing.id) }

    fun reject(pairing: Pairing, note: String) = act(R.string.result_rejected_now) { c.api.rejectResult(id, pairing.id, note) }

    fun callJudge(pairing: Pairing) = act(R.string.judge_called) { c.api.callJudge(id, pairing.id) }

    fun cancelJudgeCall(pairing: Pairing) = act(R.string.judge_call_cancelled) { c.api.cancelJudgeCall(id, pairing.id) }

    /** Se il pagamento online non si fa più: il posto torna libero subito, non fra mezz'ora. */
    fun abandonPayment() = act {
        c.api.abandonPayment(id)
        _effects.send(TournamentEffect.Closed)
    }

    fun setPublisherId(value: String) = act(R.string.mine_updated) { c.api.setPublisherId(id, value.trim()) }

    fun setGameHandle(value: String) = act(R.string.mine_updated) { c.api.setGameHandle(id, value.trim()) }

    /**
     * In modifica si riparte dalla lista già consegnata. Se non si carica il foglio
     * non si apre: bianco, inviandolo si perderebbe quella di prima.
     */
    fun openDecks(t: Tournament, hasDeck: Boolean) = act {
        val sent = if (hasDeck) t.decklistFormats.associateWith { c.api.submittedDeck(id, it) } else emptyMap()
        val saved = c.api.decks().filter { it.game == t.game }
        currentDecks = sent.mapValues { it.value?.rawText.orEmpty() }
        currentName = sent.values.firstNotNullOfOrNull { it?.archetype }.orEmpty()
        decks = saved
    }

    suspend fun deckNames(game: String, format: String): List<String> =
        c.attempt { c.api.deckNames(game, format) }.getOrDefault(emptyList())

    fun closeDecks() {
        decks = null
    }

    fun viewDeck(format: String) = act {
        shownDeck = c.api.submittedDeck(id, format) ?: throw ApiException(404, c.texts.translate("Lista non trovata"))
    }

    fun closeDeckView() {
        shownDeck = null
    }

    fun sendDeck(body: DecklistIn) = act(R.string.deck_sent) {
        c.api.sendDecklist(id, body)
        decks = null
    }

    private fun act(done: Int? = null, block: suspend () -> Unit) {
        if (busy) return
        busy = true
        message = null
        viewModelScope.launch {
            c.attempt { block() }
                .onSuccess { done?.let { message = UiText.Res(it); messageIsError = false } }
                .onFailure { message = UiText.Raw(c.messageOf(it)); messageIsError = true }
            busy = false
            load(quiet = true)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MyTournamentScreen(id: Int, onBack: () -> Unit, onOpenEvent: () -> Unit, onResults: () -> Unit) {
    val vm = appViewModel(key = "torneo-$id") { MyTournamentViewModel(it, id) }
    val context = LocalContext.current
    LaunchedEffect(vm) {
        vm.effects.collect {
            when (it) {
                is TournamentEffect.Open -> context.openInTab(it.url)
                TournamentEffect.Closed -> onBack()
            }
        }
    }
    LifecycleResumeEffect(vm) {
        vm.load(quiet = true)
        onPauseOrDispose { }
    }
    Scaffold(
        topBar = {
            PlateBar(
                stringResource(R.string.mine_tournament_title),
                onBack,
                plain = true,
                actions = {
                    IconButton(onClick = { vm.load() }) { Icon(Icons.Filled.Refresh, stringResource(R.string.refresh)) }
                },
            )
        },
    ) { padding ->
        when (val state = vm.state) {
            Load.Loading -> LoadingBox(Modifier.padding(padding))
            is Load.Failed -> ErrorBox(state.message, onRetry = { vm.load() }, modifier = Modifier.padding(padding))
            is Load.Ready -> Body(state.value, vm, Modifier.padding(padding), onOpenEvent, onResults)
        }
    }
    val ready = (vm.state as? Load.Ready)?.value
    val decks = vm.decks
    if (ready != null && decks != null) {
        DeckSheet(
            ready.tournament, decks, vm.currentDecks, vm.currentName, vm.busy,
            namesOf = vm::deckNames, onDismiss = vm::closeDecks, onSend = vm::sendDeck,
        )
    }
    vm.shownDeck?.let { deck ->
        AlertDialog(
            onDismissRequest = vm::closeDeckView,
            title = { Text(stringResource(R.string.deck_view_title) + if (deck.format.isNotBlank()) " · ${deck.format}" else "") },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(stringResource(R.string.deck_counts, deck.mainCount, deck.sideCount), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    if (deck.validationErrors.isNotBlank()) Text(deck.validationErrors, color = MaterialTheme.colorScheme.error)
                    DeckView(deck.rawText)
                }
            },
            confirmButton = { TextButton(onClick = vm::closeDeckView) { Text(stringResource(R.string.close)) } },
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Body(data: MyTournament, vm: MyTournamentViewModel, modifier: Modifier, onOpenEvent: () -> Unit, onResults: () -> Unit) {
    val t = data.tournament
    val r = data.registration
    val active = t.status == "published" || t.status == "running"
    val acting by LocalContainer.current.session.acting.collectAsStateWithLifecycle()
    Column(modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 16.dp)) {
        val links = @Composable {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                SoftButton(onClick = onOpenEvent) { Text(stringResource(R.string.mine_open_event)) }
                if (t.status == "running" || t.status == "completed") {
                    SoftButton(onClick = onResults) { Text(stringResource(R.string.results_open)) }
                }
            }
        }
        if (data.live) {
            LiveHead(data)
        } else {
            Plate(t.name, eyebrow = kindText(t)) {
                Text(Formats.date(t.startsOn) + t.startTime?.let { " · ${it.take(5)}" }.orEmpty(), style = MaterialTheme.typography.titleMedium)
                val where = if (t.isOnline) stringResource(R.string.event_online) else t.place
                if (where.isNotBlank()) Text(where, style = MaterialTheme.typography.bodyLarge)
                FlowRow(
                    Modifier.padding(vertical = 4.dp),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) { StatusBadges(t, r) }
                links()
            }
        }

        acting?.let { Text(stringResource(R.string.acting_banner, it.name), color = Brand.Accent, modifier = Modifier.padding(top = 12.dp)) }
        vm.message?.let {
            Text(
                it.asString(),
                color = if (vm.messageIsError) MaterialTheme.colorScheme.error else Brand.Green,
                modifier = Modifier.padding(vertical = 8.dp),
            )
        }

        val round = data.round
        val pairing = data.pairing
        if (round != null && pairing != null && !r.dropped) {
            if (!data.live) SectionTitle(stringResource(R.string.round_title, round.number))
            PairingPanel(t, round, pairing, r, vm)
        }
        if (data.live) Box(Modifier.padding(top = 12.dp)) { links() }
        data.allRound?.takeIf { it.pairings.size > 1 }?.let { all ->
            if (t.status == "running") {
                tablesLeftText(all)?.let {
                    Text(it, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 12.dp))
                }
            }
            AllPairings(all, r.id)
        }

        SectionTitle(stringResource(R.string.mine_registration))
        Panel {
            Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                PaymentRow(t, r, vm)
                CheckInRow(t, r, vm, active)
                DeckRow(t, r, vm)
                if (data.official) {
                    EditableLine(
                        label = stringResource(if (t.game == "mtg") R.string.register_wizards else R.string.register_player_id),
                        value = r.wizardsAccount,
                        missing = stringResource(R.string.mine_publisher_missing),
                        busy = vm.busy,
                        onSave = vm::setPublisherId,
                    )
                }
                if (t.isOnline && t.status != "completed") {
                    EditableLine(
                        label = stringResource(R.string.register_handle),
                        value = r.gameHandle,
                        missing = null,
                        busy = vm.busy,
                        onSave = vm::setGameHandle,
                    )
                }
                r.fixedTable?.let { Line(stringResource(R.string.mine_seat), stringResource(R.string.mine_fixed_table, it)) }
                r.teamName?.let { Line(stringResource(R.string.mine_team), it) }
                val link = r.onlineLink.ifBlank { t.onlineLink }
                if (link.isNotBlank()) {
                    val context = LocalContext.current
                    SoftButton(onClick = { context.openExternal(link) }) { Text(stringResource(R.string.mine_online_link)) }
                }
            }
        }

        if (data.standings.isNotEmpty()) {
            SectionTitle(stringResource(R.string.standings_title))
            Standings(data.standings, r.id)
        }

        if (active && !r.dropped) Leave(t, vm)
        Spacer(Modifier.height(24.dp))
    }
}

/** La testa mentre si gioca: bassa, perché il tavolo resti in vista. Il primo turno non c'è ancora una classifica. */
@Composable
private fun LiveHead(data: MyTournament) {
    val round = data.round ?: return
    val table = data.pairing ?: return
    Row(Modifier.fillMaxWidth().padding(bottom = 12.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(data.tournament.name, style = MaterialTheme.typography.titleLarge)
            data.standings.takeIf { round.number > 1 }?.firstOrNull { it.registrationId == data.registration.id }?.let {
                Text(
                    pluralStringResource(R.plurals.standings_me, it.points, it.position, it.points, it.record),
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        Column(horizontalAlignment = Alignment.End) {
            Text(stringResource(R.string.round_title, round.number), style = MaterialTheme.typography.titleMedium)
            if (round.endsAt != null) Countdown(round, table)
            if (round.endsAt != null && table.isOpen && table.extraSeconds > 0) {
                Text(stringResource(R.string.manage_extra, table.extraSeconds / 60), color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

@Composable
private fun PairingPanel(t: Tournament, round: Round, p: Pairing, r: Registration, vm: MyTournamentViewModel) {
    val seat = p.seatOf(r.id)
    val isA = seat == 1
    val table = p.isMultiplayer
    val opponent = p.seated.firstOrNull { it.registrationId != r.id }
    val reporter = p.reportReporterRegistrationId
    // Il punteggio è dal lato A e B del tavolo: lo si gira dal proprio. In tre o in quattro si dice chi ha vinto.
    val myScore = (p.savedResult ?: p.reportedResult)
        ?.let { resultText(p, if (isA || table) it else ResultIn(it.matchWinsB, it.matchWinsA), seat) }.orEmpty()
    var choosing by remember { mutableStateOf(false) }
    var rejecting by remember { mutableStateOf(false) }

    Panel(color = Brand.AccentDim) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(
                stringResource(R.string.round_table, p.tableNumber),
                style = MaterialTheme.typography.headlineSmall,
                color = Brand.Accent,
            )
            if (table) {
                p.seated.forEachIndexed { index, s -> SeatLine(index + 1, s, mine = index + 1 == seat, lost = index + 1 in p.lostSeats) }
            } else {
                Text(
                    stringResource(R.string.round_vs, opponent?.name ?: stringResource(R.string.round_bye)),
                    style = MaterialTheme.typography.titleMedium,
                )
                opponent?.let { Handle(it.handle) }
            }
            when {
                opponent == null -> Badge(stringResource(R.string.round_bye), Tone.Ok)
                p.result.isNotBlank() ->
                    Badge(stringResource(R.string.result_confirmed, myScore), Tone.Ok)
                seat in p.lostSeats -> Text(stringResource(R.string.round_out), style = MaterialTheme.typography.bodyLarge)
                p.reportStatus == "conflict" -> Badge(stringResource(R.string.result_conflict), Tone.Warn)
                reporter != null && reporter != r.id && p.reportStatus == "pending" -> Column {
                    Text(
                        if (table) stringResource(R.string.result_player_sent, p.reportReporterName, myScore)
                        else stringResource(R.string.result_opponent_sent, myScore),
                        style = MaterialTheme.typography.bodyLarge,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 8.dp)) {
                        MainButton(onClick = { vm.confirm(p) }, enabled = !vm.busy) { Text(stringResource(R.string.result_confirm)) }
                        SoftButton(onClick = { rejecting = true }, enabled = !vm.busy) { Text(stringResource(R.string.result_reject)) }
                    }
                }
                reporter == r.id && p.reportStatus == "pending" ->
                    Badge(stringResource(if (table) R.string.result_waiting_table else R.string.result_waiting, myScore), Tone.Warn)
                t.status == "running" ->
                    MainButton(onClick = { choosing = true }, enabled = !vm.busy, modifier = Modifier.fillMaxWidth()) {
                        Text(stringResource(R.string.result_send))
                    }
            }
            // La chiamata resta finché chi arbitra non la toglie dalla Regia; la annulla solo chi l'ha fatta.
            if (t.status == "running" && opponent != null && p.result.isBlank()) {
                if (p.tableStatus == "attention") {
                    Badge(stringResource(R.string.judge_called), Tone.Warn)
                    if (p.judgeCalledByMe) {
                        SoftButton(onClick = { vm.cancelJudgeCall(p) }, enabled = !vm.busy) { Text(stringResource(R.string.judge_call_cancel)) }
                    }
                } else {
                    SoftButton(onClick = { vm.callJudge(p) }, enabled = !vm.busy) { Text(stringResource(R.string.judge_call)) }
                }
            }
        }
    }

    if (choosing) {
        // Il punteggio si sceglie dal proprio lato; il server lo vuole dal lato A e B del tavolo.
        val results = if (table) (p.seatsInPlay + 0).map { ResultIn(winnerSeat = it) }.map { it to resultText(p, it, seat) }
        else Scores.forMatch(t.bestOf, playoff = round.phase != "swiss", intentionalDraws = t.allowIntentionalDraws)
            .map { (mine, theirs) -> (if (isA) ResultIn(mine, theirs) else ResultIn(theirs, mine)) to scoreLabel(mine to theirs) }
        ResultDialog(
            if (table) stringResource(R.string.result_who) else stringResource(R.string.round_vs, opponent?.name.orEmpty()),
            results,
            stringResource(if (table) R.string.result_final_table else R.string.result_final),
            onDismiss = { choosing = false },
        ) {
            choosing = false
            vm.report(p, it)
        }
    }
    if (rejecting) {
        RejectDialog(onDismiss = { rejecting = false }) { note ->
            rejecting = false
            vm.reject(p, note)
        }
    }
}

/** Un posto al tavolo da tre o da quattro: chi guarda si riconosce, degli altri si copia il nome in gioco. */
@Composable
private fun SeatLine(number: Int, seat: Seat, mine: Boolean, lost: Boolean) {
    Column {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(
                "$number. " + if (mine) stringResource(R.string.seat_you, seat.name) else seat.name,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = if (mine) FontWeight.Bold else FontWeight.Normal,
                modifier = Modifier.weight(1f, fill = false),
            )
            if (lost) Badge(stringResource(R.string.seat_lost), Tone.Danger)
        }
        if (!mine) Handle(seat.handle)
    }
}

/** Il nome in gioco, da copiare: online l'avversario si cerca con quello. */
@Composable
private fun Handle(handle: String) {
    if (handle.isBlank()) return
    val clipboard = LocalClipboardManager.current
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(handle, color = MaterialTheme.colorScheme.onSurfaceVariant)
        TextButton(onClick = { clipboard.setText(AnnotatedString(handle)) }) { Text(stringResource(R.string.copy)) }
    }
}

@Composable
private fun ResultDialog(
    heading: String,
    results: List<Pair<ResultIn, String>>,
    note: String,
    onDismiss: () -> Unit,
    onPick: (ResultIn) -> Unit,
) {
    var picked by remember { mutableStateOf<ResultIn?>(null) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.result_send)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text(heading, modifier = Modifier.padding(bottom = 8.dp))
                results.forEach { (result, label) ->
                    Choice(label, selected = picked == result) { picked = result }
                }
                Text(
                    note,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 8.dp),
                )
            }
        },
        confirmButton = {
            TextButton(onClick = { picked?.let(onPick) }, enabled = picked != null) { Text(stringResource(R.string.send)) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.cancel)) } },
    )
}

@Composable
private fun scoreLabel(score: Pair<Int, Int>): String {
    val text = "${score.first} – ${score.second}"
    return stringResource(
        when {
            score.first > score.second -> R.string.score_won
            score.first < score.second -> R.string.score_lost
            else -> R.string.score_draw
        },
        text,
    )
}

@Composable
private fun RejectDialog(onDismiss: () -> Unit, onSend: (String) -> Unit) {
    var note by rememberSaveable { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.result_reject)) },
        text = {
            Column {
                Text(stringResource(R.string.result_reject_text), modifier = Modifier.padding(bottom = 8.dp))
                OutlinedTextField(note, { note = it.take(500) }, label = { Text(stringResource(R.string.result_reject_note)) })
            }
        },
        confirmButton = { TextButton(onClick = { onSend(note.trim()) }) { Text(stringResource(R.string.send)) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.cancel)) } },
    )
}

@Composable
private fun Line(label: String, value: String) {
    Row {
        Text(label, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.width(96.dp))
        Text(value)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PaymentRow(t: Tournament, r: Registration, vm: MyTournamentViewModel) {
    if (r.entryOption.isNotEmpty()) Line(stringResource(R.string.ticket_kind), r.entryOption)
    if (r.amountDueCents <= 0) {
        Line(stringResource(R.string.mine_fee), stringResource(R.string.event_free))
        return
    }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.mine_fee), color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.width(96.dp))
            Text(Formats.money(r.amountDueCents, t.currency))
            Spacer(Modifier.width(8.dp))
            if (r.isPaid) Badge(stringResource(R.string.mine_paid), Tone.Ok) else Badge(stringResource(R.string.mine_to_pay), Tone.Warn)
        }
        if (!r.isPaid && t.status != "completed") {
            r.paymentDueBy?.let { Formats.time(it) }?.takeIf { it.isNotEmpty() }?.let {
                Text(stringResource(R.string.mine_pay_by, it), color = Brand.Warn)
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (t.payStripe) MainButton(onClick = { vm.pay("stripe") }, enabled = !vm.busy) { Text(stringResource(R.string.mine_pay_stripe)) }
                if (t.payPaypal) MainButton(onClick = { vm.pay("paypal") }, enabled = !vm.busy) { Text(stringResource(R.string.mine_pay_paypal)) }
            }
            if (t.payAtEvent && r.paymentDueBy == null) {
                Text(stringResource(R.string.mine_pay_at_event), color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            // Chi ha scelto di pagare online e ci ripensa: il posto si libera subito.
            if (r.paymentDueBy != null && t.status == "published") {
                var asking by remember { mutableStateOf(false) }
                TextButton(onClick = { asking = true }, enabled = !vm.busy) {
                    Text(stringResource(R.string.mine_abandon_payment), color = MaterialTheme.colorScheme.error)
                }
                if (asking) {
                    AlertDialog(
                        onDismissRequest = { asking = false },
                        title = { Text(stringResource(R.string.mine_abandon_payment)) },
                        text = { Text(stringResource(R.string.mine_abandon_payment_text, t.name)) },
                        confirmButton = {
                            TextButton(onClick = {
                                asking = false
                                vm.abandonPayment()
                            }) { Text(stringResource(R.string.confirm), color = MaterialTheme.colorScheme.error) }
                        },
                        dismissButton = { TextButton(onClick = { asking = false }) { Text(stringResource(R.string.cancel)) } },
                    )
                }
            }
        }
    }
}

/** Un dato che il giocatore corregge da sé: l'ID presso l'editore o il nome in gioco. */
@Composable
private fun EditableLine(label: String, value: String, missing: String?, busy: Boolean, onSave: (String) -> Unit) {
    var editing by remember { mutableStateOf(false) }
    Column {
        Text(label, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.weight(1f)) {
                when {
                    value.isNotBlank() -> Text(value)
                    missing != null -> Badge(missing, Tone.Warn)
                    else -> Text("—", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            TextButton(onClick = { editing = true }, enabled = !busy) {
                Text(stringResource(if (value.isBlank()) R.string.mine_add else R.string.mine_change))
            }
        }
    }
    if (editing) {
        var text by rememberSaveable { mutableStateOf(value) }
        AlertDialog(
            onDismissRequest = { editing = false },
            title = { Text(label) },
            text = { OutlinedTextField(text, { text = it.take(120) }, singleLine = true, label = { Text(label) }) },
            confirmButton = {
                TextButton(
                    onClick = {
                        editing = false
                        if (text.trim() != value) onSave(text)
                    },
                ) { Text(stringResource(R.string.save)) }
            },
            dismissButton = { TextButton(onClick = { editing = false }) { Text(stringResource(R.string.cancel)) } },
        )
    }
}

/** Tutti i tavoli del turno, non solo il proprio. */
@Composable
private fun AllPairings(round: Round, myRegistrationId: Int) {
    var open by rememberSaveable { mutableStateOf(false) }
    TextButton(onClick = { open = !open }) {
        Text(stringResource(if (open) R.string.mine_all_pairings_hide else R.string.mine_all_pairings, round.number))
    }
    if (!open) return
    Panel {
        Column {
            round.pairings.sortedBy { it.tableNumber }.forEachIndexed { index, p ->
                if (index > 0) HorizontalDivider(color = Brand.Line)
                val mine = p.seatOf(myRegistrationId) != 0
                Row(
                    Modifier.fillMaxWidth()
                        .then(if (mine) Modifier.background(Brand.AccentDim, RoundedCornerShape(8.dp)) else Modifier)
                        .padding(vertical = 8.dp, horizontal = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("${p.tableNumber}", Modifier.width(32.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Column(Modifier.weight(1f)) {
                        SeatNames(p, mine = myRegistrationId)
                    }
                    // In tre o in quattro chi ha vinto è già in evidenza fra i nomi.
                    val saved = p.savedResult?.takeIf { p.seated.size > 1 && (!p.isMultiplayer || it.winnerSeat == 0) }
                    Text(saved?.let { resultText(p, it) }.orEmpty(), fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}

@Composable
private fun CheckInRow(t: Tournament, r: Registration, vm: MyTournamentViewModel, active: Boolean) {
    when {
        r.checkedIn -> Row(verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.mine_check_in), color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.width(96.dp))
            Badge(stringResource(R.string.mine_checked_in), Tone.Ok)
        }
        t.selfCheckInEnabled && active && !r.dropped && !r.waitlisted ->
            MainButton(onClick = vm::checkIn, enabled = !vm.busy, modifier = Modifier.fillMaxWidth()) {
                Text(stringResource(R.string.mine_do_check_in))
            }
        t.checkInRequired && active -> Line(stringResource(R.string.mine_check_in), stringResource(R.string.mine_check_in_desk))
    }
}

@Composable
private fun DeckRow(t: Tournament, r: Registration, vm: MyTournamentViewModel) {
    val (label, tone) = when (r.decklistStatus) {
        "valid" -> R.string.deck_valid to Tone.Ok
        "invalid" -> R.string.deck_invalid to Tone.Danger
        "submitted" -> R.string.deck_submitted to Tone.Neutral
        else -> R.string.deck_missing to if (t.decklistRequired) Tone.Warn else Tone.Neutral
    }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.mine_deck), color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.width(96.dp))
            Badge(stringResource(label), tone)
        }
        val hasDeck = r.decklistStatus != "missing"
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            // Le liste si chiudono quando il torneo parte (o prima, se l'organizzatore lo decide).
            if (t.status == "published" && !t.decklistLocked && !r.dropped) {
                SoftButton(onClick = { vm.openDecks(t, hasDeck) }, enabled = !vm.busy) {
                    Text(stringResource(if (hasDeck) R.string.deck_change else R.string.deck_send))
                }
            }
            // Negli eventi misti c'è una lista per formato: si guarda una per una.
            if (hasDeck) {
                t.decklistFormats.forEach { format ->
                    TextButton(onClick = { vm.viewDeck(format) }, enabled = !vm.busy) {
                        Text(stringResource(R.string.deck_view) + if (format.isNotBlank()) " · $format" else "")
                    }
                }
            }
        }
    }
}

@Composable
private fun Standings(rows: List<Standing>, myRegistrationId: Int) {
    val me = rows.firstOrNull { it.registrationId == myRegistrationId }
    if (me != null) {
        Text(
            pluralStringResource(R.plurals.standings_me, me.points, me.position, me.points, me.record),
            style = MaterialTheme.typography.titleMedium,
            color = Brand.Accent,
            modifier = Modifier.padding(bottom = 8.dp),
        )
    }
    Panel {
        Column {
            rows.forEachIndexed { index, s ->
                if (index > 0) HorizontalDivider(color = Brand.Line)
                val mine = s.registrationId == myRegistrationId
                Row(
                    Modifier.fillMaxWidth()
                        .then(if (mine) Modifier.background(Brand.AccentDim, RoundedCornerShape(8.dp)) else Modifier)
                        .padding(vertical = 8.dp, horizontal = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("${s.position}", modifier = Modifier.width(32.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(
                        s.name + if (s.dropped) " · " + stringResource(R.string.mine_dropped).lowercase() else "",
                        modifier = Modifier.weight(1f).padding(end = 10.dp),
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        fontWeight = if (mine) FontWeight.Bold else null,
                    )
                    Text("${s.points}", modifier = Modifier.width(40.dp), fontWeight = FontWeight.Bold)
                    Text(s.record, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
}

/** Ritirarsi (si resta in classifica) o annullare l'iscrizione prima che il torneo parta. */
@Composable
private fun Leave(t: Tournament, vm: MyTournamentViewModel) {
    var asking by remember { mutableStateOf<String?>(null) }
    Column(Modifier.padding(top = 24.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SoftButton(onClick = { asking = "drop" }, enabled = !vm.busy, modifier = Modifier.fillMaxWidth()) {
            Text(stringResource(R.string.mine_drop), color = MaterialTheme.colorScheme.error)
        }
        if (t.status == "published") {
            TextButton(onClick = { asking = "cancel" }, enabled = !vm.busy, modifier = Modifier.fillMaxWidth()) {
                Text(stringResource(R.string.mine_cancel), color = MaterialTheme.colorScheme.error)
            }
        }
    }
    asking?.let { what ->
        val drop = what == "drop"
        AlertDialog(
            onDismissRequest = { asking = null },
            title = { Text(stringResource(if (drop) R.string.mine_drop else R.string.mine_cancel)) },
            text = { Text(stringResource(if (drop) R.string.mine_drop_text else R.string.mine_cancel_text, t.name)) },
            confirmButton = {
                TextButton(onClick = {
                    asking = null
                    if (drop) vm.drop() else vm.cancel()
                }) { Text(stringResource(R.string.confirm), color = MaterialTheme.colorScheme.error) }
            },
            dismissButton = { TextButton(onClick = { asking = null }) { Text(stringResource(R.string.cancel)) } },
        )
    }
}

/** La lista per il torneo: una di quelle salvate nel profilo, o incollata. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DeckSheet(
    t: Tournament,
    decks: List<SavedDeck>,
    current: Map<String, String>,
    currentName: String,
    busy: Boolean,
    namesOf: suspend (String, String) -> List<String>,
    onDismiss: () -> Unit,
    onSend: (DecklistIn) -> Unit,
) {
    var picked by remember { mutableStateOf<SavedDeck?>(null) }
    var format by rememberSaveable { mutableStateOf(t.decklistFormats.firstOrNull().orEmpty()) }
    var pasted by rememberSaveable { mutableStateOf(current[format].orEmpty()) }
    var name by rememberSaveable { mutableStateOf(currentName) }
    var names by remember { mutableStateOf<List<String>>(emptyList()) }
    LaunchedEffect(format) { names = namesOf(t.game, format.ifBlank { t.format }) }
    val pickFile = rememberTextFilePicker {
        pasted = it
        picked = null
    }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(
            Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).imePadding()
                .padding(horizontal = 24.dp).padding(bottom = 32.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text(stringResource(R.string.deck_title), style = MaterialTheme.typography.titleLarge)
            // Negli eventi misti ogni formato ha la sua lista.
            if (t.decklistFormats.size > 1) {
                Text(stringResource(R.string.deck_format), style = MaterialTheme.typography.labelLarge)
                t.decklistFormats.forEach { f ->
                    Choice(f.ifBlank { stringResource(R.string.deck_main_format) }, selected = format == f) {
                        // Cambiando segmento si riparte dalla sua lista, se c'è.
                        if (picked == null && pasted == current[format].orEmpty()) pasted = current[f].orEmpty()
                        format = f
                    }
                }
            }
            if (decks.isNotEmpty()) {
                Text(stringResource(R.string.deck_saved), style = MaterialTheme.typography.labelLarge)
                decks.forEach { deck ->
                    Choice("${deck.name} · ${deck.mainCount}+${deck.sideCount}", selected = picked?.id == deck.id) {
                        picked = deck
                        pasted = ""
                        name = deck.archetype
                    }
                }
            } else {
                Text(stringResource(R.string.deck_none_saved), color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            OutlinedTextField(
                pasted,
                {
                    pasted = it
                    if (it.isNotBlank()) picked = null
                },
                label = { Text(stringResource(R.string.deck_paste)) },
                minLines = 5,
                modifier = Modifier.fillMaxWidth(),
            )
            TextButton(onClick = pickFile) { Text(stringResource(R.string.deck_import_file)) }
            DeckNameField(name, names, { name = it })
            val deck = picked
            val ready = name.isNotBlank() && (deck != null || pasted.trim().length >= 5)
            SubmitButton(stringResource(R.string.send), busy, enabled = ready) {
                onSend(DecklistIn(deck?.rawText ?: pasted.trim(), name.trim(), format))
            }
        }
    }
}
