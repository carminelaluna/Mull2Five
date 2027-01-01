package it.mull2five.app.ui.manage

import androidx.annotation.StringRes
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import it.mull2five.app.R
import it.mull2five.app.data.Formats
import it.mull2five.app.data.Pairing
import it.mull2five.app.data.Round
import it.mull2five.app.data.StartCheck
import it.mull2five.app.data.TableFilter
import it.mull2five.app.data.TableState
import it.mull2five.app.data.bracketMatches
import it.mull2five.app.data.callsJudge
import it.mull2five.app.data.filtered
import it.mull2five.app.data.isOpen
import it.mull2five.app.data.state
import it.mull2five.app.data.tablesLeft
import it.mull2five.app.ui.Badge
import it.mull2five.app.ui.ChoiceChip
import it.mull2five.app.ui.ErrorBox
import it.mull2five.app.ui.Load
import it.mull2five.app.ui.LoadingBox
import it.mull2five.app.ui.Notice
import it.mull2five.app.ui.Panel
import it.mull2five.app.ui.SeatNames
import it.mull2five.app.ui.SoftButton
import it.mull2five.app.ui.SubScreen
import it.mull2five.app.ui.Tone
import it.mull2five.app.ui.appViewModel
import it.mull2five.app.ui.login.SubmitButton
import it.mull2five.app.ui.resultText
import it.mull2five.app.ui.theme.Brand
import kotlinx.coroutines.delay

/** Ogni quanto si riguardano tavoli e timer, con la schermata aperta. */
internal const val POLL_MS = 10_000L

/**
 * Gestire un torneo: turni, tavoli, classifica, iscritti e staff. Crearlo no: quello è del sito.
 * Con [table] si apre da solo quel tavolo dell'ultimo turno: chi è stato chiamato ci va diretto.
 */
@Composable
fun ManageScreen(id: Int, table: Int, onBack: () -> Unit) {
    val vm = appViewModel(key = "gestione-$id") { ManageViewModel(it, id) }
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(vm, owner) {
        owner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            vm.load()
            while (true) {
                delay(POLL_MS)
                vm.poll()
            }
        }
    }
    val ready = (vm.state as? Load.Ready)?.value
    var openTable by rememberSaveable { mutableStateOf<Int?>(null) }
    var wanted by rememberSaveable { mutableStateOf(table > 0) }
    LaunchedEffect(ready != null) {
        if (ready == null || !wanted) return@LaunchedEffect
        wanted = false
        openTable = ready.lastRound?.pairings?.firstOrNull { it.tableNumber == table }?.id
    }
    SubScreen(
        title = ready?.tournament?.name ?: stringResource(R.string.manage_title),
        onBack = onBack,
        actions = { IconButton(onClick = vm::load) { Icon(Icons.Filled.Refresh, stringResource(R.string.refresh)) } },
    ) { padding ->
        when (val state = vm.state) {
            Load.Loading -> LoadingBox(Modifier.padding(padding))
            is Load.Failed -> ErrorBox(state.message, onRetry = vm::load, modifier = Modifier.padding(padding))
            is Load.Ready -> Column(Modifier.padding(padding).fillMaxSize()) {
                Tabs(state.value, vm)
                when (vm.tab) {
                    ManageTab.TABLES -> TablesTab(state.value, vm, onTable = { vm.clearMessage(); openTable = it })
                    ManageTab.STANDINGS -> StandingsTab(vm)
                    ManageTab.PLAYERS -> PlayersTab(state.value.tournament, vm)
                    ManageTab.STAFF -> StaffTab(state.value, vm)
                }
            }
        }
    }
    val round = ready?.rounds?.firstOrNull { r -> r.pairings.any { it.id == openTable } }
    val pairing = round?.pairings?.firstOrNull { it.id == openTable }
    if (ready != null && round != null && pairing != null) {
        TableSheet(ready, round, pairing, vm, onDismiss = { openTable = null; vm.clearMessage() })
    }
    vm.askStart?.let { check ->
        ConfirmDialog(
            stringResource(R.string.manage_start),
            startText(check),
            stringResource(R.string.manage_start),
            onDismiss = vm::dismissStart,
            onConfirm = vm::start,
        )
    }
    if (vm.askExtraRound) {
        ConfirmDialog(
            stringResource(R.string.manage_extra_round),
            stringResource(R.string.manage_extra_round_text),
            stringResource(R.string.manage_extra_round_yes),
            onDismiss = vm::dismissExtraRound,
            onConfirm = { vm.createRound(force = true) },
        )
    }
}

