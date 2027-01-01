package it.mull2five.app.ui.event

import it.mull2five.app.data.ApiException
import it.mull2five.app.data.EntryOption
import it.mull2five.app.data.RegistrationField
import it.mull2five.app.data.Tournament
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** Il modulo d'iscrizione si apre solo con le domande dell'organizzatore: un errore non è "nessuna domanda". */
class RegisterFormTest {
    private val free = Tournament(id = 1, name = "Torneo", startsOn = "2026-12-23", status = "published")
    private val question = RegistrationField(id = 7, label = "Taglia della maglietta", kind = "text", required = true)
    private fun offline(): Nothing = throw ApiException(0, "Nessuna connessione")

    private fun open(
        t: Tournament = free,
        fields: suspend () -> List<RegistrationField> = { listOf(question) },
        online: suspend () -> Boolean = { true },
        tickets: suspend () -> List<EntryOption> = { emptyList() },
        publisherId: suspend () -> String? = { null },
    ) = runBlocking { registerForm(t, fields, online, tickets, publisherId, handle = { null }) }

    @Test
    fun `senza le domande il modulo non si apre`() {
        assertThrows(ApiException::class.java) { open(fields = { offline() }) }
    }

    @Test
    fun `senza i modi di pagare un torneo a pagamento non si apre`() {
        assertThrows(ApiException::class.java) { open(free.copy(entryFeeCents = 1000, entryFeeNowCents = 1000), online = { offline() }) }
    }

    @Test
    fun `i biglietti in vendita arrivano al modulo, e senza non si apre`() {
        val paid = free.copy(entryFeeCents = 1500, entryFeeNowCents = 1500)
        val dinner = EntryOption(id = 4, name = "Torneo e cena", priceCents = 3000)
        assertEquals(listOf(dinner), open(paid, tickets = { listOf(dinner) }).tickets)
        // Senza saperlo chi vuole la cena si iscriverebbe con la quota base.
        assertThrows(ApiException::class.java) { open(paid, tickets = { offline() }) }
        assertTrue(open(tickets = { offline() }).tickets.isEmpty())
    }

    @Test
    fun `un torneo gratuito non chiede come si paga`() {
        val form = open(online = { offline() })
        assertEquals(listOf(question), form.fields)
        assertTrue(form.methods.isEmpty())
    }

    @Test
    fun `senza l'ID salvato il campo resta da riempire`() {
        assertEquals("", open(publisherId = { null }).publisherId)
        assertEquals("123", open(publisherId = { "123" }).publisherId)
    }
}
