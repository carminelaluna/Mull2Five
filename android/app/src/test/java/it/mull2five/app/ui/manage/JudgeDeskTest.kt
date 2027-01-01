package it.mull2five.app.ui.manage

import it.mull2five.app.data.Pairing
import it.mull2five.app.data.Round
import it.mull2five.app.data.Tournament
import it.mull2five.app.data.TournamentRole
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** La scheda «Arbitra»: quando c'è, e quali tavoli mette davanti. */
class JudgeDeskTest {
    private fun tournament(id: Int, status: String = "running") =
        Tournament(id = id, name = "Torneo $id", startsOn = "2027-01-02", status = status)

    private fun table(number: Int, status: String = "playing", report: String = "", result: String = "", judge: Int? = null) = Pairing(
        id = number, tableNumber = number, playerA = "Anna", playerARegistrationId = 1, playerB = "Bruno", playerBRegistrationId = 2,
        tableStatus = status, reportStatus = report, result = result, assignedJudgeId = judge,
    )

    private fun desk(id: Int, vararg tables: Pairing) = Desk(tournament(id), Round(id = id, number = 1, pairings = tables.toList()))

    @Test
    fun `la scheda c'e solo con un torneo in corso e sul proprio profilo`() {
        val running = listOf(tournament(1))
        assertTrue(showsJudgeTab(running, actingForChild = false))
        assertFalse(showsJudgeTab(emptyList(), actingForChild = false))
        assertFalse("non si sa ancora", showsJudgeTab(null, actingForChild = false))
        assertFalse("col profilo di un figlio", showsJudgeTab(running, actingForChild = true))
    }

    @Test
    fun `contano solo i tornei in corso`() {
        val all = listOf("draft", "published", "running", "completed", "cancelled").mapIndexed { i, status -> tournament(i, status) }
        assertEquals(listOf(2), all.toJudge().map { it.id })
    }

    @Test
    fun `chiama chi aspetta un judge o non e d'accordo sul risultato`() {
        val desks = listOf(
            desk(1, table(3, "attention"), table(1), table(2, report = "conflict")),
            // La chiamata resta anche con un risultato proposto; a risultato scritto non serve più.
            desk(2, table(4, "attention", report = "pending"), table(5, "attention", result = "A"), table(6, "called")),
            Desk(tournament(3), null),
        )
        assertEquals(listOf(1 to 2, 1 to 3, 2 to 4), desks.calls().map { (t, p) -> t.id to p.tableNumber })
    }

    @Test
    fun `i tavoli che seguo sono i miei ancora aperti, senza ripetere chi chiama`() {
        val desks = listOf(desk(1, table(1, judge = 7), table(2, "attention", judge = 7), table(3, result = "A", judge = 7), table(4, judge = 8)))
        assertEquals(listOf(1), desks.followedBy(7).map { it.second.tableNumber })
        assertTrue(desks.followedBy(null).isEmpty())
    }

    @Test
    fun `la squalifica la da chi comanda la sala, e lo scorekeeper non legge le liste`() {
        val roles = listOf("organizer", "head_judge", "judge", "scorekeeper", "player")
        assertEquals(listOf("organizer", "head_judge"), roles.filter { TournamentRole(it).canDisqualify })
        assertEquals(listOf("organizer", "head_judge", "judge"), roles.filter { TournamentRole(it).canReadDecks })
    }
}