@Composable
private fun Tabs(data: Managed, vm: ManageViewModel) {
    val tabs = buildList {
        add(ManageTab.TABLES to R.string.manage_tab_tables)
        add(ManageTab.STANDINGS to R.string.standings_title)
        if (data.role.isOrganizer) add(ManageTab.PLAYERS to R.string.manage_tab_players)
        add(ManageTab.STAFF to R.string.manage_tab_staff)
    }
    TabRow(
        selectedTabIndex = tabs.indexOfFirst { it.first == vm.tab }.coerceAtLeast(0),
        containerColor = MaterialTheme.colorScheme.background,
    ) {
        tabs.forEach { (tab, label) ->
            Tab(
                selected = vm.tab == tab,
                onClick = { vm.select(tab) },
                text = { Text(stringResource(label), maxLines = 1, overflow = TextOverflow.Ellipsis) },
                unselectedContentColor = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@StringRes
internal fun roleLabel(role: String): Int = when (role) {
    "organizer" -> R.string.manage_role_organizer
    "head_judge" -> R.string.manage_role_head_judge
    "scorekeeper" -> R.string.manage_role_scorekeeper
    else -> R.string.manage_role_judge
}

/** "Turno 4"; nel tabellone conta a che punto si è (console.js, roundName). */
@Composable
internal fun roundName(round: Round): String = when (val matches = round.bracketMatches) {
    0 -> stringResource(R.string.round_title, round.number)
    1 -> stringResource(R.string.manage_final)
    2 -> stringResource(R.string.manage_semifinals)
    4 -> stringResource(R.string.manage_quarterfinals)
    8 -> stringResource(R.string.manage_round_of_16)
    else -> stringResource(R.string.event_top_cut, matches * 2)
}

/** "Genera il turno 4", "Genera le semifinali" (console.js, renderLifecycle). */
@Composable
private fun nextRoundLabel(data: Managed): String = when (data.nextBracketMatches) {
    1 -> stringResource(R.string.manage_next_final)
    2 -> stringResource(R.string.manage_next_semifinals)
    4 -> stringResource(R.string.manage_next_quarterfinals)
    8 -> stringResource(R.string.manage_next_round_of_16)
    else -> stringResource(R.string.manage_next_round, data.rounds.size + 1)
}

/** Chi resterebbe fuori e perché (start-check.js). In meno di due non si parte, e lo dice il server. */
@Composable
private fun startText(check: StartCheck): String {
    val text = stringResource(R.string.manage_start_text)
    if (check.leftOut.isEmpty() || check.playing < 2) return text
    val who = check.leftOut.map { (reason, names) ->
        val list = names.joinToString(", ")
        when (reason) {
            "non ha pagato" -> stringResource(R.string.manage_left_out_unpaid, list)
            "non ha fatto il check-in" -> stringResource(R.string.manage_left_out_check_in, list)
            "senza lista valida" -> stringResource(R.string.manage_left_out_deck, list)
            else -> "$reason: $list"
        }
    }
    return listOf(stringResource(R.string.manage_left_out, check.playing), who.joinToString("\n"), text).joinToString("\n\n")
}

/** "Partite ancora in gioco: 3 su 8"; `null` se nel turno non si gioca. */
@Composable
internal fun tablesLeftText(round: Round): String? {
    val (left, total) = round.tablesLeft
    return when {
        total == 0 -> null
        left == 0 -> stringResource(R.string.round_all_done)
        else -> stringResource(R.string.round_tables_left, left, total)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun TablesTab(data: Managed, vm: ManageViewModel, onTable: (Int) -> Unit) {
    var query by rememberSaveable { mutableStateOf("") }
    var filter by rememberSaveable { mutableStateOf(TableFilter.ALL) }
    // Senza scelta si guarda l'ultimo turno, anche quando ne arriva uno nuovo.
    var chosen by rememberSaveable { mutableStateOf<Int?>(null) }
    val round = data.rounds.firstOrNull { it.id == chosen } ?: data.lastRound
    val outdated = data.outdatedRound?.takeIf { it.id !in vm.leftAsIs }
    // Il turno da rifare si ricorda per id: se intanto ne nasce un altro, la conferma non vale per quello.
    var redoing by remember { mutableStateOf<Int?>(null) }
    val list = rememberLazyListState()
    // Chi ha corretto un tavolo in fondo all'elenco non vedrebbe l'avviso, che sta sopra.
    LaunchedEffect(outdated?.id) { if (outdated != null) list.animateScrollToItem(0) }
    LazyColumn(
        state = list,
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
        modifier = Modifier.fillMaxSize(),
    ) {
        item { StatusPanel(data, vm) }
        if (vm.message != null) item { Notice(vm.message, vm.messageIsError) }
        if (outdated != null) item { OutdatedRound(data, outdated, vm, onRedo = { redoing = outdated.id }) }
        item {
            TournamentActions(data, vm, redo = data.redoable?.takeIf { it != outdated }, onRedo = { redoing = it.id })
        }
        if (round == null) {
            item { Hint(stringResource(R.string.manage_no_rounds)) }
        } else {
            item {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (data.rounds.size > 1) {
                        val names = data.rounds.map { "${it.id}" to roundName(it) }
                        ChoiceChip(roundName(round), names, "${round.id}", onSelect = {
                            chosen = it.toInt().takeIf { picked -> picked != data.lastRound?.id }
                        })
                    }
                    val filters = listOf(
                        TableFilter.ALL to R.string.manage_filter_all,
                        TableFilter.OPEN to R.string.manage_filter_open,
                        TableFilter.TO_CONFIRM to R.string.manage_filter_confirm,
                        TableFilter.MINE to R.string.manage_filter_mine,
                    ).map { (value, label) -> value.name to stringResource(label) }
                    ChoiceChip(stringResource(R.string.manage_filter_all), filters, filter.name, onSelect = {
                        filter = TableFilter.valueOf(it)
                    })
                }
            }
            item {
                OutlinedTextField(
                    query,
                    { query = it },
                    label = { Text(stringResource(R.string.manage_search_table)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            tables(round.pairings.filtered(filter, query, vm.userId), onTable)
        }
    }
    data.redoable?.takeIf { it.id == redoing }?.let {
        RedoDialog(it, onDismiss = { redoing = null }) {
            redoing = null
            chosen = null   // si guarda il turno rifatto, anche se se ne stava guardando un altro
            vm.redoRound(it)
        }
    }
}

private fun LazyListScope.tables(pairings: List<Pairing>, onTable: (Int) -> Unit) {
    if (pairings.isEmpty()) item { Hint(stringResource(R.string.manage_no_tables)) }
    items(pairings, key = { it.id }) { TableRow(it, onClick = { onTable(it.id) }) }
}

@Composable
private fun Hint(text: String) {
    Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(vertical = 16.dp))
}

@Composable
internal fun TableRow(p: Pairing, onClick: () -> Unit) {
    val state = p.state
    val urgent = p.callsJudge
    Surface(
        color = if (urgent) Brand.Danger.copy(alpha = 0.12f) else Brand.Panel,
        shape = RoundedCornerShape(16.dp),
        modifier = Modifier.fillMaxWidth().then(if (state == TableState.BYE) Modifier else Modifier.clickable(onClick = onClick)),
    ) {
        Row(Modifier.padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(
                "${p.tableNumber}",
                style = MaterialTheme.typography.titleLarge,
                color = Brand.Accent,
                maxLines = 1,
                modifier = Modifier.width(48.dp),
            )
            Column(Modifier.weight(1f)) {
                SeatNames(p)
                // "Vince" col nome è lungo: a lato stringerebbe i nomi.
                if (p.isMultiplayer) Box(Modifier.padding(top = 4.dp)) { TableBadge(p) }
                if (p.assignedJudgeName.isNotBlank()) {
                    Text(
                        stringResource(R.string.manage_followed_by, p.assignedJudgeName),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            Spacer(Modifier.width(8.dp))
            Column(horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(4.dp)) {
                if (!p.isMultiplayer) TableBadge(p)
                // Con un risultato già proposto l'etichetta dice quello, e la chiamata non si vedrebbe.
                if (state == TableState.PROPOSED && p.callsJudge) Badge(stringResource(R.string.manage_state_attention), Tone.Danger)
                if (p.extraSeconds > 0 && p.isOpen) Badge(stringResource(R.string.manage_extra, p.extraSeconds / 60))
            }
        }
    }
}

@Composable
internal fun TableBadge(p: Pairing) {
    when (p.state) {
        TableState.BYE -> Badge(stringResource(R.string.round_bye))
        TableState.DONE -> Badge(p.savedResult?.let { resultText(p, it) }.orEmpty(), Tone.Ok)
        TableState.CONFLICT -> Badge(stringResource(R.string.manage_state_conflict), Tone.Danger)
        TableState.PROPOSED -> Badge(
            stringResource(
                if (p.isMultiplayer) R.string.manage_state_proposed_winner else R.string.manage_state_proposed,
                p.reportedResult?.let { resultText(p, it) }.orEmpty(),
            ),
            Tone.Warn,
        )
        TableState.ATTENTION -> Badge(stringResource(R.string.manage_state_attention), Tone.Danger)
        TableState.CALLED -> Badge(stringResource(R.string.manage_state_called), Tone.Warn)
        TableState.PLAYING -> Badge(stringResource(R.string.manage_state_playing))
    }
}

/** Che turno è, quanto manca e che cosa si è su questo torneo. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StatusPanel(data: Managed, vm: ManageViewModel) {
    val t = data.tournament
    val round = data.lastRound
    var starting by remember { mutableStateOf(false) }
    Panel {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                when (t.status) {
                    "running" -> Badge(stringResource(R.string.status_running), Tone.Ok)
                    "published" -> Badge(stringResource(R.string.status_published), Tone.Accent)
                    "completed" -> Badge(stringResource(R.string.status_completed))
                    "cancelled" -> Badge(stringResource(R.string.status_cancelled), Tone.Danger)
                }
                Badge(stringResource(roleLabel(data.role.role)))
            }
            if (round != null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(roundName(round), style = MaterialTheme.typography.titleLarge)
                        if (data.running) {
                            tablesLeftText(round)?.let { Text(it, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                        }
                    }
                    if (data.running) Countdown(round.endsAt)
                }
                if (data.running) {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        SoftButton(onClick = { starting = true }, enabled = !vm.busy) {
                            Text(stringResource(if (round.endsAt == null) R.string.manage_timer_start else R.string.manage_timer_restart))
                        }
                        if (round.endsAt != null) {
                            SoftButton(onClick = { vm.extendTimer(5) }, enabled = !vm.busy) {
                                Text(stringResource(R.string.manage_extra, 5))
                            }
                            SoftButton(onClick = vm::stopTimer, enabled = !vm.busy) {
                                Text(stringResource(R.string.manage_timer_stop))
                            }
                        }
                    }
                }
            }
        }
    }
    if (starting) {
        MinutesDialog(t.roundTimerMinutes, onDismiss = { starting = false }) {
            starting = false
            vm.restartTimer(it)
        }
    }
}

@Composable
private fun Countdown(endsAt: String?) {
    var left by remember(endsAt) { mutableStateOf(endsAt?.let { Formats.secondsTo(it) }) }
    LaunchedEffect(endsAt) {
        while (endsAt != null) {
            left = Formats.secondsTo(endsAt)
            delay(1000)
        }
    }
    val seconds = left
    Text(
        seconds?.let(Formats::countdown) ?: "–:––",
        style = MaterialTheme.typography.headlineMedium,
        fontWeight = FontWeight.Bold,
        color = when {
            seconds == null -> MaterialTheme.colorScheme.onSurfaceVariant
            seconds < 0 -> MaterialTheme.colorScheme.error
            seconds < 300 -> Brand.Warn
            else -> Brand.Accent
        },
    )
}

@Composable
private fun MinutesDialog(initial: Int, onDismiss: () -> Unit, onConfirm: (Int) -> Unit) {
    var text by rememberSaveable { mutableStateOf("${initial.coerceIn(1, 180)}") }
    val minutes = text.toIntOrNull()?.takeIf { it in 1..180 }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.manage_timer_title)) },
        text = {
            OutlinedTextField(
                text,
                { value -> text = value.filter(Char::isDigit).take(3) },
                label = { Text(stringResource(R.string.manage_timer_minutes)) },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                singleLine = true,
            )
        },
        confirmButton = {
            TextButton(onClick = { minutes?.let(onConfirm) }, enabled = minutes != null) {
                Text(stringResource(R.string.manage_timer_start))
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.cancel)) } },
    )
}

/** Avviare, mandare avanti, chiudere: ognuno vede solo quello che il suo ruolo permette. */
@Composable
private fun TournamentActions(data: Managed, vm: ManageViewModel, redo: Round?, onRedo: (Round) -> Unit) {
    var asking by remember { mutableStateOf<String?>(null) }
    val t = data.tournament
    val dismiss = { asking = null }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        if (data.role.isOrganizer && t.status == "published" && t.structure != "registration_only") {
            SubmitButton(stringResource(R.string.manage_start), vm.busy, onClick = vm::checkStart)
        }
        if (data.canCreateRound) {
            SubmitButton(nextRoundLabel(data), vm.busy, enabled = data.roundDone) { asking = "round" }
            if (!data.roundDone) {
                Text(
                    stringResource(R.string.manage_next_round_wait),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        if (redo != null) {
            TextButton(onClick = { onRedo(redo) }, enabled = !vm.busy, modifier = Modifier.fillMaxWidth()) {
                Text(redoLabel(redo))
            }
        }
        if (data.role.isOrganizer && t.status == "completed") {
            TextButton(onClick = { asking = "reopen" }, enabled = !vm.busy, modifier = Modifier.fillMaxWidth()) {
                Text(stringResource(R.string.manage_reopen))
            }
        }
        if (data.role.isOrganizer && data.running) {
            TextButton(onClick = { asking = "close" }, enabled = !vm.busy, modifier = Modifier.fillMaxWidth()) {
                Text(stringResource(R.string.manage_close), color = MaterialTheme.colorScheme.error)
            }
        }
    }
    when (asking) {
        "reopen" -> ConfirmDialog(
            stringResource(R.string.manage_reopen),
            stringResource(R.string.manage_reopen_text),
            stringResource(R.string.manage_reopen),
            onDismiss = dismiss,
            onConfirm = { dismiss(); vm.reopen() },
        )
        "round" -> ConfirmDialog(
            nextRoundLabel(data),
            stringResource(R.string.manage_next_round_text),
            stringResource(R.string.manage_next_round_yes),
            onDismiss = dismiss,
            onConfirm = { dismiss(); vm.createRound() },
        )
        "close" -> ConfirmDialog(
            stringResource(R.string.manage_close),
            stringResource(R.string.manage_close_text),
            stringResource(R.string.manage_close),
            onDismiss = dismiss,
            onConfirm = { dismiss(); vm.close() },
        )
    }
}

@Composable
internal fun ConfirmDialog(title: String, text: String, yes: String, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = { Text(text) },
        confirmButton = { TextButton(onClick = onConfirm) { Text(yes) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.cancel)) } },
    )
}
