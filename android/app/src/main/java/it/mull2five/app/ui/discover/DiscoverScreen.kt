package it.mull2five.app.ui.discover

import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.LocationOn
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import it.mull2five.app.AppContainer
import it.mull2five.app.R
import it.mull2five.app.data.ArchiveDeck
import it.mull2five.app.data.ArchiveFilter
import it.mull2five.app.data.ArchiveMatchups
import it.mull2five.app.data.ArchiveMeta
import it.mull2five.app.data.CardInfo
import it.mull2five.app.data.Circuit
import it.mull2five.app.data.Formats
import it.mull2five.app.data.Store
import it.mull2five.app.ui.CardImageDialog
import it.mull2five.app.ui.Chip
import it.mull2five.app.ui.ChoiceChip
import it.mull2five.app.ui.GameCard
import it.mull2five.app.ui.Load
import it.mull2five.app.ui.Loaded
import it.mull2five.app.ui.MessageBox
import it.mull2five.app.ui.Panel
import it.mull2five.app.ui.PlateBar
import it.mull2five.app.ui.PlateTabs
import it.mull2five.app.ui.SoftButton
import it.mull2five.app.ui.appViewModel
import it.mull2five.app.ui.events.SearchPlate
import it.mull2five.app.ui.inbox.InboxAction
import it.mull2five.app.ui.rememberLoad
import it.mull2five.app.ui.rememberLocationRequest
import it.mull2five.app.ui.theme.Brand
import it.mull2five.app.ui.theme.LocalSuit
import it.mull2five.app.ui.theme.Suit
import it.mull2five.app.ui.theme.bigNumber
import java.util.Locale
import kotlin.math.roundToInt
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Il colore delle tre sezioni di Scopri, nell'ordine delle schede. */
val DISCOVER_SUITS = listOf(Suit.Shops, Suit.Series, Suit.Meta)

