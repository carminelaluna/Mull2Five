package it.mull2five.app.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.unit.dp

/** Il martelletto di chi arbitra: "gavel" delle icone Material (Apache-2.0). Sta nella raccolta estesa, che peserebbe molto di più. */
val Gavel: ImageVector = ImageVector.Builder("Gavel", 24.dp, 24.dp, 24f, 24f).addPath(
    addPathNodes(
        "M1,21h12v2H1z M5.245,8.07l2.83,-2.827 14.14,14.142 -2.828,2.828z " +
            "M12.317,1l5.657,5.656 -2.83,2.83 -5.654,-5.66z M3.825,9.485l5.657,5.657 -2.828,2.828 -5.657,-5.657z",
    ),
    fill = SolidColor(Color.Black),
).build()
