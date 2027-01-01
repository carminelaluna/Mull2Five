package it.mull2five.app.ui.profile

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import it.mull2five.app.R
import it.mull2five.app.data.ApiException
import it.mull2five.app.data.Breakdown
import it.mull2five.app.data.Elo
import it.mull2five.app.data.Formats
import it.mull2five.app.data.HistoryRow
import it.mull2five.app.data.PlayerProfile
import it.mull2five.app.ui.Badge
import it.mull2five.app.ui.Load
import it.mull2five.app.ui.Loaded
import it.mull2five.app.ui.LocalContainer
import it.mull2five.app.ui.Panel
import it.mull2five.app.ui.Plate
import it.mull2five.app.ui.SectionTitle
import it.mull2five.app.ui.ShareButton
import it.mull2five.app.ui.SoftButton
import it.mull2five.app.ui.Stat
import it.mull2five.app.ui.SubScreen
import it.mull2five.app.ui.Tone
import it.mull2five.app.ui.discover.percent
import it.mull2five.app.ui.events.eventTypeLabel
import it.mull2five.app.ui.rememberLoad
import it.mull2five.app.ui.theme.Brand
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope

/**
 * Le proprie statistiche, come le vede chi apre il profilo pubblico
 * (player.html): totali, record per formato e per archetipo, i tornei giocati.
 */
@Composable
fun StatsScreen(onBack: () -> Unit, onTournament: (id: Int, completed: Boolean) -> Unit) =
    ProfileStats(publicId = null, onBack, onTournament)

/** Il profilo pubblico di un altro giocatore, aperto dal Metagame: lo stesso di player.html. */
@Composable
fun PlayerScreen(publicId: String, onBack: () -> Unit, onTournament: (id: Int, completed: Boolean) -> Unit) =
    ProfileStats(publicId, onBack, onTournament)

/** Il profilo e, solo sul proprio, l'Elo: un suo guasto non toglie il resto. */
private class StatsPage(val profile: PlayerProfile, val elo: Result<Elo?>?)

/** Nullo se non c'è niente da leggere: nessuna partita, o il profilo di un figlio (il server dice 404). */
internal suspend fun askElo(load: suspend () -> Elo): Result<Elo?> = try {
    Result.success(load().takeIf { it.games > 0 })
} catch (e: ApiException) {
    if (e.status == 404) Result.success(null) else Result.failure(e)
}

