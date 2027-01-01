package it.mull2five.app.ui.manage

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import it.mull2five.app.R
import it.mull2five.app.data.Pairing
import it.mull2five.app.data.ResultIn
import it.mull2five.app.data.Round
import it.mull2five.app.data.Scores
import it.mull2five.app.data.TableState
import it.mull2five.app.data.state
import it.mull2five.app.ui.Chip
import it.mull2five.app.ui.ChoiceChip
import it.mull2five.app.ui.Notice
import it.mull2five.app.ui.SoftButton
import it.mull2five.app.ui.event.Choice
import it.mull2five.app.ui.login.SubmitButton
import it.mull2five.app.ui.resultText

/** Un tavolo: risultato, chi lo segue, tempo in più, e per ogni giocatore penalità, lista, assenza. */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
internal fun TableSheet(data: Managed, round: Round, p: Pairing, vm: ManageViewModel, onDismiss: () -> Unit) {
    val playing = data.running && round.id == data.lastRound?.id
    val done = p.state == TableState.DONE
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(
            Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).imePadding()
                .padding(horizontal = 24.dp).padding(bottom = 32.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    stringResource(R.string.round_table, p.tableNumber),
                    style = MaterialTheme.typography.titleLarge,
                    modifier = Modifier.weight(1f),
                )
                if (!p.isMultiplayer) TableBadge(p)
            }
            // "Vince" col nome è lungo: in tre o in quattro sta su una riga sua.
            if (p.isMultiplayer) TableBadge(p)
            Notice(vm.message, vm.messageIsError)

            if (p.state == TableState.PROPOSED || p.state == TableState.CONFLICT) {
                if (data.role.canConfirm && (p.reportScore.isNotBlank() || p.reportWinnerSeat != null)) {
                    if (!p.isMultiplayer) {
                        Text(stringResource(R.string.manage_confirm_text, p.playerA, p.playerB.orEmpty(), p.reportScore.replace("-", " – ")))
                    }
                    SubmitButton(stringResource(R.string.result_confirm), vm.busy) { vm.confirmReport(p) }
                } else if (data.judgeProposes) {
                    Text(stringResource(R.string.manage_wait_scorekeeper), color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            // Un risultato già scritto lo cambia chi organizza, sempre; gli altri finché il turno è questo.
            if (playing || (done && data.role.isOrganizer)) ResultPicker(data, round, p, vm)
            else Text(stringResource(R.string.manage_locked), color = MaterialTheme.colorScheme.onSurfaceVariant)

            if (playing) {
                TableControls(data, p, vm, done)
                p.seated.forEach { PlayerActions(data, round, p, it.registrationId, it.name, vm) }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun TableControls(data: Managed, p: Pairing, vm: ManageViewModel, done: Boolean) {
    Label(R.string.manage_judge)
    val people = buildList {
        vm.userId?.let { me -> add("$me" to stringResource(R.string.manage_me)) }
        data.staff.filter { it.userId != vm.userId }.forEach { add("${it.userId}" to it.displayName) }
    }
    ChoiceChip(
        p.assignedJudgeName.ifBlank { stringResource(R.string.manage_nobody) },
        people,
        p.assignedJudgeId?.toString().orEmpty(),
        onSelect = { vm.assign(p, it.toIntOrNull()) },
        allLabel = stringResource(R.string.manage_nobody),
    )
    if (done) return
    Label(R.string.manage_extra_time)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        listOf(2, 5, 10).forEach { minutes ->
            SoftButton(onClick = { vm.extendTable(p, minutes) }, enabled = !vm.busy) {
                Text(stringResource(R.string.manage_extra, minutes))
            }
        }
    }
    if (p.extraSeconds > 0) {
        Text(stringResource(R.string.manage_extra_total, p.extraSeconds / 60), color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    Label(R.string.manage_table_status)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        listOf(
            "playing" to R.string.manage_state_playing,
            "called" to R.string.manage_state_called,
            "attention" to R.string.manage_state_attention,
        ).forEach { (value, label) ->
            Chip(
                selected = p.tableStatus == value,
                onClick = { vm.setStatus(p, value) },
                enabled = !vm.busy,
                label = { Text(stringResource(label)) },
            )
        }
    }
}

@Composable
private fun Label(id: Int) {
    Text(stringResource(id), style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(top = 8.dp))
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ResultPicker(data: Managed, round: Round, p: Pairing, vm: ManageViewModel) {
    val t = data.tournament
    val done = p.state == TableState.DONE
    val saved = p.savedResult
    var picked by remember(p.id, saved) { mutableStateOf(saved) }
    val results = if (p.isMultiplayer) (p.seatsInPlay + 0).map { ResultIn(winnerSeat = it) }
    else Scores.forMatch(t.bestOf, playoff = round.phase != "swiss", intentionalDraws = t.allowIntentionalDraws).map { ResultIn(it.first, it.second) }
    Label(R.string.manage_result)
    if (!p.isMultiplayer) Text("${p.playerA} – ${p.playerB.orEmpty()}", color = MaterialTheme.colorScheme.onSurfaceVariant)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        // Uno già salvato si vede comunque, anche se il formato non lo prevede più.
        (results + listOfNotNull(saved)).distinct().forEach { result ->
            Chip(
                selected = picked == result,
                onClick = { picked = result },
                label = { Text(resultText(p, result), maxLines = 1, overflow = TextOverflow.Ellipsis) },
            )
        }
    }
    val proposes = data.judgeProposes && !done
    SubmitButton(
        stringResource(if (proposes) R.string.manage_propose else R.string.manage_save_result),
        vm.busy,
        // Lo stesso risultato non si propone due volte.
        enabled = picked != null && picked != saved && !(proposes && picked == p.reportedResult),
    ) {
        picked?.let { vm.saveResult(p, it, correction = done && data.role.isOrganizer, proposed = proposes) }
    }
}

/** Le azioni del judge su un giocatore, con quello che ha già preso in questo torneo. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PlayerActions(data: Managed, round: Round, p: Pairing, registrationId: Int, name: String, vm: ManageViewModel) {
    var dialog by remember { mutableStateOf<String?>(null) }
    val lost = p.seatOf(registrationId) in p.lostSeats
    Text(name, style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 12.dp))
    data.penalties.filter { it.registrationId == registrationId }.forEach { penalty ->
        val number = data.rounds.firstOrNull { it.id == penalty.roundId }?.let { stringResource(R.string.round_title, it.number) }
        Detail(listOfNotNull(stringResource(penaltyLabel(penalty.kind)), number, penalty.note.ifBlank { null }))
    }
    data.deckChecks.filter { it.registrationId == registrationId }.forEach { check ->
        val outcome = stringResource(R.string.manage_deck_check) + ": " + stringResource(deckCheckLabel(check.result)).lowercase()
        Detail(listOfNotNull(outcome, check.roundNumber?.let { stringResource(R.string.round_title, it) }, check.note.ifBlank { null }))
    }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SoftButton(onClick = { dialog = "penalty" }, enabled = !vm.busy) { Text(stringResource(R.string.manage_penalty)) }
        if (data.role.canReadDecks) SoftButton(onClick = { dialog = "list" }) { Text(stringResource(R.string.judge_view_deck)) }
        SoftButton(onClick = { dialog = "deck" }, enabled = !vm.busy) { Text(stringResource(R.string.manage_deck_check)) }
        if (lost) {
            SoftButton(onClick = { dialog = "withdraw" }, enabled = !vm.busy) { Text(stringResource(R.string.manage_withdraw_loss)) }
        } else if (p.state != TableState.DONE) {
            SoftButton(onClick = { dialog = "absent" }, enabled = !vm.busy) { Text(stringResource(R.string.manage_no_show)) }
        }
    }
    when (dialog) {
        "penalty" -> NoteDialog(
            "${stringResource(R.string.manage_penalty)} · $name",
            listOfNotNull("warning", "game_loss", "match_loss", "disqualification".takeIf { data.role.canDisqualify })
                .map { it to stringResource(penaltyLabel(it)) },
            onDismiss = { dialog = null },
            below = { kind ->
                when (kind) {
                    "match_loss" -> if (p.isMultiplayer) R.string.judge_match_loss_table else R.string.judge_match_loss_text
                    "disqualification" -> R.string.judge_dq_text
                    else -> null
                }?.let { Text(stringResource(it), color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(top = 8.dp)) }
                PastPenalties(data.tournament.id, registrationId)
            },
        ) { kind, note ->
            dialog = null
            vm.penalty(round.id, registrationId, kind, note)
        }
        "list" -> DeckDialog(data.tournament.id, registrationId, name, onDismiss = { dialog = null })
        "deck" -> NoteDialog(
            "${stringResource(R.string.manage_deck_check)} · $name",
            listOf("ok", "minor", "major", "not_found").map { it to stringResource(deckCheckLabel(it)) },
            onDismiss = { dialog = null },
        ) { result, note ->
            dialog = null
            vm.deckCheck(registrationId, result, note)
        }
        "absent" -> NoShowDialog(name, p.isMultiplayer, onDismiss = { dialog = null }) { drop ->
            dialog = null
            vm.noShow(p, registrationId, drop)
        }
        "withdraw" -> AlertDialog(
            onDismissRequest = { dialog = null },
            title = { Text(stringResource(R.string.manage_withdraw_loss)) },
            text = { Text(stringResource(R.string.manage_withdraw_loss_text, name)) },
            confirmButton = {
                TextButton(onClick = {
                    dialog = null
                    vm.withdrawLoss(p, registrationId)
                }) { Text(stringResource(R.string.manage_withdraw_loss)) }
            },
            dismissButton = { TextButton(onClick = { dialog = null }) { Text(stringResource(R.string.cancel)) } },
        )
    }
}

@Composable
internal fun Detail(parts: List<String>) {
    Text(
        parts.joinToString(" · "),
        style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
}

internal fun penaltyLabel(kind: String): Int = when (kind) {
    "game_loss" -> R.string.manage_penalty_game_loss
    "match_loss" -> R.string.manage_penalty_match_loss
    "disqualification" -> R.string.manage_penalty_dq
    "note" -> R.string.manage_penalty_note
    else -> R.string.manage_penalty_warning
}

private fun deckCheckLabel(result: String): Int = when (result) {
    "minor" -> R.string.manage_deck_check_minor
    "major" -> R.string.manage_deck_check_major
    "not_found" -> R.string.manage_deck_check_missing
    else -> R.string.manage_deck_check_ok
}

/** Una scelta e una nota facoltativa: penalità e controllo della lista. `below` spiega la scelta fatta. */
@Composable
private fun NoteDialog(
    title: String,
    options: List<Pair<String, String>>,
    onDismiss: () -> Unit,
    below: @Composable (String) -> Unit = {},
    onConfirm: (String, String) -> Unit,
) {
    var picked by rememberSaveable { mutableStateOf(options.first().first) }
    var note by rememberSaveable { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                options.forEach { (value, label) -> Choice(label, selected = picked == value) { picked = value } }
                OutlinedTextField(
                    note,
                    { note = it.take(500) },
                    label = { Text(stringResource(R.string.result_reject_note)) },
                    modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                )
                below(picked)
            }
        },
        confirmButton = { TextButton(onClick = { onConfirm(picked, note) }) { Text(stringResource(R.string.save)) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.cancel)) } },
    )
}

@Composable
private fun NoShowDialog(name: String, multiplayer: Boolean, onDismiss: () -> Unit, onConfirm: (Boolean) -> Unit) {
    var drop by rememberSaveable { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.manage_no_show)) },
        text = {
            Column {
                Text(stringResource(if (multiplayer) R.string.manage_no_show_text_table else R.string.manage_no_show_text, name))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(checked = drop, onCheckedChange = { drop = it })
                    Text(stringResource(R.string.manage_no_show_drop))
                }
            }
        },
        confirmButton = { TextButton(onClick = { onConfirm(drop) }) { Text(stringResource(R.string.manage_no_show_yes)) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.cancel)) } },
    )
}