/** Scopri: i negozi (stores.html), i circuiti (circuits.html) e l'archivio delle liste (decklists.html). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DiscoverScreen(
    tab: Int,
    onTab: (Int) -> Unit,
    onStore: (String) -> Unit,
    onCircuit: (String) -> Unit,
    onDeck: (Int) -> Unit,
    onPlayer: (String) -> Unit,
) {
    CompositionLocalProvider(LocalSuit provides DISCOVER_SUITS[tab]) {
        Scaffold(topBar = { PlateBar(stringResource(R.string.discover_title), actions = { InboxAction() }) }) { padding ->
            Column(Modifier.padding(padding).fillMaxSize()) {
                PlateTabs(listOf(R.string.discover_stores, R.string.discover_circuits, R.string.discover_decks), tab, onTab)
                when (tab) {
                    0 -> Stores(onStore)
                    1 -> Circuits(onCircuit)
                    else -> Archive(onDeck, onPlayer)
                }
            }
        }
    }
}

// ── Negozi ────────────────────────────────────────────────────────────────

class StoresViewModel(private val c: AppContainer) : ViewModel() {
    var state by mutableStateOf<Load<List<Store>>>(Load.Loading)
        private set
    var query by mutableStateOf("")
    var premiumOnly by mutableStateOf(false)
    var near by mutableStateOf<Pair<Double, Double>?>(null)
        private set
    var locating by mutableStateOf(false)
        private set
    var locationMissing by mutableStateOf(false)
        private set

    init {
        load()
    }

    fun load() {
        val point = near
        viewModelScope.launch {
            if (state !is Load.Ready) state = Load.Loading
            c.attempt { c.api.stores(point) }
                .onSuccess { list ->
                    state = Load.Ready(if (point != null) list.sortedBy { it.distanceKm ?: Double.MAX_VALUE } else list)
                }
                .onFailure { if (state !is Load.Ready) state = Load.Failed(c.messageOf(it)) }
        }
    }

    fun startLocating() {
        locating = true
        locationMissing = false
    }

    fun located(point: Pair<Double, Double>?) {
        locating = false
        if (point == null) {
            locationMissing = true
        } else {
            near = point
            load()
        }
    }

    fun clearNear() {
        near = null
        load()
    }
}

@Composable
private fun Stores(onOpen: (String) -> Unit) {
    val vm = appViewModel { StoresViewModel(it) }
    val askLocation = rememberLocationRequest(vm::located)
    Column(Modifier.fillMaxSize()) {
        SearchPlate(vm.query, { vm.query = it }, stringResource(R.string.stores_search), Modifier.padding(top = 12.dp))
        Row(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Chip(
                selected = vm.near != null,
                onClick = {
                    if (vm.near != null) vm.clearNear()
                    else if (!vm.locating) {
                        vm.startLocating()
                        askLocation()
                    }
                },
                label = { Text(stringResource(R.string.events_near)) },
                leadingIcon = {
                    if (vm.locating) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
                    else Icon(Icons.Filled.LocationOn, contentDescription = null, modifier = Modifier.size(18.dp))
                },
            )
            Chip(
                selected = vm.premiumOnly,
                onClick = { vm.premiumOnly = !vm.premiumOnly },
                label = { Text(stringResource(R.string.stores_premium)) },
            )
        }
        if (vm.locationMissing) {
            Text(
                stringResource(R.string.location_missing),
                color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(horizontal = 16.dp).padding(bottom = 8.dp),
            )
        }
        Loaded(vm.state, vm::load) { stores ->
            val needle = vm.query.trim().lowercase()
            val shown = stores.filter {
                (!vm.premiumOnly || it.isPremium) &&
                    (needle.isEmpty() || needle in it.name.lowercase() || needle in it.city.lowercase())
            }
            if (shown.isEmpty()) {
                MessageBox(stringResource(R.string.stores_empty))
            } else {
                LazyColumn(
                    contentPadding = PaddingValues(16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.fillMaxSize(),
                ) {
                    items(shown, key = { it.id }) { StoreCard(it, onClick = { onOpen(it.slug) }) }
                }
            }
        }
    }
}

@Composable
private fun StoreCard(store: Store, onClick: () -> Unit) {
    GameCard(
        number = "${store.upcomingCount}",
        beside = listOf(unitOf(pluralStringResource(R.plurals.stores_upcoming, store.upcomingCount, store.upcomingCount))),
        name = store.name,
        color = Suit.Shops.color,
        onClick = onClick,
        kind = listOfNotNull(store.city.ifBlank { null }, if (store.isPremium) stringResource(R.string.stores_premium) else null).joinToString(" — "),
        text = pluralStringResource(R.plurals.stores_past, store.pastCount, store.pastCount),
        box = store.distanceKm?.let { stringResource(R.string.distance_km, it.roundToInt()) }.orEmpty(),
    )
}

/** Il conto sta nel numero grande: della frase resta la parola ("3 tappe" → "tappe"). */
private fun unitOf(text: String): String = text.dropWhile { it.isDigit() || it.isWhitespace() }

// ── Circuiti ──────────────────────────────────────────────────────────────

@Composable
private fun Circuits(onOpen: (String) -> Unit) {
    val vm = rememberLoad("circuiti") { it.api.circuits() }
    Loaded(vm.state, vm::load) { circuits ->
        val shown = circuits.filter { !it.slug.isNullOrBlank() }
        if (shown.isEmpty()) {
            MessageBox(stringResource(R.string.circuits_empty))
        } else {
            LazyColumn(
                contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
                modifier = Modifier.fillMaxSize(),
            ) {
                items(shown, key = { it.id }) { circuit -> CircuitCard(circuit, onClick = { onOpen(circuit.slug.orEmpty()) }) }
            }
        }
    }
}

@Composable
private fun CircuitCard(circuit: Circuit, onClick: () -> Unit) {
    GameCard(
        number = "${circuit.tournamentCount}",
        beside = listOf(unitOf(pluralStringResource(R.plurals.circuit_stages, circuit.tournamentCount, circuit.tournamentCount))),
        name = circuit.name,
        color = Suit.Series.color,
        onClick = onClick,
        kind = circuitDates(circuit) ?: stringResource(R.string.circuit_no_dates),
        text = circuit.qualificationThreshold?.let { pluralStringResource(R.plurals.circuit_rule_threshold, it, it) }.orEmpty(),
        box = stringResource(if (circuit.isActive) R.string.circuit_active else R.string.circuit_closed),
    )
}

/** "1 gen 2027 – 30 giu 2027", o null se il circuito non ha date. */
fun circuitDates(circuit: Circuit): String? =
    listOfNotNull(circuit.startsOn, circuit.endsOn).takeIf { it.isNotEmpty() }?.joinToString(" – ") { Formats.date(it) }

