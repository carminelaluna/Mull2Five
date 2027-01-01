package it.mull2five.app.ui.manage

import it.mull2five.app.data.Pairing
import it.mull2five.app.data.Round
import it.mull2five.app.data.Tournament
import it.mull2five.app.data.TournamentRole
import it.mull2five.app.data.nextBracketMatches
import it.mull2five.app.data.topCutIsNext
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Il turno dopo: gli stessi casi del sito (frontend/tests/console-timer.test.js). */
class NextRoundTest {
    private fun tournament(structure: String, swissRounds: Int = 0, topCut: Int = 8) =
        Tournament(id = 1, name = "RCQ", startsOn = "2026-12-15", status = "running",
            structure = structure, swissRounds = swissRounds, topCutSize = topCut)

    private fun topCut(rounds: Int, size: Int) = tournament("swiss_topcut", rounds, size)

    private fun played(phase: String, vararg tables: Pair<Int, Int?>) = Round(
        id = 1, number = 1, phase = phase,
        pairings = tables.mapIndexed { i, (a, b) ->
            Pairing(id = i, tableNumber = i + 1, playerA = "G$a", playerARegistrationId = a,
                playerB = b?.let { "G$it" }, playerBRegistrationId = b, result = "A")
        },
    )

    private val eight = played("swiss", 1 to 2, 3 to 4, 5 to 6, 7 to 8)

    private fun Tournament.next(vararg rounds: Round, dropped: Set<Int> = emptySet()) =
        nextBracketMatches(rounds.toList(), dropped)

    @Test
    fun `otto giocatori, tre turni e Top 4, semifinali, finale, e poi basta`() {
        val t = topCut(3, 4)
        val semis = played("topcut", 1 to 4, 2 to 3)
        assertNull(t.next(eight, eight))
        assertEquals(2, t.next(eight, eight, eight))
        assertEquals(1, t.next(eight, eight, eight, semis))
        assertEquals(0, t.next(eight, eight, eight, semis, played("topcut", 1 to 2)))
    }

    @Test
    fun `senza un numero di turni scelto bastano quelli per i giocatori`() {
        assertNull(topCut(0, 8).next(eight, eight))
        assertEquals(4, topCut(0, 8).next(eight, eight, eight))
        // Con nove giocatori serve un turno in più, e chi ha il bye conta.
        val nine = played("swiss", 1 to 2, 3 to 4, 5 to 6, 7 to 8, 9 to null)
        assertFalse(topCut(0, 8).topCutIsNext(listOf(nine, nine, nine)))
        assertTrue(topCut(0, 8).topCutIsNext(listOf(nine, nine, nine, nine)))
    }

    @Test
    fun `la top cut automatica e a 4 fino a 16 giocatori e a 8 da 17`() {
        val auto = topCut(1, 4).copy(topCutAuto = true)
        fun swiss(players: Int) = played("swiss", *(1..players step 2).map { it to (it + 1).takeIf { b -> b <= players } }.toTypedArray())
        assertEquals(2, auto.next(swiss(16)))
        assertEquals(4, auto.next(swiss(17)))
    }

    @Test
    fun `chi si ritira non conta, se restano in due e gia la finale`() {
        val four = played("swiss", 1 to 2, 3 to 4)
        assertEquals(2, topCut(2, 4).next(four, four))
        assertEquals(1, topCut(2, 4).next(four, four, dropped = setOf(3, 4)))
    }

    @Test
    fun `la svizzera pura non ha tabellone, l'eliminazione diretta si`() {
        assertNull(tournament("swiss", swissRounds = 1).next(eight))
        val direct = tournament("single_elimination")
        assertEquals(2, direct.next(played("elimination", 1 to 8, 4 to 5, 2 to 7, 3 to 6)))
        assertNull(direct.next())
    }

    @Test
    fun `a finale fatta non si genera altro`() {
        val final = played("elimination", 1 to 2)
        fun managed(last: Round, role: String = "organizer") = Managed(
            tournament("single_elimination"), TournamentRole(role), listOf(last), emptyList(), emptyList(), emptyList(),
        )
        assertFalse(managed(final).canCreateRound)
        val semis = played("elimination", 1 to 4, 2 to 3)
        assertTrue(managed(semis).canCreateRound)
        assertTrue(managed(semis, role = "head_judge").canCreateRound)
        assertFalse(managed(semis, role = "judge").canCreateRound)
    }
}