/** `publicId` nullo: il proprio profilo, con la nota su come lo vedono gli altri. */
@Composable
private fun ProfileStats(publicId: String?, onBack: () -> Unit, onTournament: (id: Int, completed: Boolean) -> Unit) {
    val vm = rememberLoad(publicId?.let { "giocatore-$it" } ?: "statistiche") { c ->
        coroutineScope {
            val elo = if (publicId == null) async { askElo { c.api.myElo() } } else null
            StatsPage(c.api.player(publicId ?: c.api.me().publicId), elo?.await())
        }
    }
    val c = LocalContainer.current
    val shared = (vm.state as? Load.Ready)?.value?.profile?.publicId.orEmpty()
    SubScreen(
        stringResource(if (publicId == null) R.string.stats_title else R.string.player_profile),
        onBack,
        plain = true,
        actions = { if (shared.isNotBlank()) ShareButton("${c.siteUrl}/player.html?p=$shared") },
    ) { padding ->
        Loaded(vm.state, vm::load, Modifier.padding(padding)) { page ->
            val p = page.profile
            val played = p.wins + p.draws + p.losses
            LazyColumn(
                Modifier.padding(padding).fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                item(key = "testa") {
                    Plate(p.displayName) {
                        if (publicId == null) Text(stringResource(R.string.stats_public_note), style = MaterialTheme.typography.bodyMedium)
                    }
                }
                page.elo?.let { elo ->
                    elo.onSuccess { mine -> mine?.let { item(key = "elo") { EloBox(it) } } }
                    elo.onFailure { item(key = "elo") { EloFailed(it.message.orEmpty(), vm::load) } }
                }
                item(key = "totali") {
                    Row(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Stat("${p.tournamentsPlayed}", stringResource(R.string.stats_tournaments), Modifier.weight(1f))
                        Stat("${p.totalPoints}", stringResource(R.string.standings_points), Modifier.weight(1f))
                    }
                }
                item(key = "record") {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Stat("${p.wins}/${p.losses}/${p.draws}", stringResource(R.string.record_header), Modifier.weight(1f))
                        Stat(
                            if (played > 0) percent(p.wins * 100.0 / played) else "–",
                            stringResource(R.string.results_win_rate),
                            Modifier.weight(1f),
                        )
                    }
                }
                if (p.byFormat.isNotEmpty()) {
                    item(key = "formati-titolo") { SectionTitle(stringResource(R.string.stats_by_format)) }
                    item(key = "formati") { BreakdownTable(p.byFormat) }
                }
                if (p.byArchetype.isNotEmpty()) {
                    item(key = "archetipi-titolo") { SectionTitle(stringResource(R.string.stats_by_archetype)) }
                    item(key = "archetipi") { BreakdownTable(p.byArchetype) }
                }
                item(key = "storico-titolo") { SectionTitle(stringResource(R.string.stats_history)) }
                if (p.rows.isEmpty()) {
                    item(key = "storico-vuoto") {
                        Text(stringResource(R.string.stats_no_history), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                itemsIndexed(p.rows.sortedByDescending { it.startsOn }) { _, row ->
                    HistoryCard(row, onClick = { onTournament(row.tournamentId, row.status == "completed") })
                }
            }
        }
    }
}

/** «Il tuo Elo», come in `js/my-elo.js`. */
@Composable
private fun EloBox(elo: Elo) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SectionTitle(stringResource(R.string.elo_title))
        if (elo.rating == null) {
            Text(pluralStringResource(R.plurals.elo_to_go, elo.gamesToGo, elo.gamesToGo))
        } else {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Stat(
                    "${elo.rating}",
                    stringResource(if (elo.provisional) R.string.elo_provisional else R.string.elo_score),
                    Modifier.weight(1f),
                )
                Stat("${elo.games}", stringResource(R.string.elo_matches), Modifier.weight(1f))
            }
        }
        Text(
            stringResource(R.string.elo_note),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun EloFailed(message: String, onRetry: () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SectionTitle(stringResource(R.string.elo_title))
        Text(message, color = MaterialTheme.colorScheme.onSurfaceVariant)
        SoftButton(onClick = onRetry) { Text(stringResource(R.string.retry)) }
    }
}

/** Il record per formato o per archetipo. */
@Composable
private fun BreakdownTable(rows: List<Breakdown>) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Panel {
        Column {
            rows.forEachIndexed { index, b ->
                if (index > 0) HorizontalDivider(color = Brand.Line)
                Row(Modifier.padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f).padding(end = 10.dp)) {
                        Text(b.label.ifBlank { stringResource(R.string.archive_no_archetype) }, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(pluralStringResource(R.plurals.circuit_row_tournaments, b.tournaments, b.tournaments), style = MaterialTheme.typography.bodySmall, color = muted)
                    }
                    Text("${b.wins}/${b.losses}/${b.draws}", Modifier.width(72.dp), color = muted)
                    Text(percent(b.winRate), Modifier.width(64.dp), fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun HistoryCard(row: HistoryRow, onClick: () -> Unit) {
    Surface(
        color = Brand.Panel,
        shape = RoundedCornerShape(16.dp),
        modifier = Modifier.fillMaxWidth().clickable(onClick = onClick),
    ) {
        Column(Modifier.padding(14.dp)) {
            Text(row.tournamentName, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text(
                listOf(Formats.date(row.startsOn), row.format).filter { it.isNotBlank() }.joinToString(" · "),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(8.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                row.placement?.let { Badge("#$it", if (it <= 8) Tone.Accent else Tone.Neutral) }
                if (row.record.isNotBlank()) Badge(row.record)
                Badge(pluralStringResource(R.plurals.results_points, row.points, row.points))
                if (row.eventType != "locals") Badge(eventTypeLabel(row.eventType))
                if (row.invited) Badge(stringResource(R.string.stats_invited), Tone.Ok)
            }
        }
    }
}
