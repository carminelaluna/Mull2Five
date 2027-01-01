package it.mull2five.app.ui.inbox

import it.mull2five.app.Incoming
import it.mull2five.app.ui.Routes
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Gli indirizzi li scrive services/inbox.py: event_url, live_url, TICKETS_URL. */
class RouteOfTest {
    @Test
    fun `i percorsi del sito diventano schermate dell'app`() {
        assertEquals(Routes.event(12), routeOf("/event.html?id=12"))
        assertEquals(Routes.myTournament(7), routeOf("/my-registrations.html?t=7"))
        assertEquals(Routes.MINE, routeOf("/my-registrations.html"))
        assertEquals(Routes.TICKETS, routeOf("/tickets.html"))
        assertEquals(Routes.store("bottega-prova"), routeOf("/store.html?s=bottega-prova"))
        assertEquals(Routes.manage(7), routeOf("/control.html?t=7"))
        assertEquals(Routes.manage(7, table = 12), routeOf("/control.html?t=7&tavolo=12"))
    }

    @Test
    fun `il resto resta sulla campanella`() {
        assertNull(routeOf(""))
        assertNull(routeOf("/event.html"))
        assertNull(routeOf("/store.html"))
        assertNull(routeOf("/event.html?id=abc"))
        assertNull(routeOf("/altro.html?id=1"))
        assertNull(routeOf("https://altro.sito/event.html?id=1"))
        assertNull(routeOf("//altro.sito/event.html?id=1"))
    }
}

/** I link che arrivano da fuori: il codice del torneo, e il numero dei link di prima. */
class TournamentRefTest {
    @Test
    fun `vale il codice e vale il numero`() {
        assertTrue(Incoming.isTournamentRef("k7m2qx9dfa"))
        assertTrue(Incoming.isTournamentRef("24"))
    }

    @Test
    fun `il resto non entra nel percorso dell'API`() {
        for (text in listOf("", "24/rounds", "../auth/me", "k7m2 qx9", "K7M2", "a".repeat(17))) {
            assertFalse(text, Incoming.isTournamentRef(text))
        }
    }
}
