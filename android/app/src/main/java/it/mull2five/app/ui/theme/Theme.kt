package it.mull2five.app.ui.theme

import android.content.res.Configuration
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineHeightStyle
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import it.mull2five.app.R

/** I colori del sito (frontend/styles.css, :root): scuro, con il lime come accento. */
object Brand {
    val Bg = Color(0xFF0D0D0F)
    val Panel = Color(0xFF16161A)
    val Panel2 = Color(0xFF1F1F25)
    val Ink = Color(0xFFFFFFFF)
    val Muted = Color(0xFF9A9AA5)
    val Soft = Color(0xFF6A6A75)
    val Line = Color(0xFF2A2A31)
    val Accent = Color(0xFFC6FF3D)
    val AccentDim = Color(0xFF2A3312)
    val Teal = Color(0xFF35C7BF)
    val Green = Color(0xFF7BD66F)
    val Warn = Color(0xFFE8A13C)
    val Danger = Color(0xFFEF6A5E)
}

/** Il colore di ogni parte (`data-suit` del sito): riempie la barra col titolo e la scheda accesa. */
enum class Suit(val color: Color) {
    Play(Brand.Accent),
    Meta(Brand.Teal),
    Series(Brand.Warn),
    Shops(Brand.Green),
    Me(Brand.Ink),
}

/** Il colore della schermata: null dove si lavora (la gestione), che resta nera. */
val LocalSuit = staticCompositionLocalOf<Suit?> { null }

/** Siamo sopra una piastra colorata: lì testi e pulsanti sono neri. */
val LocalOnPlate = staticCompositionLocalOf { false }

private val colors = darkColorScheme(
    primary = Brand.Accent,
    onPrimary = Brand.Bg,
    primaryContainer = Brand.AccentDim,
    onPrimaryContainer = Brand.Accent,
    secondary = Brand.Teal,
    onSecondary = Brand.Bg,
    secondaryContainer = Brand.AccentDim,
    onSecondaryContainer = Brand.Accent,
    tertiary = Brand.Teal,
    background = Brand.Bg,
    onBackground = Brand.Ink,
    surface = Brand.Bg,
    onSurface = Brand.Ink,
    surfaceVariant = Brand.Panel2,
    onSurfaceVariant = Brand.Muted,
    surfaceContainerLowest = Brand.Bg,
    surfaceContainerLow = Brand.Panel,
    surfaceContainer = Brand.Panel,
    surfaceContainerHigh = Brand.Panel2,
    surfaceContainerHighest = Brand.Panel2,
    outline = Brand.Soft,
    outlineVariant = Brand.Line,
    error = Brand.Danger,
    onError = Brand.Bg,
)

/**
 * Archivo, lo stesso font del sito: un file solo per tutti i pesi. È quello di
 * frontend/public/fonts passato da woff2 a ttf, che Android non legge il primo.
 */
@OptIn(ExperimentalTextApi::class)
private fun archivo(weight: FontWeight, drawn: Int = weight.weight) =
    Font(R.font.archivo, weight, variationSettings = FontVariation.Settings(FontVariation.weight(drawn)))

private val Archivo = FontFamily(
    archivo(FontWeight.Normal),
    archivo(FontWeight.Medium),
    archivo(FontWeight.SemiBold, 650),
    archivo(FontWeight.Bold, 720),
    archivo(FontWeight.ExtraBold, 820),
)

private fun TextStyle.archivo(weight: FontWeight, spacing: Double = 0.0) =
    copy(fontFamily = Archivo, fontWeight = weight, letterSpacing = spacing.em)

private val base = Typography()
private val typography = Typography(
    headlineLarge = base.headlineLarge.archivo(FontWeight.ExtraBold, -0.035),
    headlineMedium = base.headlineMedium.copy(fontSize = 30.sp, lineHeight = 34.sp).archivo(FontWeight.ExtraBold, -0.035),
    headlineSmall = base.headlineSmall.copy(lineHeight = 28.sp).archivo(FontWeight.ExtraBold, -0.03),
    titleLarge = base.titleLarge.copy(fontSize = 21.sp, lineHeight = 25.sp).archivo(FontWeight.Bold, -0.018),
    titleMedium = base.titleMedium.copy(fontSize = 17.sp, lineHeight = 21.sp).archivo(FontWeight.Bold, -0.01),
    titleSmall = base.titleSmall.copy(fontSize = 15.sp).archivo(FontWeight.SemiBold),
    bodyLarge = base.bodyLarge.archivo(FontWeight.Normal),
    bodyMedium = base.bodyMedium.copy(lineHeight = 19.sp).archivo(FontWeight.Normal),
    bodySmall = base.bodySmall.copy(fontSize = 13.sp, lineHeight = 17.sp).archivo(FontWeight.Normal),
    labelLarge = base.labelLarge.copy(lineHeight = 18.sp).archivo(FontWeight.SemiBold),
    labelMedium = base.labelMedium.archivo(FontWeight.SemiBold),
    labelSmall = base.labelSmall.copy(fontSize = 12.sp).archivo(FontWeight.Medium),
)

/** Le cifre grandi delle carte: alte quanto le cifre, senza l'aria sopra e sotto. */
fun bigNumber(size: TextUnit) = TextStyle(
    fontFamily = Archivo,
    fontWeight = FontWeight.ExtraBold,
    fontSize = size,
    lineHeight = size * 0.78f,
    letterSpacing = (-0.06).em,
    fontFeatureSettings = "tnum",
    lineHeightStyle = LineHeightStyle(LineHeightStyle.Alignment.Center, LineHeightStyle.Trim.None),
)

private val shapes = Shapes(
    extraSmall = RoundedCornerShape(10.dp),
    small = RoundedCornerShape(10.dp),
    medium = RoundedCornerShape(12.dp),
    large = RoundedCornerShape(16.dp),
    extraLarge = RoundedCornerShape(20.dp),
)

@Composable
fun Mull2FiveTheme(content: @Composable () -> Unit) {
    // L'app è sempre scura, il telefono no: senza dirlo, i fogli che salgono dal
    // basso scrivono ora e batteria in nero su nero.
    val phone = LocalConfiguration.current
    val night = remember(phone) {
        Configuration(phone).apply {
            uiMode = (uiMode and Configuration.UI_MODE_NIGHT_MASK.inv()) or Configuration.UI_MODE_NIGHT_YES
        }
    }
    CompositionLocalProvider(LocalConfiguration provides night) {
        MaterialTheme(colorScheme = colors, typography = typography, shapes = shapes, content = content)
    }
}

/** Sul colore pieno i ruoli si rovesciano: nero su colore, e i pulsanti il contrario. */
@Composable
fun OnPlate(content: @Composable () -> Unit) {
    val suit = LocalSuit.current?.color
    if (suit == null) {
        content()
        return
    }
    val black = Brand.Bg
    MaterialTheme(
        colorScheme = MaterialTheme.colorScheme.copy(
            primary = black,
            onPrimary = suit,
            background = suit,
            onBackground = black,
            surface = suit,
            onSurface = black,
            onSurfaceVariant = black.copy(alpha = 0.76f),
            outline = black.copy(alpha = 0.4f),
            outlineVariant = black.copy(alpha = 0.2f),
            error = Color(0xFF8E1B12),
            onError = Brand.Ink,
        ),
    ) {
        CompositionLocalProvider(LocalOnPlate provides true, LocalContentColor provides black, content = content)
    }
}