// ── Archivio delle liste ──────────────────────────────────────────────────

private val ARCHIVE_PERIODS = listOf(
    30 to R.string.period_30,
    90 to R.string.period_90,
    365 to R.string.period_365,
    0 to R.string.period_all,
)

private val TOPS = listOf(
    0 to R.string.archive_top_all,
    8 to R.string.archive_top_8,
    1 to R.string.archive_top_winners,
)

class ArchiveViewModel(private val c: AppContainer) : ViewModel() {
    var filter by mutableStateOf(ArchiveFilter())
        private set
    var formats by mutableStateOf<List<String>>(emptyList())
        private set
    var meta by mutableStateOf<ArchiveMeta?>(null)
        private set
    var matchups by mutableStateOf<ArchiveMatchups?>(null)
        private set

    /** Nome della carta in minuscolo → la sua immagine, per vederla toccandola nel Metagame. */
    var topCards by mutableStateOf<Map<String, CardInfo>>(emptyMap())
        private set
    var state by mutableStateOf<Load<List<ArchiveDeck>>>(Load.Loading)
        private set
    var total by mutableIntStateOf(0)
        private set
    var searching by mutableStateOf(false)
        private set
    var loadingMore by mutableStateOf(false)
        private set

    private var page = 1
    private var job: Job? = null

    /** Il metagame dipende solo da formato e periodo: archetipo e carta non lo cambiano. */
    private var metaFor: Pair<String, Int>? = null

    init {
        // Un metagame di tutti i formati insieme non dice niente: si parte dal
        // formato con più liste. "Tutti i formati" resta per sfogliare le liste.
        viewModelScope.launch {
            val first = c.attempt { c.api.archiveMeta("", filter.days) }.getOrNull()?.formats?.firstOrNull()?.format
            if (first != null && filter.format.isEmpty()) filter = filter.copy(format = first)
            load()
        }
        viewModelScope.launch {
            c.attempt { c.api.games() }
                // Sealed e Draft no: le loro liste non finiscono in archivio, il filtro darebbe sempre zero.
                .onSuccess { games -> formats = games.flatMap { it.formats - it.limitedFormats.toSet() }.distinct() }
        }
    }

    fun update(debounce: Boolean = false, change: (ArchiveFilter) -> ArchiveFilter) {
        filter = change(filter)
        load(debounce)
    }

    fun load(debounce: Boolean = false) {
        job?.cancel()
        val current = filter
        job = viewModelScope.launch {
            val me = coroutineContext[Job]
            if (debounce) delay(400)
            if (state is Load.Ready) searching = true else state = Load.Loading
            try {
                val key = current.format to current.days
                if (metaFor != key) {
                    metaFor = key
                    if (current.format.isEmpty()) {
                        meta = null
                        matchups = null
                    } else {
                        meta = c.attempt { c.api.archiveMeta(current.format, current.days) }.getOrNull()
                        loadExtras(key, meta)
                    }
                }
                c.attempt { c.api.archive(current, 1) }
                    .onSuccess {
                        page = 1
                        total = it.total
                        state = Load.Ready(it.items)
                    }
                    .onFailure { state = Load.Failed(c.messageOf(it)) }
            } finally {
                if (job === me) searching = false
            }
        }
    }

    /** Matrice dei matchup e immagini delle carte più giocate: a parte, la lista non le aspetta. */
    private fun loadExtras(key: Pair<String, Int>, meta: ArchiveMeta?) {
        viewModelScope.launch {
            val found = c.attempt { c.api.archiveMatchups(key.first, key.second) }.getOrNull()
            if (metaFor == key) matchups = found
        }
        val names = meta?.topCards?.take(META_CARDS)?.map { it.name }?.filter { it.lowercase() !in topCards }.orEmpty()
        if (names.isEmpty()) return
        viewModelScope.launch {
            c.attempt { c.api.lookupCards(names) }.onSuccess { cards ->
                topCards = topCards + cards.filter { it.found && it.image.isNotBlank() }.associateBy { it.query.lowercase() }
            }
        }
    }

