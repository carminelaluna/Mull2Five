package it.mull2five.app.ui.manage

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import it.mull2five.app.R
import it.mull2five.app.data.Formats
import it.mull2five.app.data.Tournament
import it.mull2five.app.ui.Badge
import it.mull2five.app.ui.Loaded
import it.mull2five.app.ui.MessageBox
import it.mull2five.app.ui.SectionTitle
import it.mull2five.app.ui.SubScreen
import it.mull2five.app.ui.Tone
import it.mull2five.app.ui.rememberLoad
import it.mull2five.app.ui.theme.Brand
import java.time.LocalDate

/** Quanti giorni un torneo concluso resta nell'elenco: per correggere un risultato, non per lo storico. */
private const val RECENT_DAYS = 7L

/** Quelli che si possono ancora toccare dall'app: bozze, annullati e vecchi restano al sito. */
fun List<Tournament>.manageable(today: LocalDate = LocalDate.now()): List<Tournament> = filter {
    it.status == "published" || it.status == "running" ||
        (it.status == "completed" && it.startsOn >= today.minusDays(RECENT_DAYS).toString())
}

/** I tornei in cui si lavora: quelli del proprio negozio e quelli in cui si è nello staff. */
@Composable
fun ManageListScreen(onBack: () -> Unit, onOpen: (Int) -> Unit) {
    val vm = rememberLoad("gestione") { it.staffApi.workingTournaments().manageable() }
    LifecycleResumeEffect(vm) {
        vm.load()
        onPauseOrDispose { }
    }
    SubScreen(stringResource(R.string.manage_title), onBack) { padding ->
        Loaded(vm.state, onRetry = vm::load, modifier = Modifier.padding(padding)) { all ->
            if (all.isEmpty()) {
                MessageBox(stringResource(R.string.manage_empty), Modifier.padding(padding))
                return@Loaded
            }
            val groups = listOf(
                R.string.status_running to all.filter { it.status == "running" }.sortedBy { it.startsOn },
                R.string.status_published to all.filter { it.status == "published" }.sortedBy { it.startsOn },
                R.string.manage_recent to all.filter { it.status == "completed" }.sortedByDescending { it.startsOn },
            ).filter { it.second.isNotEmpty() }
            LazyColumn(
                contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
                modifier = Modifier.fillMaxSize().padding(padding),
            ) {
                groups.forEachIndexed { index, (title, tournaments) ->
                    item { SectionTitle(stringResource(title), if (index == 0) Modifier.padding(top = 0.dp) else Modifier) }
                    items(tournaments, key = { it.id }) { ManageCard(it, onClick = { onOpen(it.id) }) }
                }
            }
        }
    }
}

@Composable
internal fun ManageCard(t: Tournament, onClick: () -> Unit) {
    Surface(
        color = Brand.Panel,
        shape = RoundedCornerShape(16.dp),
        modifier = Modifier.fillMaxWidth().clickable(onClick = onClick),
    ) {
        Column(Modifier.padding(16.dp)) {
            Text(t.name, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
            val time = t.startTime?.let { " · $it" }.orEmpty()
            val where = t.organizationName.orEmpty()
            Text(
                Formats.date(t.startsOn) + time + if (where.isNotBlank()) " · $where" else "",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(Modifier.size(10.dp))
            Badge(
                pluralStringResource(R.plurals.event_players, t.registeredPlayers, t.registeredPlayers),
                if (t.status == "running") Tone.Ok else Tone.Neutral,
            )
        }
    }
}
