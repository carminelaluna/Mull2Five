package it.mull2five.app.ui

import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import it.mull2five.app.ui.theme.Brand
import it.mull2five.app.ui.theme.LocalOnPlate

/** L'angolo di pulsanti, filtri e campi (`--r-ctl` del sito). */
val ControlShape = RoundedCornerShape(10.dp)

/** Il pulsante che conta (`.primary`): lime sul nero, nero su una piastra. */
@Composable
fun MainButton(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    content: @Composable RowScope.() -> Unit,
) = Button(onClick, modifier.heightIn(min = 46.dp), enabled, shape = ControlShape, content = content)

/** L'altro pulsante (`.secondary`): si stacca col fondo, non con un bordo. */
@Composable
fun SoftButton(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    content: @Composable RowScope.() -> Unit,
) {
    val plate = LocalOnPlate.current
    val container = if (plate) Brand.Bg.copy(alpha = 0.13f) else Brand.Line
    val ink = if (plate) Brand.Bg else Brand.Ink
    Button(
        onClick,
        modifier.heightIn(min = 46.dp),
        enabled,
        shape = ControlShape,
        colors = ButtonDefaults.buttonColors(
            containerColor = container,
            contentColor = ink,
            disabledContainerColor = container.copy(alpha = container.alpha * 0.5f),
            disabledContentColor = ink.copy(alpha = 0.38f),
        ),
        content = content,
    )
}

/** Un filtro (`.chip`): quello scelto è bianco pieno. */
@Composable
fun Chip(
    selected: Boolean,
    onClick: () -> Unit,
    label: @Composable () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    leadingIcon: (@Composable () -> Unit)? = null,
    trailingIcon: (@Composable () -> Unit)? = null,
) = FilterChip(
    selected = selected,
    onClick = onClick,
    label = label,
    modifier = modifier.heightIn(min = 40.dp),
    enabled = enabled,
    leadingIcon = leadingIcon,
    trailingIcon = trailingIcon,
    shape = ControlShape,
    border = null,
    colors = FilterChipDefaults.filterChipColors(
        containerColor = Brand.Panel2,
        labelColor = Brand.Ink,
        iconColor = Brand.Muted,
        disabledContainerColor = Brand.Panel2.copy(alpha = 0.5f),
        selectedContainerColor = Brand.Ink,
        selectedLabelColor = Brand.Bg,
        selectedLeadingIconColor = Brand.Bg,
        selectedTrailingIconColor = Brand.Bg,
    ),
)
