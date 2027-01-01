package it.mull2five.app.ui.profile

import it.mull2five.app.data.ApiException
import it.mull2five.app.data.Elo
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AskEloTest {
    private val server = Json { ignoreUnknownKeys = true }

    @Test
    fun `con poche partite il punteggio non c'e, e si sa quante ne mancano`() = runBlocking {
        val elo = server.decodeFromString<Elo>("""{"rating":null,"games":4,"games_to_go":6,"provisional":true}""")
        assertNull(elo.rating)
        assertEquals(6, askElo { elo }.getOrThrow()!!.gamesToGo)
    }

    @Test
    fun `chi non ha mai giocato e il profilo di un figlio non hanno il riquadro`() = runBlocking {
        assertEquals(Result.success(null), askElo { Elo() })
        assertEquals(Result.success(null), askElo { throw ApiException(404, "Questo profilo non ha un Elo") })
    }

    @Test
    fun `un guasto non sembra un profilo senza Elo`() = runBlocking {
        val failed = askElo { throw ApiException(0, "Nessuna connessione") }
        assertTrue(failed.isFailure)
        assertEquals("Nessuna connessione", failed.exceptionOrNull()!!.message)
    }
}
