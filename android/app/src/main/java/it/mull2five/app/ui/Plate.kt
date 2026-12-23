package it.mull2five.app.ui

import androidx.annotation.StringRes
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.Surface
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.layout
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import it.mull2five.app.R
import it.mull2five.app.ui.theme.Brand
import it.mull2five.app.ui.theme.LocalSuit
import it.mull2five.app.ui.theme.OnPlate

/**
 * La barra col titolo, sul colore della sua parte (`.plate` del sito). Senza colore
 * — la gestione di un torneo — resta nera. Le schede in basso hanno il titolo grande.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PlateBar(
    title: String,
    onBack: (() -> Unit)? = null,
    actions: @Composable RowScope.() -> Unit = {},
) {
    val color = LocalSuit.current?.color ?: Brand.Bg
    OnPlate {
        TopAppBar(
            title = {
                Text(
                    title,
                    style = if (onBack == null) MaterialTheme.typography.headlineMedium else MaterialTheme.typography.titleLarge,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            },
            navigationIcon = {
                if (onBack != null) {
                    IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, stringResource(R.string.back)) }
                }
            },
            actions = actions,
            colors = TopAppBarDefaults.topAppBarColors(
                containerColor = color,
                scrolledContainerColor = color,
                titleContentColor = MaterialTheme.colorScheme.onSurface,
                navigationIconContentColor = MaterialTheme.colorScheme.onSurface,
                actionIconContentColor = MaterialTheme.colorScheme.onSurface,
            ),
        )
    }
}

/**
 * La testa di una pagina: continua la barra e scorre col contenuto. [hang] è il
 * riquadro bianco a cavallo del bordo (gli iscritti sui posti): chi lo usa lascia
 * sotto un po' di spazio in più.
 */
@Composable
fun Plate(
    title: String,
    modifier: Modifier = Modifier,
    eyebrow: String = "",
    hang: String = "",
    content: @Composable ColumnScope.() -> Unit = {},
) {
    OnPlate {
        Box(modifier.fillMaxWidth()) {
            Column(
                Modifier.fillMaxWidth().background(LocalSuit.current?.color ?: Brand.Bg)
                    .padding(start = 16.dp, end = 16.dp, top = 4.dp, bottom = if (hang.isEmpty()) 20.dp else 38.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                if (eyebrow.isNotBlank()) Text(eyebrow, style = MaterialTheme.typography.titleSmall)
                PlateTitle(title)
                content()
            }
            if (hang.isNotEmpty()) {
                Surface(
                    color = Brand.Ink,
                    contentColor = Brand.Bg,
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.align(Alignment.BottomStart).padding(start = 16.dp).offset(y = 20.dp),
                ) {
                    Text(hang, Modifier.padding(horizontal = 14.dp, vertical = 9.dp), style = MaterialTheme.typography.titleMedium)
                }
            }
        }
    }
}

/** Una parola lunga resta intera: piuttosto il titolo è più piccolo. */
@Composable
private fun PlateTitle(text: String) {
    val size = when (text.split(' ', '-', '/').maxOf { it.length }) {
        in 0..12 -> 38.sp
        in 13..16 -> 30.sp
        else -> 23.sp
    }
    Text(text, style = MaterialTheme.typography.headlineLarge.copy(fontSize = size, lineHeight = size * 1.02f))
}

/** Le schede di una pagina, attaccate alla barra e sullo stesso colore. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PlateTabs(@StringRes labels: List<Int>, selected: Int, onSelect: (Int) -> Unit) {
    OnPlate {
        PrimaryTabRow(
            selectedTabIndex = selected,
            containerColor = LocalSuit.current?.color ?: Brand.Bg,
            contentColor = MaterialTheme.colorScheme.onSurface,
            divider = {},
        ) {
            labels.forEachIndexed { index, label ->
                Tab(
                    selected = selected == index,
                    onClick = { onSelect(index) },
                    text = { Text(stringResource(label), maxLines = 1, overflow = TextOverflow.Ellipsis) },
                    selectedContentColor = MaterialTheme.colorScheme.onSurface,
                    unselectedContentColor = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

/** Da bordo a bordo e fino alla barra, dentro un contenuto che ha [side] di margine. */
fun Modifier.bleed(side: Dp = 16.dp) = layout { measurable, constraints ->
    val s = side.roundToPx()
    val wide = constraints.maxWidth + 2 * s
    val placeable = measurable.measure(constraints.copy(minWidth = wide, maxWidth = wide))
    layout(constraints.maxWidth, (placeable.height - s).coerceAtLeast(0)) { placeable.place(-s, -s) }
}
