package it.mull2five.app.ui.manage

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewModelScope
import it.mull2five.app.AppContainer
import it.mull2five.app.R
import it.mull2five.app.data.Pairing
import it.mull2five.app.data.Round
import it.mull2five.app.data.TableFilter
import it.mull2five.app.data.Tournament
import it.mull2five.app.data.callsJudge
import it.mull2five.app.data.filtered
import it.mull2five.app.data.isOpen
import it.mull2five.app.ui.inbox.InboxAction
import it.mull2five.app.ui.Load
import it.mull2five.app.ui.Loaded
import it.mull2five.app.ui.Notice
import it.mull2five.app.ui.PlateBar
import it.mull2five.app.ui.SectionTitle
import it.mull2five.app.ui.UiText
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Un torneo in corso e il suo ultimo turno; `null` se non ne ha ancora. */
data class Desk(val tournament: Tournament, val round: Round?)

fun List<Tournament>.toJudge(): List<Tournament> = filter { it.status == "running" }.sortedBy { it.startsOn }

/** Senza un torneo in corso la scheda non c'è; col profilo di un figlio nemmeno, perché lo staff è il genitore. */
fun showsJudgeTab(running: List<Tournament>?, actingForChild: Boolean): Boolean = !running.isNullOrEmpty() && !actingForChild

private fun List<Desk>.tables(pick: (List<Pairing>) -> List<Pairing>): List<Pair<Tournament, Pairing>> =
    flatMap { desk -> pick(desk.round?.pairings.orEmpty()).map { desk.tournament to it } }

fun List<Desk>.calls() = tables { all -> all.filter { it.callsJudge }.sortedBy { it.tableNumber } }

fun List<Desk>.followedBy(userId: Int?) =
    tables { all -> all.filtered(TableFilter.MINE, "", userId).filter { it.isOpen && !it.callsJudge } }

/** Vive quanto l'app aperta: dice alla barra in basso se la scheda c'è, e tiene i tavoli da guardare. */
class JudgeViewModel(private val c: AppContainer) : ViewModel() {
    /** `null` finché il server non ha risposto. */
    var running by mutableStateOf<List<Tournament>?>(null)
        private set
    var desks by mutableStateOf<Load<List<Desk>>>(Load.Loading)
        private set

    /** L'ultimo giro non è riuscito: quello che si vede può essere vecchio. */
    var stale by mutableStateOf<UiText?>(null)
        private set
    private var owner: Int? = null
    val userId: Int? get() = c.session.user.value?.id

    /** Solo se ci sono tornei in corso: una domanda sola al server. */
    suspend fun check() {
        forgetOthers()
        val asked = userId ?: return
        c.attempt { c.staffApi.workingTournaments().toJudge() }.onSuccess { if (asked == userId) running = it }
    }

    fun checkNow() {
        viewModelScope.launch { check() }
    }

    /** I tornei e, di ognuno, i tavoli del turno. Se un pezzo manca non si finge che nessuno chiami. */
    suspend fun refresh() {
        forgetOthers()
        val asked = userId ?: return
        c.attempt {
            coroutineScope {
                c.staffApi.workingTournaments().toJudge()
                    .map { t -> async { Desk(t, c.staffApi.rounds(t.id).maxByOrNull { it.number }) } }.awaitAll()
            }
        }.onSuccess {
            if (asked != userId) return
            running = it.map(Desk::tournament)
            desks = Load.Ready(it)
            stale = null
        }.onFailure {
            val why = c.messageOf(it)
            if (desks is Load.Ready) stale = UiText.Raw(why) else desks = Load.Failed(why)
        }
    }

    fun refreshNow() {
        viewModelScope.launch { refresh() }
    }

    /** È entrato un altro account, o non c'è più nessuno: i tornei di prima non sono suoi. */
    private fun forgetOthers() {
        if (owner == userId) return
        owner = userId
        running = if (owner == null) emptyList() else null
        desks = Load.Loading
        stale = null
    }
}

/** Chi arbitra, in piedi fra i tavoli: prima chi chiama, poi i tavoli che segue, poi i suoi tornei in corso. */
@Composable
fun JudgeScreen(vm: JudgeViewModel, onOpen: (tournament: Int, table: Int) -> Unit) {
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(vm, owner) {
        owner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            while (true) {
                vm.refresh()
                delay(POLL_MS)
            }
        }
    }
    Scaffold(
        topBar = {
            PlateBar(stringResource(R.string.tab_judge), actions = {
                IconButton(onClick = vm::refreshNow) { Icon(Icons.Filled.Refresh, stringResource(R.string.refresh)) }
                InboxAction()
            })
        },
    ) { padding ->
        Loaded(vm.desks, onRetry = vm::refreshNow, modifier = Modifier.padding(padding)) { desks ->
            val calls = desks.calls()
            val followed = desks.followedBy(vm.userId)
            LazyColumn(
                contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
                modifier = Modifier.fillMaxSize().padding(padding),
            ) {
                if (vm.stale != null) item { Notice(vm.stale, isError = true) }
                item { SectionTitle(stringResource(R.string.judge_calls), Modifier.padding(top = 0.dp)) }
                if (calls.isEmpty()) {
                    item { Text(stringResource(R.string.judge_no_calls), color = MaterialTheme.colorScheme.onSurfaceVariant) }
                }
                tables("chiama", calls, desks.size > 1, onOpen)
                if (followed.isNotEmpty()) item { SectionTitle(stringResource(R.string.judge_followed)) }
                tables("segue", followed, desks.size > 1, onOpen)
                item { SectionTitle(stringResource(R.string.judge_running)) }
                items(desks, key = { "torneo-${it.tournament.id}" }) {
                    ManageCard(it.tournament, onClick = { onOpen(it.tournament.id, 0) })
                }
            }
        }
    }
}

/** I tavoli di più tornei insieme: con più di uno in corso, sopra ognuno sta scritto quale. */
private fun LazyListScope.tables(
    section: String, tables: List<Pair<Tournament, Pairing>>, named: Boolean, onOpen: (Int, Int) -> Unit,
) = items(tables, key = { (_, p) -> "$section-${p.id}" }) { (t, p) ->
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        if (named) {
            Text(
                t.name,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
        TableRow(p, onClick = { onOpen(t.id, p.tableNumber) })
    }
}
