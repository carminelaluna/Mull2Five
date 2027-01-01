package it.mull2five.app.ui.manage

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
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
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
import it.mull2five.app.R
import it.mull2five.app.data.DeskRegistration
import it.mull2five.app.data.StaffMember
import it.mull2five.app.data.Standing
import it.mull2five.app.data.Tournament
import it.mull2five.app.ui.Badge
import it.mull2five.app.ui.Chip
import it.mull2five.app.ui.ChoiceChip
import it.mull2five.app.ui.Loaded
import it.mull2five.app.ui.Notice
import it.mull2five.app.ui.SectionTitle
import it.mull2five.app.ui.Tone
import it.mull2five.app.ui.login.SubmitButton
import it.mull2five.app.ui.theme.Brand

// Le altre schede della gestione: classifica, giocatori (solo chi organizza), staff.

@Composable
internal fun StandingsTab(vm: ManageViewModel) {
    Loaded(vm.standings, onRetry = { vm.select(ManageTab.STANDINGS) }) { rows ->
        LazyColumn(
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
            modifier = Modifier.fillMaxSize(),
        ) {
            if (rows.isEmpty()) {
                item { Text(stringResource(R.string.manage_no_standings), color = MaterialTheme.colorScheme.onSurfaceVariant) }
            }
            items(rows, key = { it.registrationId }) { StandingRow(it) }
        }
    }
}

