package it.mull2five.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Base64
import java.time.Instant
import java.time.LocalDate
import java.util.Locale

class PkceTest {
    @Test
    fun `la sfida e quella dell'esempio della RFC 7636`() {
        assertEquals(
            "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
            Pkce.challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"),
        )
    }

    @Test
    fun `il segreto ha la lunghezza e i caratteri che il server accetta`() {
        val verifier = Pkce.newVerifier()
        assertEquals(64, verifier.length)
        assertTrue(verifier.matches(Regex("^[A-Za-z0-9_-]+$")))
        // La sfida è quella che /app/start controlla: 43 caratteri base64url.
        assertTrue(Pkce.challenge(verifier).matches(Regex("^[A-Za-z0-9_-]{43}$")))
    }
}

class SessionUserTest {
    private fun token(claims: String): String {
        val encode = { text: String -> Base64.getUrlEncoder().withoutPadding().encodeToString(text.toByteArray()) }
        return "${encode("""{"alg":"HS256","typ":"JWT"}""")}.${encode(claims)}.firma"
    }

    @Test
    fun `legge il token come lo scrive security py`() {
        val user = SessionUser.from(token("""{"sub":"42","email":"a@b.it","role":"player","pid":"x","tv":0,"iat":1000,"exp":2000}"""))
        assertEquals(SessionUser(42, "a@b.it", "player", 1000, 2000), user)
        assertTrue(user!!.isValid(now = 1999))
        assertFalse(user.isValid(now = 2000))
    }

    @Test
    fun `chiede un token nuovo dopo mezza giornata`() {
        val user = SessionUser(1, "", "", issuedAt = 0, expiresAt = 3 * 86400)
        assertFalse(user.needsRefresh(now = 12 * 3600 - 1))
        assertTrue(user.needsRefresh(now = 12 * 3600))
        assertFalse(user.needsRefresh(now = 3 * 86400))
    }

    @Test
    fun `un token rotto non e una sessione`() {
        assertNull(SessionUser.from(null))
        assertNull(SessionUser.from("niente"))
        assertNull(SessionUser.from(token("""{"email":"senza@sub.it"}""")))
    }
}

class FormatsTest {
    @Test
    fun `i centesimi solo se ci sono`() {
        assertEquals("10 €", Formats.money(1000, "EUR", Locale.ITALY).replace(' ', ' '))
        assertEquals("10,50 €", Formats.money(1050, "EUR", Locale.ITALY).replace(' ', ' '))
    }

    @Test
    fun `la data si scrive come sul sito, lingua per lingua`() {
        val d = "2026-11-03"
        assertEquals("mar 3 nov 2026", Formats.date(d, Locale.ITALIAN))
        assertEquals("Tue, Nov 3, 2026", Formats.date(d, Locale.ENGLISH))
        assertEquals("mar, 3 nov 2026", Formats.date(d, Locale.forLanguageTag("es")))
        assertEquals("mar. 3 nov. 2026", Formats.date(d, Locale.FRENCH))
        assertEquals("Di., 3. Nov. 2026", Formats.date(d, Locale.GERMAN))
    }

    @Test
    fun `accanto al giorno grande, l'anno solo se serve`() {
        val today = LocalDate.of(2026, 12, 23)
        assertEquals("dic", Formats.cardMonth("2026-12-24", today, Locale.ITALIAN))
        assertEquals("dic 2026", Formats.cardMonth("2026-12-22", today, Locale.ITALIAN))
        assertEquals("Dez 2027", Formats.cardMonth("2027-12-01", today, Locale.GERMAN))
        assertEquals("", Formats.cardMonth("domani", today))
        assertEquals("gio", Formats.weekday("2026-12-24", Locale.ITALIAN))
    }

    @Test
    fun `oggi e domani si contano a giorni`() {
        val today = LocalDate.of(2026, 12, 31)
        assertEquals(0L, Formats.daysTo("2026-12-31", today))
        assertEquals(1L, Formats.daysTo("2027-01-01", today))
        assertEquals(-1L, Formats.daysTo("2026-12-30T20:00:00", today))
        assertNull(Formats.daysTo("domani", today))
    }

    @Test
    fun `una data rotta resta com'e`() {
        assertEquals("domani", Formats.date("domani"))
        assertEquals("5", Formats.day("2026-12-05"))
    }
}

class ManageTest {
    private fun table(number: Int, result: String = "", report: String = "", status: String = "playing", judge: Int? = null, bye: Boolean = false) =
        Pairing(
            id = number, tableNumber = number, playerA = "Anna $number", playerARegistrationId = number * 2,
            playerB = if (bye) null else "Bruno $number", playerBRegistrationId = if (bye) null else number * 2 + 1,
            result = result, reportStatus = report, tableStatus = status, assignedJudgeId = judge,
        )

    @Test
    fun `il risultato conta piu del referto, e il referto piu dello stato a mano`() {
        assertEquals(TableState.BYE, table(1, bye = true).state)
        assertEquals(TableState.DONE, table(1, result = "A", report = "conflict").state)
        assertEquals(TableState.CONFLICT, table(1, report = "conflict", status = "called").state)
        assertEquals(TableState.PROPOSED, table(1, report = "pending", status = "attention").state)
        assertEquals(TableState.ATTENTION, table(1, status = "attention").state)
        assertFalse(table(1, bye = true).isOpen)
        assertTrue(table(1, report = "pending").isOpen)
    }

    @Test
    fun `i tavoli si filtrano per stato, judge, numero e nome`() {
        val all = listOf(table(12, report = "pending"), table(2, judge = 7), table(1, result = "A"))
        assertEquals(listOf(1, 2, 12), all.filtered(TableFilter.ALL, "", 7).map { it.tableNumber })
        assertEquals(listOf(2, 12), all.filtered(TableFilter.OPEN, "", 7).map { it.tableNumber })
        assertEquals(listOf(12), all.filtered(TableFilter.TO_CONFIRM, "", 7).map { it.tableNumber })
        assertEquals(listOf(2), all.filtered(TableFilter.MINE, "", 7).map { it.tableNumber })
        assertEquals(listOf(2), all.filtered(TableFilter.ALL, "2", 7).map { it.tableNumber })
        assertEquals(listOf(12), all.filtered(TableFilter.ALL, "bruno 12", 7).map { it.tableNumber })
    }

    @Test
    fun `ognuno fa quello che il suo incarico permette`() {
        assertTrue(TournamentRole("organizer").isOrganizer)
        assertTrue(TournamentRole("head_judge").canRunRounds)
        assertFalse(TournamentRole("head_judge").isOrganizer)
        assertTrue(TournamentRole("scorekeeper").canConfirm)
        assertFalse(TournamentRole("scorekeeper").canRunRounds)
        assertTrue(TournamentRole("judge").isStaff)
        assertFalse(TournamentRole("judge").canConfirm)
        assertFalse(TournamentRole("player").isStaff)
    }

    @Test
    fun `il conto alla rovescia, anche a tempo scaduto`() {
        assertEquals("50:05", Formats.countdown(3005))
        assertEquals("-1:03", Formats.countdown(-63))
        val now = Instant.parse("2026-12-03T10:00:00Z")
        assertEquals(60L, Formats.secondsTo("2026-12-03T11:01:00+01:00", now))
        assertEquals(60L, Formats.secondsTo("2026-12-03T10:01:00.5", now))
        assertNull(Formats.secondsTo("domani", now))
    }
}

class ScoresTest {
    @Test
    fun `al meglio di tre senza patte intenzionali sparisce lo zero a zero`() {
        val scores = Scores.forMatch(bestOf = 3, playoff = false, intentionalDraws = false)
        assertFalse(0 to 0 in scores)
        assertTrue(1 to 1 in scores)
        assertTrue(2 to 1 in scores)
    }

    @Test
    fun `nei playoff una partita va vinta`() {
        val scores = Scores.forMatch(bestOf = 1, playoff = true, intentionalDraws = true)
        assertTrue(scores.none { it.first == it.second })
        assertTrue(2 to 1 in scores)
    }
}

class DeckLinesTest {
    @Test
    fun `legge main e sideboard come il sito`() {
        val deck = DeckLines.parse("4 Lightning Bolt\n4x Counterspell\n\n2 Pyroblast\nSB: 1 Negate")
        assertEquals(listOf(DeckLines.Card(4, "Lightning Bolt"), DeckLines.Card(4, "Counterspell")), deck.main)
        assertEquals(listOf(DeckLines.Card(2, "Pyroblast"), DeckLines.Card(1, "Negate")), deck.side)
    }

    @Test
    fun `l'esportazione di Arena con compagno e intestazioni`() {
        val deck = DeckLines.parse("Companion\n1 Lurrus of the Dream-Den\n\nDeck\n4 Ragavan (MH2) 138\n\nSideboard\n2 Duress")
        assertEquals(listOf(DeckLines.Card(4, "Ragavan")), deck.main)
        assertEquals(listOf(DeckLines.Card(1, "Lurrus of the Dream-Den"), DeckLines.Card(2, "Duress")), deck.side)
    }

    @Test
    fun `il nome si pulisce da set, numero e foil`() {
        assertEquals("Fire // Ice", DeckLines.cleanName("Fire//Ice (MH2) 290 *F*"))
        assertEquals("Sol Ring", DeckLines.cleanName("  Sol   Ring  "))
    }

    @Test
    fun `le etichette di Moxfield non fanno parte del nome`() {
        assertEquals("Sol Ring", DeckLines.cleanName("Sol Ring (CMR) 472 #Ramp #!Card Draw"))
        assertEquals("Fire // Ice", DeckLines.cleanName("Fire//Ice (MH2) 290 *F* #Removal"))
        assertEquals("Forest", DeckLines.cleanName("Forest #Terre"))
    }

    @Test
    fun `aggiungere una carta somma le copie e tiene il sideboard`() {
        val raw = "3 Lightning Bolt\n\nSideboard\n1 Negate"
        assertEquals("4 Lightning Bolt\n\nSideboard\n1 Negate", DeckLines.add(raw, "lightning bolt", side = false))
        assertEquals("3 Lightning Bolt\n\nSideboard\n2 Negate", DeckLines.add(raw, "Negate", side = true))
        assertEquals("1 Island", DeckLines.add("", "Island", side = false))
    }

    @Test
    fun `una carta porta alla sua pagina su Scryfall, o alla ricerca col nome esatto`() {
        val page = "https://scryfall.com/card/mh2/52/murktide-regent"
        assertEquals(page, scryfallUrl("Murktide Regent", CardInfo("Murktide Regent", found = true, url = page)))
        assertEquals("https://scryfall.com/search?q=%21%22Fire+%2F%2F+Ice%22", scryfallUrl("Fire // Ice", CardInfo("Fire // Ice")))
        assertEquals("https://scryfall.com/search?q=%21%22Sol+Ring%22", scryfallUrl("Sol Ring"))
    }

    @Test
    fun `il testo riscritto si rilegge uguale`() {
        val deck = DeckLines.Deck(listOf(DeckLines.Card(4, "Bolt")), listOf(DeckLines.Card(2, "Duress")))
        assertEquals(deck, DeckLines.parse(DeckLines.toText(deck)))
    }
}

class PlaceTest {
    @Test
    fun `la citta che il luogo dice gia non si ripete`() {
        assertNull(cityBeyond("Sede Fenice, Corso Fenice 8, Torino", "Torino"))
        assertNull(cityBeyond("Sala, Via Roma 1, torino", "Torino"))
        assertNull(cityBeyond("Torino", "Torino"))
        assertNull(cityBeyond("Sala", ""))
    }

    @Test
    fun `la citta che il luogo non dice si aggiunge`() {
        assertEquals("Milano", cityBeyond("Il Covo del Drago", "Milano"))
        assertEquals("Torino", cityBeyond("Sala Torino", "Torino"))
        val t = Tournament(id = 1, name = "FNM", startsOn = "2026-12-04", venue = "Sede Drago, Via dei Draghi 12, Milano", city = "Milano")
        assertEquals("Sede Drago, Via dei Draghi 12, Milano", t.place)
    }
}