    fun more() {
        val shown = (state as? Load.Ready)?.value ?: return
        if (loadingMore || shown.size >= total) return
        loadingMore = true
        val current = filter
        viewModelScope.launch {
            c.attempt { c.api.archive(current, page + 1) }.onSuccess { next ->
                if (current == filter) {
                    page += 1
                    total = next.total
                    val seen = shown.map { it.decklistId }.toSet()
                    state = Load.Ready(shown + next.items.filter { it.decklistId !in seen })
                }
            }
            loadingMore = false
        }
    }
}

/** Quante carte più giocate mostra il Metagame. */
private const val META_CARDS = 8

@Composable
private fun Archive(onOpen: (Int) -> Unit, onPlayer: (String) -> Unit) {
    val vm = appViewModel { ArchiveViewModel(it) }
    val f = vm.filter
    var card by remember { mutableStateOf<CardInfo?>(null) }
    card?.let { CardImageDialog(it.query, it, onDismiss = { card = null }) }
    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(top = 12.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            ChoiceChip(
                label = stringResource(R.string.events_format),
                options = vm.formats.map { it to it },
                selected = f.format,
                onSelect = { value -> vm.update { it.copy(format = value) } },
                allLabel = stringResource(R.string.archive_all_formats),
            )
            ChoiceChip(
                label = stringResource(R.string.events_period),
                options = ARCHIVE_PERIODS.map { (days, label) -> "$days" to stringResource(label) },
                selected = "${f.days}",
                onSelect = { value -> vm.update { it.copy(days = value.toInt()) } },
            )
            ChoiceChip(
                label = stringResource(R.string.archive_position),
                options = TOPS.map { (top, label) -> "$top" to stringResource(label) },
                selected = "${f.top}",
                onSelect = { value -> vm.update { it.copy(top = value.toInt()) } },
            )
        }
        Row(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(
                value = f.archetype,
                onValueChange = { text -> vm.update(debounce = true) { it.copy(archetype = text) } },
                label = { Text(stringResource(R.string.archive_archetype), maxLines = 1, overflow = TextOverflow.Ellipsis) },
                singleLine = true,
                modifier = Modifier.weight(1f),
            )
            OutlinedTextField(
                value = f.card,
                onValueChange = { text -> vm.update(debounce = true) { it.copy(card = text) } },
                label = { Text(stringResource(R.string.archive_card), maxLines = 1, overflow = TextOverflow.Ellipsis) },
                singleLine = true,
                modifier = Modifier.weight(1f),
            )
        }
        Box(Modifier.fillMaxSize()) {
            Loaded(vm.state, { vm.load() }) { decks ->
                LazyColumn(
                    contentPadding = PaddingValues(16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.fillMaxSize(),
                ) {
                    if (f.format.isEmpty()) {
                        item(key = "meta-formato") {
                            Text(
                                stringResource(R.string.archive_meta_pick_format),
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                    vm.meta?.takeIf { it.totalLists > 0 }?.let { meta ->
                        item(key = "meta") {
                            MetaPanel(
                                meta,
                                cards = vm.topCards,
                                onArchetype = { name -> vm.update { it.copy(archetype = name) } },
                                onCard = { card = it },
                            )
                        }
                    }
                    vm.matchups?.takeIf { it.matches > 0 && it.archetypes.size >= 2 }?.let { m ->
                        item(key = "matchup") { MatchupPanel(m) }
                    }
                    if (decks.isEmpty()) {
                        item(key = "vuoto") {
                            Text(
                                stringResource(R.string.archive_empty),
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(vertical = 24.dp),
                            )
                        }
                    }
                    items(decks, key = { it.decklistId }) { ArchiveDeckCard(it, onClick = { onOpen(it.decklistId) }, onPlayer = onPlayer) }
                    if (decks.size < vm.total) {
                        item(key = "altre") {
                            SoftButton(onClick = vm::more, enabled = !vm.loadingMore, modifier = Modifier.fillMaxWidth()) {
                                Text(stringResource(R.string.archive_more, vm.total - decks.size))
                            }
                        }
                    }
                }
            }
            if (vm.searching) LinearProgressIndicator(Modifier.fillMaxWidth().align(Alignment.TopCenter))
        }
    }
}

/**
 * Il metagame dell'archivio: gli archetipi più giocati (si toccano per filtrare)
 * e le carte più usate (si toccano per vederle, come il passaggio del mouse sul sito).
 */
@Composable
private fun MetaPanel(
    meta: ArchiveMeta,
    cards: Map<String, CardInfo>,
    onArchetype: (String) -> Unit,
    onCard: (CardInfo) -> Unit,
) {
    Panel {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stringResource(R.string.archive_meta_title), style = MaterialTheme.typography.titleMedium)
            Text(
                pluralStringResource(R.plurals.archive_lists, meta.totalLists, meta.totalLists),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            val top = meta.archetypes.take(8)
            top.firstOrNull()?.let { a ->
                // Il più giocato è la tessera piena, come nel mosaico del sito.
                Surface(onClick = { onArchetype(a.archetype) }, color = Suit.Meta.color, contentColor = Brand.Bg, shape = RoundedCornerShape(12.dp)) {
                    Column(Modifier.fillMaxWidth().padding(14.dp)) {
                        Text(stringResource(R.string.archive_most_played), style = MaterialTheme.typography.labelLarge)
                        Text(a.archetype, style = MaterialTheme.typography.headlineMedium)
                        Text(percent(a.share), Modifier.padding(top = 22.dp), style = bigNumber(46.sp))
                    }
                }
            }
            top.drop(1).chunked(2).forEach { pair ->
                Row(Modifier.height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    pair.forEach { a ->
                        Surface(
                            onClick = { onArchetype(a.archetype) },
                            color = Brand.Panel2,
                            contentColor = Brand.Ink,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.weight(1f).fillMaxHeight(),
                        ) {
                            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.SpaceBetween) {
                                Text(a.archetype, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                                Text(percent(a.share), Modifier.padding(top = 12.dp), style = bigNumber(24.sp), color = Suit.Meta.color)
                            }
                        }
                    }
                    if (pair.size == 1) Spacer(Modifier.weight(1f))
                }
            }
            if (meta.topCards.isNotEmpty()) {
                Text(
                    stringResource(R.string.archive_top_cards),
                    style = MaterialTheme.typography.labelLarge,
                    modifier = Modifier.padding(top = 10.dp),
                )
                if (cards.isNotEmpty()) {
                    Text(
                        stringResource(R.string.archive_top_cards_hint),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                meta.topCards.take(META_CARDS).forEach { card ->
                    val found = cards[card.name.lowercase()]
                    Row(
                        Modifier.fillMaxWidth()
                            .then(if (found != null) Modifier.clickable { onCard(found) } else Modifier)
                            .padding(vertical = 6.dp),
                    ) {
                        Text(
                            card.name,
                            modifier = Modifier.weight(1f),
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            color = if (found != null) Brand.Accent else MaterialTheme.colorScheme.onSurface,
                        )
                        Text(
                            "${percent(card.share)} · ${String.format(Locale.getDefault(), "%.1f", card.copies)}×",
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
    }
}

fun percent(value: Double): String = String.format(Locale.getDefault(), "%.1f%%", value)

/**
 * Una lista dell'archivio: posizione, archetipo, chi l'ha giocata e dove. Il
 * nome del giocatore, se ha un account, porta al suo profilo pubblico.
 */
@Composable
fun ArchiveDeckCard(d: ArchiveDeck, onClick: () -> Unit, onPlayer: (String) -> Unit) {
    Surface(
        color = Brand.Panel,
        shape = RoundedCornerShape(16.dp),
        modifier = Modifier.fillMaxWidth().clickable(onClick = onClick),
    ) {
        Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.width(52.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Text("#${d.position}", style = MaterialTheme.typography.titleLarge, color = Suit.Meta.color)
                if (d.players > 0) {
                    Text(
                        stringResource(R.string.archive_of_players, d.players),
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(
                    d.archetype.ifBlank { stringResource(R.string.archive_no_archetype) },
                    style = MaterialTheme.typography.titleMedium,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Row(verticalAlignment = Alignment.CenterVertically) {
                    val profile = d.playerPublicId
                    if (d.playerName.isNotBlank()) {
                        Text(
                            d.playerName,
                            color = if (profile != null) Brand.Accent else MaterialTheme.colorScheme.onSurface,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f, fill = false)
                                .then(if (profile != null) Modifier.clickable { onPlayer(profile) } else Modifier),
                        )
                    }
                    if (d.record.isNotBlank()) Text(if (d.playerName.isNotBlank()) " · ${d.record}" else d.record)
                }
                Text(
                    listOfNotNull(d.tournamentName, Formats.date(d.startsOn), d.storeName).joinToString(" · "),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }
}
