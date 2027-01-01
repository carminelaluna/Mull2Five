package it.mull2five.app.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import it.mull2five.app.R
import it.mull2five.app.data.Pairing
import it.mull2five.app.data.ResultIn
import it.mull2five.app.ui.theme.Brand

/** Un risultato in parole: "2 – 1", o "Vince Anna" in tre o in quattro. Con `mySeat` dice "Hai vinto" a chi ha vinto. */
@Composable
fun resultText(p: Pairing, result: ResultIn, mySeat: Int = 0): String = when (val seat = result.winnerSeat) {
    null -> "${result.matchWinsA} – ${result.matchWinsB}"
    0 -> stringResource(R.string.result_draw)
    mySeat -> stringResource(R.string.result_won)
    else -> stringResource(R.string.result_wins, p.seated.getOrNull(seat - 1)?.name.orEmpty())
}

/** I nomi di un tavolo, uno per riga: in tre o in quattro chi ha vinto è in evidenza e chi ha perso a tavolino è barrato. */
@Composable
fun SeatNames(p: Pairing, mine: Int = 0) {
    p.seated.forEachIndexed { index, seat ->
        val won = p.isMultiplayer && p.winnerSeat == index + 1
        Text(
            seat.name,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            fontWeight = if (won || (mine != 0 && seat.registrationId == mine)) FontWeight.Bold else null,
            color = if (won) Brand.Accent else MaterialTheme.colorScheme.onSurface,
            textDecoration = if (index + 1 in p.lostSeats) TextDecoration.LineThrough else null,
        )
    }
    if (p.seated.size == 1) Text(stringResource(R.string.round_bye), maxLines = 1)
}
