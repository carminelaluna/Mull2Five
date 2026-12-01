package it.mull2five.app.ui.discover

import android.graphics.BitmapFactory
import android.util.LruCache
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import it.mull2five.app.R
import it.mull2five.app.data.ArchiveMatchups
import it.mull2five.app.data.MatchupCell
import it.mull2five.app.ui.LocalContainer
import it.mull2five.app.ui.Panel
import it.mull2five.app.ui.theme.Brand
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlin.math.abs
import kotlin.math.roundToInt

// ── L'immagine di una carta ───────────────────────────────────────────────

/** Le immagini già scaricate: riaprire la stessa carta non la riscarica. */
private val images = LruCache<String, ImageBitmap>(24)

/**
 * La carta grande, toccando il suo nome nel Metagame: sul telefono è il
 * passaggio del mouse del sito (card-preview.js). Si chiude toccando ovunque.
 */
@Composable
fun CardImageDialog(name: String, url: String, onDismiss: () -> Unit) {
    Dialog(onDismissRequest = onDismiss) {
        Box(
            Modifier.fillMaxWidth().aspectRatio(CARD_RATIO).clickable(onClick = onDismiss),
            contentAlignment = Alignment.Center,
        ) {
            RemoteImage(url, name, Modifier.fillMaxWidth().aspectRatio(CARD_RATIO).clip(RoundedCornerShape(16.dp)))
        }
    }
}

/** Larghezza su altezza di una carta Magic (488 × 680, la "normal" di Scryfall). */
private const val CARD_RATIO = 488f / 680f

@Composable
private fun RemoteImage(url: String, description: String, modifier: Modifier) {
    val c = LocalContainer.current
    var bitmap by remember(url) { mutableStateOf(images.get(url)) }
    var failed by remember(url) { mutableStateOf(false) }
    LaunchedEffect(url) {
        if (bitmap != null) return@LaunchedEffect
        val decoded = c.attempt { c.api.image(url) }.getOrNull()?.let { bytes ->
            withContext(Dispatchers.Default) { BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap() }
        }
        if (decoded != null) {
            images.put(url, decoded)
            bitmap = decoded
        } else {
            failed = true
        }
    }
    Box(modifier.background(Brand.Panel), contentAlignment = Alignment.Center) {
        val shown = bitmap
        when {
            shown != null -> Image(shown, contentDescription = description, modifier = Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
            failed -> Text(
                stringResource(R.string.card_image_failed, description),
                textAlign = TextAlign.Center,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(24.dp),
            )
            else -> CircularProgressIndicator()
        }
    }
}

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
