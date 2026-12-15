package it.mull2five.app.ui.manage

import it.mull2five.app.R
import it.mull2five.app.data.Pairing
import it.mull2five.app.data.Round
import it.mull2five.app.data.Tournament
import it.mull2five.app.data.TournamentRole
import it.mull2five.app.data.bracketMatches
import it.mull2five.app.data.seats
import it.mull2five.app.data.toWarnAbout
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Rifare un turno: gli stessi casi del sito (frontend/tests/console-redo.test.js). */
class RedoRoundTest {
    private fun table(number: Int, a: Int, b: Int?, result: String = "", report: String = "") = Pairing(
        id = a * 100 + number, tableNumber = number, playerA = "G$a", playerARegistrationId = a,
        playerB = b?.let { "G$it" }, playerBRegistrationId = b, result = result, reportStatus = report,
    )

    private fun round(number: Int, vararg tables: Pairing, phase: String = "swiss", outdated: Boolean = false) =
        Round(id = number * 10, number = number, phase = phase, outdated = outdated, pairings = tables.toList())

    private fun managed(vararg rounds: Round, role: String = "organizer", status: String = "running") = Managed(
        Tournament(id = 1, name = "FNM", startsOn = "2026-12-15", status = status),
        TournamentRole(role), rounds.toList(), emptyList(), emptyList(), emptyList(),
    )

    private val played = round(1, table(1, 1, 2, "A"), table(2, 3, 4, "A"))

    @Test
    fun `si rifa solo l'ultimo turno, finche nessun tavolo ha un risultato`() {
        val open = round(2, table(1, 1, 3), table(2, 2, 4))
        assertEquals(open, managed(played, open).redoable)
        assertNull(managed(played, round(2, table(1, 1, 3, "A"), table(2, 2, 4))).redoable)
        assertNull(managed().redoable)
        // Il bye nasce già vinto, e il risultato segnato da un giocatore non è ancora un risultato.
        val unplayed = round(2, table(1, 1, 3, report = "pending"), table(2, 2, null, "A"))
        assertEquals(unplayed, managed(played, unplayed).redoable)
    }

    @Test
    fun `lo rifanno l'organizzatore e il capojudge, a torneo in corso`() {
        val open = round(2, table(1, 1, 3), table(2, 2, 4))
        assertEquals(open, managed(played, open, role = "head_judge").redoable)
        assertNull(managed(played, open, role = "scorekeeper").redoable)
        assertNull(managed(played, open, role = "judge").redoable)
        assertNull(managed(played, open, status = "completed").redoable)
    }

    @Test
    fun `in svizzera si avvisa solo dell'ultimo turno, nel tabellone anche di uno passato`() {
        val swiss = round(2, table(1, 1, 3), outdated = true)
        assertEquals(swiss, listOf(played, swiss).toWarnAbout())
        assertNull(listOf(played, swiss, round(3, table(1, 1, 4))).toWarnAbout())
        val semis = round(3, table(1, 1, 4), table(2, 2, 3), phase = "topcut", outdated = true)
        assertEquals(semis, listOf(played, semis, round(4, table(1, 1, 2), phase = "topcut")).toWarnAbout())
        assertNull(listOf(played).toWarnAbout())
        assertNull(emptyList<Round>().toWarnAbout())
    }

    @Test
    fun `a torneo chiuso nessun avviso`() {
        val outdated = round(2, table(1, 1, 3), outdated = true)
        assertEquals(outdated, managed(played, outdated).outdatedRound)
        assertNull(managed(played, outdated, status = "completed").outdatedRound)
    }

    @Test
    fun `l'avviso dice che cosa fare`() {
        fun advice(round: Round, role: String = "organizer", vararg after: Round) =
            outdatedAdvice(managed(played, round, *after, role = role), round)

        val open = round(2, table(1, 1, 3), table(2, 2, 4), outdated = true)
        assertEquals(R.string.manage_outdated_redo, advice(open))
        assertEquals(R.string.manage_outdated_wait, advice(open, role = "judge"))
        assertEquals(R.string.manage_outdated_go_on, advice(round(2, table(1, 1, 3, "A"), table(2, 2, 4), outdated = true)))
        val semis = round(2, table(1, 1, 4, "A"), table(2, 2, 3), phase = "topcut", outdated = true)
        assertEquals(R.string.manage_outdated_bracket, advice(semis))
        assertEquals(R.string.manage_outdated_bracket, advice(semis, "organizer", round(3, table(1, 1, 2), phase = "topcut")))
    }

    @Test
    fun `nel tabellone contano anche i bye`() {
        val five = arrayOf(table(1, 1, null, "A"), table(2, 4, 5), table(3, 2, null, "A"), table(4, 3, null, "A"))
        assertEquals(4, round(3, *five, phase = "topcut").bracketMatches)
        assertEquals(0, round(3, *five).bracketMatches)
    }

    @Test
    fun `un turno rifatto uguale si riconosce, anche coi giocatori scambiati di lato`() {
        val before = round(2, table(1, 1, 3), table(2, 2, 4))
        assertEquals(before.seats, round(2, table(2, 4, 2), table(1, 3, 1)).seats)
        assertFalse(before.seats == round(2, table(1, 1, 4), table(2, 2, 3)).seats)
        assertFalse(before.seats == round(2, table(2, 1, 3), table(1, 2, 4)).seats)
    }

    @Test
    fun `legge il segno dal server, e senza non avvisa`() {
        val json = Json { ignoreUnknownKeys = true }
        assertTrue(json.decodeFromString<Round>("""{"id":1,"number":2,"outdated":true,"pairings":[]}""").outdated)
        assertFalse(json.decodeFromString<Round>("""{"id":1,"number":2,"pairings":[]}""").outdated)
    }
}
