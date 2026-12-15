package it.mull2five.app.ui.manage

import it.mull2five.app.data.LeftOut
import it.mull2five.app.data.Pairing
import it.mull2five.app.data.Round
import it.mull2five.app.data.StartCheck
import it.mull2five.app.data.tablesLeft
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Test

/** Le partite che mancano, con gli stessi casi del sito (frontend/tests/tables-left.test.js), e chi resta fuori all'avvio. */
class TablesLeftTest {
    private fun table(number: Int, opponent: Int?, result: String = "", report: String = "") = Pairing(
        id = number, tableNumber = number, playerA = "Ada", playerARegistrationId = number,
        playerB = opponent?.let { "Bruno" }, playerBRegistrationId = opponent, result = result, reportStatus = report,
    )

    private fun left(vararg tables: Pairing) = Round(id = 1, number = 1, pairings = tables.toList()).tablesLeft

    @Test
    fun `un bye non e una partita`() {
        assertEquals(2 to 3, left(table(1, 11, "2-0"), table(2, 12), table(3, 13), table(4, null, "bye")))
        assertEquals(0 to 0, left(table(1, null)))
    }

    @Test
    fun `un risultato proposto o contestato non chiude la partita`() {
        assertEquals(2 to 2, left(table(1, 11, report = "pending"), table(2, 12, report = "conflict")))
    }

    @Test
    fun `legge chi resta fuori come lo manda il server`() {
        val json = """{"playing": 6, "left_out": [{"reason": "non ha pagato", "names": ["Ada", "Bruno"]}]}"""
        assertEquals(StartCheck(6, listOf(LeftOut("non ha pagato", listOf("Ada", "Bruno")))), Json.decodeFromString<StartCheck>(json))
    }
}
