package it.mull2five.app.ui.discover

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import it.mull2five.app.R
import it.mull2five.app.data.ArchiveMatchups
import it.mull2five.app.data.MatchupCell
import it.mull2five.app.ui.Panel
import it.mull2five.app.ui.theme.Brand
import kotlin.math.abs
import kotlin.math.roundToInt

// ── La matrice dei matchup ────────────────────────────────────────────────

private val ROW_HEIGHT = 44.dp
private val HEAD_HEIGHT = 22.dp
private val CELL_WIDTH = 54.dp

/**
 * La matrice dei matchup, come su MTGTop8 e sul sito (decklists.js): le
 * vittorie dell'archetipo in riga contro quello in colonna. Sul telefono le
 * colonne sono numerate come le righe, e scorrono di lato; i nomi restano fermi.
 */
@Composable
fun MatchupPanel(m: ArchiveMatchups) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val cells = remember(m) { m.cells.associateBy { it.archetype to it.opponent } }
    Panel {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(stringResource(R.string.archive_matchups_title), style = MaterialTheme.typography.titleMedium)
            Text(
                pluralStringResource(R.plurals.archive_matchups_count, m.matches, m.matches),
                style = MaterialTheme.typography.bodySmall,
                color = muted,
            )
            Row(Modifier.padding(top = 4.dp)) {
                Column(Modifier.width(128.dp)) {
                    Box(Modifier.height(HEAD_HEIGHT))
                    m.archetypes.forEachIndexed { i, name ->
                        Box(Modifier.height(ROW_HEIGHT).padding(top = 2.dp), contentAlignment = Alignment.CenterStart) {
                            Text(
                                "${i + 1}. $name",
                                style = MaterialTheme.typography.bodySmall,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                                modifier = Modifier.padding(end = 6.dp),
                            )
                        }
                    }
                }
                Column(Modifier.horizontalScroll(rememberScrollState())) {
                    Row(Modifier.height(HEAD_HEIGHT)) {
                        m.archetypes.indices.forEach { i ->
                            Text(
                                "${i + 1}",
                                style = MaterialTheme.typography.labelSmall,
                                color = muted,
                                textAlign = TextAlign.Center,
                                modifier = Modifier.width(CELL_WIDTH).padding(horizontal = 1.dp),
                            )
                        }
                    }
                    m.archetypes.forEach { row ->
                        Row(Modifier.height(ROW_HEIGHT).padding(top = 2.dp)) {
                            m.archetypes.forEach { col ->
                                MatchupBox(if (row == col) null else cells[row to col], mirror = row == col)
                            }
                        }
                    }
                }
            }
            Text(stringResource(R.string.archive_matchups_note), style = MaterialTheme.typography.bodySmall, color = muted)
        }
    }
}

@Composable
private fun MatchupBox(cell: MatchupCell?, mirror: Boolean) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Box(
        Modifier.padding(horizontal = 1.dp).size(CELL_WIDTH - 2.dp, ROW_HEIGHT - 2.dp)
            .background(cell?.let { matchupColor(it.winRate) } ?: Color.White.copy(alpha = 0.03f), RoundedCornerShape(6.dp)),
        contentAlignment = Alignment.Center,
    ) {
        when {
            mirror -> Text("—", color = muted)
            cell != null -> Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text("${cell.winRate.roundToInt()}%", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Bold)
                Text(
                    listOf(cell.wins, cell.losses, cell.draws).let { if (cell.draws == 0) it.dropLast(1) else it }.joinToString("-"),
                    style = MaterialTheme.typography.labelSmall,
                    color = muted,
                )
            }
        }
    }
}

/** Verde se l'archetipo in riga vince più della metà, rosso se perde; più pieno quanto più si allontana dal 50%. */
private fun matchupColor(rate: Double): Color {
    val alpha = (0.1 + abs(rate - 50).coerceAtMost(50.0) / 50 * 0.45).toFloat()
    return when {
        rate > 50 -> Color(0xFF7BD66F).copy(alpha = alpha)
        rate < 50 -> Color(0xFFEF6A5E).copy(alpha = alpha)
        else -> Color.White.copy(alpha = 0.08f)
    }
}
