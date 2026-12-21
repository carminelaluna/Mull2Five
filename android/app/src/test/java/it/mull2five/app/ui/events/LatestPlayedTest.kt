package it.mull2five.app.ui.events

import it.mull2five.app.data.Tournament
import org.junit.Assert.assertEquals
import org.junit.Test

/** Con il calendario vuoto l'elenco Eventi propone gli ultimi giocati: i più recenti, al massimo tre. */
class LatestPlayedTest {
    private fun t(id: Int, day: String, time: String? = null) =
        Tournament(id = id, name = "Torneo $id", startsOn = day, startTime = time, status = "completed")

    @Test
    fun `i piu recenti per primi, al massimo tre`() {
        val played = listOf(t(1, "2026-12-03"), t(2, "2026-12-18"), t(3, "2026-12-08"), t(4, "2026-11-20"))
        assertEquals(listOf(2, 3, 1), latestPlayed(played).map { it.id })
    }

    @Test
    fun `nello stesso giorno conta l'ora`() {
        val played = listOf(t(1, "2026-12-18", "15:00"), t(2, "2026-12-18", "20:30"))
        assertEquals(listOf(2, 1), latestPlayed(played).map { it.id })
    }
}
