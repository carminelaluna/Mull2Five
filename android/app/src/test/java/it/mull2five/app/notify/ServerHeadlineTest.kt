package it.mull2five.app.notify

import it.mull2five.app.data.AppNotification
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Un avviso di un tipo che l'app non conosce ancora: la frase è quella del server. */
class ServerHeadlineTest {
    private val english = mapOf("Turno {turno}: c'è un risultato da confermare" to "Round {turno}: a result to confirm")

    @Test
    fun `si traduce e poi si riempie`() {
        val n = AppNotification(id = 1, kind = "nuovo", headline = "Turno {turno}: c'è un risultato da confermare",
            headlineParams = mapOf("turno" to "3"))
        assertEquals("Round 3: a result to confirm", serverHeadline(n) { english[it] ?: it })
        assertEquals("Turno 3: c'è un risultato da confermare", serverHeadline(n) { it })
    }

    @Test
    fun `senza la frase del server resta quella generica`() {
        assertNull(serverHeadline(AppNotification(id = 1, kind = "nuovo")) { it })
    }
}
