package it.mull2five.app.ui.manage

import androidx.annotation.StringRes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import it.mull2five.app.R
import it.mull2five.app.data.Round
import it.mull2five.app.data.TableState
import it.mull2five.app.data.bracketMatches
import it.mull2five.app.data.hasResults
import it.mull2five.app.data.state
import it.mull2five.app.ui.Panel
import it.mull2five.app.ui.login.SubmitButton
import it.mull2five.app.ui.theme.Brand

// Rifare un turno (docs/regia.md, "Rifare un turno"): l'avviso dopo una correzione, e la conferma.

/** "Rifai il turno 4", "Rifai le semifinali" (console.js, redoLabel). */
@Composable
internal fun redoLabel(round: Round): String = when (round.bracketMatches) {
    1 -> stringResource(R.string.manage_redo_final)
    2 -> stringResource(R.string.manage_redo_semifinals)
    4 -> stringResource(R.string.manage_redo_quarterfinals)
    8 -> stringResource(R.string.manage_redo_round_of_16)
    else -> stringResource(R.string.manage_redo_round, round.number)
}

/** Che cosa fare col turno da rifare: dipende da chi guarda e da quanto si è già giocato. */
@StringRes
internal fun outdatedAdvice(data: Managed, round: Round): Int = when {
    round == data.redoable -> R.string.manage_outdated_redo
    round == data.lastRound && !round.hasResults -> R.string.manage_outdated_wait
    round.phase == "swiss" -> R.string.manage_outdated_go_on
    else -> R.string.manage_outdated_bracket
}

/** Un risultato corretto non tocca il turno già abbinato: lo dice questo avviso, finché non si rifà. */
@Composable
internal fun OutdatedRound(data: Managed, round: Round, vm: ManageViewModel, onRedo: () -> Unit) {
    val advice = outdatedAdvice(data, round)
    val tooLate = advice == R.string.manage_outdated_go_on || advice == R.string.manage_outdated_bracket
    Panel(color = Brand.Warn.copy(alpha = 0.12f)) {
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(Modifier.semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite }) {
                Icon(Icons.Filled.Warning, contentDescription = null, tint = Brand.Warn, modifier = Modifier.size(24.dp))
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(
                        stringResource(R.string.manage_outdated_title, roundName(round)),
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Text(stringResource(advice), color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            if (round == data.redoable) {
                Spacer(Modifier.size(4.dp))
                SubmitButton(redoLabel(round), vm.busy, onClick = onRedo)
            }
            TextButton(onClick = { vm.leaveAsIs(round) }, modifier = Modifier.fillMaxWidth()) {
                Text(stringResource(if (tooLate) R.string.manage_outdated_ok else R.string.manage_outdated_leave))
            }
        }
    }
}

/** La conferma dice che cosa si perde, e chi non riceve nessun avviso. */
@Composable
internal fun RedoDialog(round: Round, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    val reported = round.pairings.count { it.state == TableState.PROPOSED }
    ConfirmDialog(
        redoLabel(round),
        listOfNotNull(
            stringResource(R.string.manage_redo_text),
            if (reported > 0) stringResource(R.string.manage_redo_reported, reported) else null,
            if (round.phase != "swiss") stringResource(R.string.manage_redo_bracket) else null,
        ).joinToString("\n\n"),
        redoLabel(round),
        onDismiss = onDismiss,
        onConfirm = onConfirm,
    )
}
