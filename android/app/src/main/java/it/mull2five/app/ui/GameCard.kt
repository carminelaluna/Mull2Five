package it.mull2five.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.indication
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.ripple
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import it.mull2five.app.ui.theme.Brand
import it.mull2five.app.ui.theme.bigNumber

private val CardShape = RoundedCornerShape(16.dp)

/**
 * La carta del sito (`.tile`): a sinistra un numero grande nel suo colore — il giorno di
 * un torneo, quanti ne ha un negozio o un circuito — e in basso a destra un riquadro
 * dello stesso colore, che sporge di poco.
 */
@Composable
fun GameCard(
    number: String,
    beside: List<String>,
    name: String,
    color: Color,
    onClick: () -> Unit,
    cost: String = "",
    kind: String = "",
    text: String = "",
    note: String = "",
    noteColor: Color = Brand.Muted,
    box: String = "",
    footer: (@Composable () -> Unit)? = null,
) {
    // Con i caratteri grandi del telefono anche la colonna del numero si allarga.
    val column = 102.dp * LocalDensity.current.fontScale.coerceIn(1f, 1.35f)
    val touch = remember { MutableInteractionSource() }
    Box(Modifier.fillMaxWidth().clickable(touch, indication = null, role = Role.Button, onClick = onClick)) {
        // Il fondo sta a parte: il riquadro in basso esce dalla carta, e un ritaglio lo taglierebbe.
        Box(Modifier.matchParentSize().clip(CardShape).background(Brand.Panel).indication(touch, ripple()))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.width(column).padding(start = 15.dp, top = 14.dp, bottom = 14.dp)) {
                Text(number, style = bigNumber(if (number.length > 2) 40.sp else 54.sp), color = color, maxLines = 1, softWrap = false)
                Spacer(Modifier.height(8.dp))
                beside.forEach { Text(it, style = MaterialTheme.typography.labelLarge, color = Brand.Ink) }
            }
            Column(Modifier.weight(1f).padding(top = 13.dp, bottom = 12.dp)) {
                Row(Modifier.padding(end = 15.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(name, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium, maxLines = 3, overflow = TextOverflow.Ellipsis)
                    if (cost.isNotEmpty()) Text(cost, style = MaterialTheme.typography.titleMedium, maxLines = 1)
                }
                if (kind.isNotBlank()) {
                    Text(kind, Modifier.padding(top = 5.dp, end = 15.dp), style = MaterialTheme.typography.labelLarge)
                }
                if (text.isNotBlank() || note.isNotBlank() || box.isNotEmpty()) {
                    Row(Modifier.padding(top = 5.dp), verticalAlignment = Alignment.Bottom) {
                        Column(Modifier.weight(1f).padding(end = 10.dp)) {
                            if (text.isNotBlank()) {
                                Text(text, style = MaterialTheme.typography.bodyMedium, color = Brand.Muted, maxLines = 3, overflow = TextOverflow.Ellipsis)
                            }
                            if (note.isNotBlank()) Text(note, style = MaterialTheme.typography.bodyMedium, color = noteColor)
                        }
                        if (box.isNotEmpty()) {
                            Text(
                                box,
                                Modifier.offset(x = 5.dp).background(color, RoundedCornerShape(8.dp)).padding(horizontal = 10.dp, vertical = 4.dp),
                                style = MaterialTheme.typography.titleMedium,
                                color = Brand.Bg,
                                maxLines = 1,
                            )
                        }
                    }
                }
                if (footer != null) Box(Modifier.padding(top = 10.dp, end = 15.dp)) { footer() }
            }
        }
    }
}
