package it.mull2five.app.ui

import android.graphics.BitmapFactory
import android.util.LruCache
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import it.mull2five.app.R
import it.mull2five.app.data.CardInfo
import it.mull2five.app.data.DeckLines
import it.mull2five.app.data.scryfallUrl
import it.mull2five.app.ui.theme.Brand
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Larghezza su altezza di una carta Magic (488 × 680, la "normal" di Scryfall). */
private const val CARD_RATIO = 488f / 680f
private const val CARDS_PER_ROW = 3

/** Il massimo di /cards/lookup (CardLookupIn). */
private const val LOOKUP_BATCH = 250

// ── L'immagine di una carta ───────────────────────────────────────────────

/** Le immagini già scaricate: riaprire la stessa lista non le riscarica. Contano
 *  i byte, perché una carta piccola ne pesa un decimo di una grande. */
private val images = object : LruCache<String, ImageBitmap>(24 * 1024 * 1024) {
    override fun sizeOf(key: String, value: ImageBitmap) = value.width * value.height * 4
}

/** Un'immagine da Scryfall. Finché non arriva, e se non arriva, c'è il nome. */
@Composable
private fun CardImage(url: String, name: String, modifier: Modifier) {
    val c = LocalContainer.current
    var bitmap by remember(url) { mutableStateOf(if (url.isBlank()) null else images.get(url)) }
    LaunchedEffect(url) {
        if (url.isBlank() || bitmap != null) return@LaunchedEffect
        bitmap = c.attempt { c.api.image(url) }.getOrNull()?.let { bytes ->
            withContext(Dispatchers.Default) { BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap() }
        }?.also { images.put(url, it) }
    }
    Box(modifier.background(Brand.Panel2), contentAlignment = Alignment.Center) {
        val shown = bitmap
        if (shown != null) {
            Image(shown, contentDescription = name, modifier = Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
        } else {
            Text(name, textAlign = TextAlign.Center, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(8.dp))
        }
    }
}

/**
 * La carta grande, toccandola in una lista o nel Metagame, col link alla sua
 * pagina su Scryfall. Si chiude toccando la carta o fuori.
 */
@Composable
fun CardImageDialog(name: String, card: CardInfo?, onDismiss: () -> Unit) {
    val openInTab = rememberOpenInTab()
    Dialog(onDismissRequest = onDismiss) {
        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
            CardImage(
                card?.image.orEmpty(), name,
                Modifier.fillMaxWidth().aspectRatio(CARD_RATIO).clip(RoundedCornerShape(16.dp)).clickable(onClick = onDismiss),
            )
            Button(onClick = { openInTab(scryfallUrl(name, card)) }) { Text(stringResource(R.string.card_open_scryfall)) }
        }
    }
}

// ── Una lista ─────────────────────────────────────────────────────────────

/**
 * Una lista consegnata, come sul sito (frontend/js/deck-view.js): le immagini
 * delle carte col numero di copie, o il testo. Toccando una carta la si vede
 * grande, e da lì si apre su Scryfall. Senza rete o senza Scryfall restano i nomi.
 */
@Composable
fun DeckView(raw: String, modifier: Modifier = Modifier) {
    val c = LocalContainer.current
    val deck = remember(raw) { DeckLines.parse(raw).let { DeckLines.Deck(DeckLines.merge(it.main), DeckLines.merge(it.side)) } }
    if (deck.main.isEmpty() && deck.side.isEmpty()) {
        DeckText(raw, modifier)   // nessuna riga "4 Nome": si mostra com'è scritta
        return
    }
    var info by remember(raw) { mutableStateOf<Map<String, CardInfo>>(emptyMap()) }
    var asText by rememberSaveable { mutableStateOf(false) }
    var open by remember(raw) { mutableStateOf<String?>(null) }
    LaunchedEffect(raw) {
        (deck.main + deck.side).map { it.name }.distinct().chunked(LOOKUP_BATCH).forEach { names ->
            c.attempt { c.api.lookupCards(names) }.onSuccess { cards -> info = info + cards.associateBy { it.query.lowercase() } }
        }
    }
    open?.let { name ->
        CardImageDialog(name, info[name.lowercase()], onDismiss = { open = null })
    }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = !asText, onClick = { asText = false }, label = { Text(stringResource(R.string.deck_as_images)) })
            FilterChip(selected = asText, onClick = { asText = true }, label = { Text(stringResource(R.string.deck_as_text)) })
        }
        listOf(R.string.deck_main to deck.main, R.string.deck_side to deck.side).forEach { (title, cards) ->
            if (cards.isEmpty()) return@forEach
            Text(
                "${stringResource(title)} (${cards.sumOf { it.quantity }})",
                style = MaterialTheme.typography.labelLarge,
                color = Brand.Accent,
            )
            if (asText) CardNames(cards) { open = it } else CardGrid(cards, info) { open = it }
        }
    }
}

@Composable
private fun CardNames(cards: List<DeckLines.Card>, onCard: (String) -> Unit) {
    Panel(color = Brand.Panel2) {
        Column {
            cards.forEach { card ->
                Row(Modifier.fillMaxWidth().clickable { onCard(card.name) }.padding(vertical = 6.dp)) {
                    Text("${card.quantity}", Modifier.width(32.dp), color = Brand.Accent, fontWeight = FontWeight.Bold)
                    Text(card.name, Modifier.weight(1f))
                }
            }
        }
    }
}

@Composable
private fun CardGrid(cards: List<DeckLines.Card>, info: Map<String, CardInfo>, onCard: (String) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        cards.chunked(CARDS_PER_ROW).forEach { row ->
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                row.forEach { card ->
                    val found = info[card.name.lowercase()]
                    Box(Modifier.weight(1f).aspectRatio(CARD_RATIO).clip(RoundedCornerShape(8.dp)).clickable { onCard(card.name) }) {
                        CardImage(found?.run { imageSmall.ifBlank { image } }.orEmpty(), card.name, Modifier.fillMaxSize())
                        Text(
                            "${card.quantity}",
                            color = Color.White,
                            fontWeight = FontWeight.Bold,
                            style = MaterialTheme.typography.labelMedium,
                            modifier = Modifier.align(Alignment.TopEnd).padding(4.dp)
                                .background(Color.Black.copy(alpha = 0.78f), RoundedCornerShape(50))
                                .padding(horizontal = 8.dp, vertical = 2.dp),
                        )
                    }
                }
                repeat(CARDS_PER_ROW - row.size) { Spacer(Modifier.weight(1f)) }
            }
        }
    }
}
