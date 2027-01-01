package it.mull2five.app.data

import kotlinx.serialization.encodeToString
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** I tavoli da tre e da quattro di Commander: le stesse regole del sito (table-seats.js, console.js). */
class TableOfFourTest {
    private val names = listOf("Anna", "Bruno", "Carla", "Dario")

    /** Un tavolo come lo manda il server: i primi due anche in player_a e player_b. */
    private fun table(number: Int, vararg ids: Int, result: String = "", winner: Int? = null, lost: List<Int> = emptyList()) = Pairing(
        id = number, tableNumber = number, playerA = "G${ids[0]}", playerARegistrationId = ids[0],
        playerB = "G${ids[1]}", playerBRegistrationId = ids[1], result = result, winnerSeat = winner, lostSeats = lost,
        seats = ids.map { Seat(it, if (it <= 4) names[it - 1] else "G$it") },
    )

    private fun round(vararg tables: Pairing, phase: String = "swiss") =
        Round(id = 1, number = 1, phase = phase, pairings = tables.toList())

    private fun four(rounds: Int = 2, topCut: Int = 4) = Tournament(
        id = 1, name = "Commander", startsOn = "2027-01-02", status = "running",
        structure = "swiss_topcut", swissRounds = rounds, topCutSize = topCut, tableSize = 4,
    )

    /** Un turno con questi giocatori, in tavoli da quattro. */
    private fun swiss(players: Int) = round(*(1..players).chunked(4).mapIndexed { i, ids -> table(i + 1, *ids.toIntArray()) }.toTypedArray())

    @Test
    fun `ognuno trova il suo posto, a quattro e a due`() {
        val p = table(1, 1, 2, 3, 4, lost = listOf(2))
        assertEquals(listOf(1, 3, 4, 0), listOf(1, 3, 4, 9).map(p::seatOf))
        assertEquals(listOf(1, 3, 4), p.seatsInPlay)
        val two = Pairing(id = 1, playerA = "Anna", playerARegistrationId = 1, playerB = "Bruno", playerBRegistrationId = 2)
        assertFalse(two.isMultiplayer)
        assertEquals(listOf(1, 2, 0), listOf(1, 2, 3).map(two::seatOf))
        assertEquals(1, two.copy(playerB = null, playerBRegistrationId = null).seated.size)
    }

    @Test
    fun `al server va il posto di chi ha vinto, a due il punteggio di sempre`() {
        assertEquals("""{"draws":0,"winner_seat":3}""", Api.json.encodeToString(ResultIn(winnerSeat = 3)))
        assertEquals("""{"match_wins_a":2,"match_wins_b":1,"draws":0}""", Api.json.encodeToString(ResultIn(2, 1)))
    }

    @Test
    fun `il risultato scritto e quello che si rimanda, patta compresa`() {
        assertNull(table(1, 1, 2, 3, 4).savedResult)
        assertEquals(ResultIn(winnerSeat = 4), table(1, 1, 2, 3, 4, result = "W", winner = 4).savedResult)
        assertEquals(ResultIn(winnerSeat = 0), table(1, 1, 2, 3, 4, result = "D").savedResult)
        val two = Pairing(id = 1, playerA = "A", playerARegistrationId = 1, playerB = "B", playerBRegistrationId = 2,
            result = "B", matchWinsA = 1, matchWinsB = 2)
        assertEquals(ResultIn(1, 2), two.savedResult)
        assertNull(two.reportedResult)
        assertEquals(ResultIn(2, 0), two.copy(reportScore = "2-0").reportedResult)
        assertNull(table(1, 1, 2, 3, 4).reportedResult)
        assertEquals(ResultIn(winnerSeat = 0), table(1, 1, 2, 3, 4).copy(reportWinnerSeat = 0).reportedResult)
    }

    @Test
    fun `un tavolo si cerca anche col nome del terzo o del quarto`() {
        val all = listOf(table(1, 1, 2, 3, 4), table(2, 5, 6, 7, 8))
        assertEquals(listOf(1), all.filtered(TableFilter.ALL, "dario", null).map { it.tableNumber })
    }

    @Test
    fun `un turno rifatto e diverso anche se cambiano solo il terzo e il quarto`() {
        assertEquals(round(table(1, 1, 2, 3, 4)).seats, round(table(1, 4, 3, 2, 1)).seats)
        assertFalse(round(table(1, 1, 2, 3, 4)).seats == round(table(1, 1, 2, 5, 6)).seats)
    }

    @Test
    fun `dopo la svizzera c'e la finale a quattro, o i primi sedici`() {
        assertNull(four().nextBracketMatches(listOf(swiss(8)), emptySet()))
        assertEquals(1, four().nextBracketMatches(listOf(swiss(8), swiss(8)), emptySet()))
        // I primi sedici in quattro tavoli sono le semifinali: chi vince va in finale.
        val sixteen = four(topCut = 16)
        assertEquals(2, sixteen.nextBracketMatches(listOf(swiss(16), swiss(16)), emptySet()))
        // In meno di dodici non si riempiono quattro tavoli.
        assertEquals(1, sixteen.nextBracketMatches(listOf(swiss(12), swiss(12)), setOf(1)))
        val semis = swiss(16).copy(phase = "topcut")
        assertEquals(2, semis.bracketMatches)
        assertEquals(1, sixteen.nextBracketMatches(listOf(swiss(16), swiss(16), semis), emptySet()))
        val final = round(table(1, 1, 2, 3, 4), phase = "topcut")
        assertEquals(1, final.bracketMatches)
        assertEquals(0, sixteen.nextBracketMatches(listOf(swiss(16), swiss(16), semis, final), emptySet()))
    }

    @Test
    fun `senza un numero di turni scelto a quattro ne bastano meno`() {
        val t = four(rounds = 0)
        assertFalse(t.topCutIsNext(listOf(swiss(16), swiss(16))))
        assertTrue(t.topCutIsNext(listOf(swiss(16), swiss(16), swiss(16))))
        assertFalse(t.topCutIsNext(listOf(swiss(20), swiss(20), swiss(20))))
    }
}
