package it.mull2five.app.ui.manage

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import it.mull2five.app.R
import it.mull2five.app.data.Formats
import it.mull2five.app.ui.DeckView
import it.mull2five.app.ui.Loaded
import it.mull2five.app.ui.rememberLoad

/** Le liste di un giocatore, per il deck check: a tutto schermo, si confrontano col mazzo in mano. */
@Composable
internal fun DeckDialog(tournamentId: Int, registrationId: Int, name: String, onDismiss: () -> Unit) {
    val vm = rememberLoad("liste-$registrationId") { it.staffApi.playerDecks(tournamentId, registrationId) }
    LaunchedEffect(vm) { vm.load() }
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(color = MaterialTheme.colorScheme.background, modifier = Modifier.fillMaxSize()) {
            Column {
                Row(Modifier.fillMaxWidth().padding(start = 16.dp, top = 8.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(name, Modifier.weight(1f), style = MaterialTheme.typography.titleLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    IconButton(onClick = onDismiss) { Icon(Icons.Filled.Close, stringResource(R.string.close)) }
                }
                Loaded(vm.state, onRetry = vm::load) { decks ->
                    Column(
                        Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(16.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        if (decks.isEmpty()) {
                            Text(stringResource(R.string.judge_no_deck), color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        decks.forEach { deck ->
                            val title = listOf(deck.archetype, deck.format).filter { it.isNotBlank() }.joinToString(" · ")
                            if (title.isNotBlank()) Text(title, style = MaterialTheme.typography.titleMedium)
                            if (deck.validationErrors.isNotBlank()) Text(deck.validationErrors, color = MaterialTheme.colorScheme.error)
                            DeckView(deck.rawText)
                        }
                    }
                }
            }
        }
    }
}

/** Quello che il giocatore ha già preso altrove: si legge prima di decidere la penalità. */
@Composable
internal fun PastPenalties(tournamentId: Int, registrationId: Int) {
    val vm = rememberLoad("precedenti-$registrationId") { it.staffApi.pastPenalties(tournamentId, registrationId) }
    Column(Modifier.padding(top = 12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(stringResource(R.string.judge_past), style = MaterialTheme.typography.labelLarge)
        Loaded(vm.state, onRetry = vm::load) { past ->
            if (past.isEmpty()) Detail(listOf(stringResource(R.string.judge_no_past)))
            past.forEach {
                Detail(listOfNotNull(stringResource(penaltyLabel(it.kind)), it.tournamentName, Formats.date(it.startsOn), it.note.ifBlank { null }))
            }
        }
    }
}