@Composable
private fun StandingRow(s: Standing) {
    Surface(color = Brand.Panel, shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth()) {
        Row(Modifier.padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("${s.position}", color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.width(36.dp))
            Text(
                s.name + if (s.dropped) " · " + stringResource(R.string.mine_dropped).lowercase() else "",
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f).padding(end = 10.dp),
            )
            Text("${s.points}", fontWeight = FontWeight.Bold, modifier = Modifier.width(40.dp))
            Text(s.record, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
internal fun PlayersTab(t: Tournament, vm: ManageViewModel) {
    var query by rememberSaveable { mutableStateOf("") }
    Loaded(vm.players, onRetry = { vm.select(ManageTab.PLAYERS) }) { all ->
        val shown = all.filter { it.player.displayName.contains(query.trim(), ignoreCase = true) }
        LazyColumn(
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier.fillMaxSize(),
        ) {
            if (vm.message != null) item { Notice(vm.message, vm.messageIsError) }
            item {
                OutlinedTextField(
                    query,
                    { query = it },
                    label = { Text(stringResource(R.string.manage_search_player)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            item {
                val active = all.filter { !it.waitlisted && !it.dropped }
                Text(
                    stringResource(R.string.manage_players_summary, active.size, active.count { it.checkedIn }),
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            items(shown, key = { it.id }) { PlayerRow(t, it, vm) }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PlayerRow(t: Tournament, r: DeskRegistration, vm: ManageViewModel) {
    val live = t.status == "published" || t.status == "running"
    Surface(color = Brand.Panel, shape = RoundedCornerShape(16.dp), modifier = Modifier.fillMaxWidth()) {
        Row(
            Modifier.heightIn(min = 64.dp).padding(start = 16.dp, top = 8.dp, bottom = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f).padding(end = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(r.player.displayName, maxLines = 1, overflow = TextOverflow.Ellipsis)
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    if (r.waitlisted) Badge(stringResource(R.string.mine_waitlisted), Tone.Warn)
                    if (r.dropped) Badge(stringResource(R.string.mine_dropped))
                    if (r.entryOption.isNotEmpty()) Badge(r.entryOption)
                    if (r.owes) Badge(stringResource(R.string.mine_to_pay), Tone.Warn)
                    else if (r.amountDueCents > 0) Badge(stringResource(R.string.mine_paid), Tone.Ok)
                    if (t.decklistRequired && r.decklistStatus == "missing") Badge(stringResource(R.string.manage_no_deck), Tone.Warn)
                }
            }
            if (live && !r.dropped && !r.waitlisted) {
                Chip(
                    selected = r.checkedIn,
                    onClick = { vm.checkIn(r, !r.checkedIn) },
                    enabled = !vm.busy,
                    label = { Text(stringResource(R.string.mine_check_in)) },
                )
            }
            if (live) PlayerMenu(r, vm) else Spacer(Modifier.width(16.dp))
        }
    }
}

@Composable
private fun PlayerMenu(r: DeskRegistration, vm: ManageViewModel) {
    var open by remember { mutableStateOf(false) }
    var dropping by remember { mutableStateOf(false) }
    var removing by remember { mutableStateOf(false) }
    Box {
        IconButton(onClick = { open = true }) { Icon(Icons.Filled.MoreVert, stringResource(R.string.manage_more)) }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            if (r.owes && !r.waitlisted) {
                DropdownMenuItem(
                    text = { Text(stringResource(R.string.manage_mark_paid)) },
                    onClick = { open = false; vm.markPaid(r) },
                )
            }
            if (!r.waitlisted) {
                DropdownMenuItem(
                    text = { Text(stringResource(if (r.dropped) R.string.manage_reinstate else R.string.manage_drop)) },
                    onClick = {
                        open = false
                        if (r.dropped) vm.drop(r, false) else dropping = true
                    },
                )
            }
            DropdownMenuItem(
                text = { Text(stringResource(R.string.manage_delete), color = MaterialTheme.colorScheme.error) },
                onClick = { open = false; removing = true },
            )
        }
    }
    if (dropping) {
        ConfirmDialog(
            stringResource(R.string.manage_drop),
            stringResource(R.string.manage_drop_text, r.player.displayName),
            stringResource(R.string.manage_drop),
            onDismiss = { dropping = false },
            onConfirm = { dropping = false; vm.drop(r, true) },
        )
    }
    if (removing) {
        ConfirmDialog(
            stringResource(R.string.manage_delete),
            stringResource(R.string.manage_delete_text, r.player.displayName),
            stringResource(R.string.manage_delete_confirm),
            onDismiss = { removing = false },
            onConfirm = { removing = false; vm.remove(r) },
        )
    }
}

@Composable
internal fun StaffTab(data: Managed, vm: ManageViewModel) {
    LazyColumn(
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
        modifier = Modifier.fillMaxSize(),
    ) {
        if (vm.message != null) item { Notice(vm.message, vm.messageIsError) }
        if (data.staff.isEmpty()) {
            item { Text(stringResource(R.string.manage_no_staff), color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
        items(data.staff, key = { it.id }) { StaffRow(it, data, vm) }
        if (data.role.canManageJudges) item { AddStaff(data, vm) }
    }
}

@Composable
private fun StaffRow(member: StaffMember, data: Managed, vm: ManageViewModel) {
    var removing by remember { mutableStateOf(false) }
    // Il capojudge toglie i judge, non sé stesso: il suo incarico lo revoca l'organizzatore.
    val removable = data.role.canManageJudges && (data.role.isOrganizer || member.role != "head_judge")
    Surface(color = Brand.Panel, shape = RoundedCornerShape(16.dp), modifier = Modifier.fillMaxWidth()) {
        Row(
            Modifier.heightIn(min = 64.dp).padding(start = 16.dp, end = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text(member.displayName, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(
                    stringResource(roleLabel(member.role)),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (removable) {
                TextButton(onClick = { removing = true }, enabled = !vm.busy) {
                    Text(stringResource(R.string.manage_remove), color = MaterialTheme.colorScheme.error)
                }
            }
        }
    }
    if (removing) {
        ConfirmDialog(
            stringResource(R.string.manage_remove),
            stringResource(R.string.manage_remove_text, member.displayName),
            stringResource(R.string.manage_remove),
            onDismiss = { removing = false },
            onConfirm = { removing = false; vm.removeStaff(member) },
        )
    }
}

@Composable
private fun AddStaff(data: Managed, vm: ManageViewModel) {
    var email by rememberSaveable { mutableStateOf("") }
    var role by rememberSaveable { mutableStateOf("judge") }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SectionTitle(stringResource(R.string.manage_staff_add))
        OutlinedTextField(
            email,
            { email = it },
            label = { Text(stringResource(R.string.manage_staff_email)) },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email),
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        // Il capojudge nomina solo judge; gli altri incarichi li dà l'organizzatore.
        if (data.role.isOrganizer) {
            ChoiceChip(
                stringResource(R.string.manage_role_judge),
                listOf("judge", "scorekeeper", "head_judge").map { it to stringResource(roleLabel(it)) },
                role,
                onSelect = { role = it },
            )
        }
        SubmitButton(stringResource(R.string.mine_add), vm.busy, enabled = "@" in email) {
            vm.addStaff(email, role) { email = "" }
        }
    }
}
