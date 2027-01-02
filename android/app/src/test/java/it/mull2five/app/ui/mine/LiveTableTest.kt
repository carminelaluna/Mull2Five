package it.mull2five.app.ui.mine

import it.mull2five.app.data.Pairing
import it.mull2five.app.data.Registration
import it.mull2five.app.data.Round
import it.mull2five.app.data.Tournament
import it.mull2five.app.data.secondsLeft
import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Il torneo dal vivo: quando il tavolo sta in cima, e quanto tempo gli resta. */
class LiveTableTest {
    private val table = Pairing(id = 1, tableNumber = 2, playerA = "Anna", playerARegistrationId = 1, playerB = "Bruno", playerBRegistrationId = 2)
    private val round = Round(id = 1, number = 3, endsAt = "2027-01-02T10:10:00Z", pairings = listOf(table))
    private val now = Instant.parse("2027-01-02T10:00:00Z")

    private fun mine(status: String = "running", dropped: Boolean = false, me: Int = 1, round: Round? = this.round) = MyTournament(
        Tournament(id = 1, name = "FNM", startsOn = "2027-01-02", status = status),
        Registration(id = me, tournamentId = 1, dropped = dropped),
        round,
        emptyList(),
    )

    @Test
    fun `il tavolo sta in cima solo a chi sta giocando`() {
        assertTrue(mine().live)
        assertFalse(mine(status = "completed").live)
        assertFalse(mine(dropped = true).live)
        assertFalse(mine(me = 9).live)
        assertFalse(mine(round = null).live)
    }

    @Test
    fun `il tempo in più del judge vale per quel tavolo, finché gioca`() {
        assertEquals(600L, round.secondsLeft(table, now))
        assertEquals(900L, round.secondsLeft(table.copy(extraSeconds = 300), now))
        assertEquals(600L, round.secondsLeft(table.copy(extraSeconds = 300, result = "2-0"), now))
        assertNull(round.copy(endsAt = null).secondsLeft(table, now))
    }
}
