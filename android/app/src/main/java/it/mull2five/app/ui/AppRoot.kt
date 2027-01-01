package it.mull2five.app.ui

import android.Manifest
import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.StringRes
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.navigation.NamedNavArgument
import androidx.navigation.NavBackStackEntry
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavGraphBuilder
import androidx.navigation.NavHostController
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import it.mull2five.app.AppContainer
import it.mull2five.app.Incoming
import it.mull2five.app.R
import it.mull2five.app.ui.account.AccountScreen
import it.mull2five.app.ui.decks.DeckEditorScreen
import it.mull2five.app.ui.decks.DecksScreen
import it.mull2five.app.ui.discover.ArchiveDeckScreen
import it.mull2five.app.ui.discover.CircuitScreen
import it.mull2five.app.ui.discover.DISCOVER_SUITS
import it.mull2five.app.ui.discover.DiscoverScreen
import it.mull2five.app.ui.discover.ManifestationScreen
import it.mull2five.app.ui.discover.StoreScreen
import it.mull2five.app.ui.event.EventScreen
import it.mull2five.app.ui.events.EventsScreen
import it.mull2five.app.ui.inbox.InboxScreen
import it.mull2five.app.ui.inbox.LocalOpenInbox
import it.mull2five.app.ui.inbox.routeOf
import it.mull2five.app.ui.login.AuthEvent
import it.mull2five.app.ui.login.AuthViewModel
import it.mull2five.app.ui.login.GoogleSignupScreen
import it.mull2five.app.ui.login.LoginScreen
import it.mull2five.app.ui.manage.JudgeScreen
import it.mull2five.app.ui.manage.JudgeViewModel
import it.mull2five.app.ui.manage.ManageListScreen
import it.mull2five.app.ui.manage.ManageScreen
import it.mull2five.app.ui.manage.showsJudgeTab
import it.mull2five.app.ui.mine.MyRegistrationsScreen
import it.mull2five.app.ui.mine.MyTournamentScreen
import it.mull2five.app.ui.profile.PlayerScreen
import it.mull2five.app.ui.profile.ProfileScreen
import it.mull2five.app.ui.profile.StatsScreen
import it.mull2five.app.ui.results.ResultsScreen
import it.mull2five.app.ui.theme.Brand
import it.mull2five.app.ui.theme.LocalSuit
import it.mull2five.app.ui.theme.Suit
import it.mull2five.app.ui.tickets.NewTicketScreen
import it.mull2five.app.ui.tickets.TicketScreen
import it.mull2five.app.ui.tickets.TicketsScreen
import java.net.URLEncoder
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first

object Routes {
    const val EVENTS = "eventi"
    const val DISCOVER = "scopri"
    const val MINE = "iscrizioni"
    const val PROFILE = "profilo"
    const val LOGIN = "accesso"
    const val GOOGLE_SIGNUP = "google"
    const val EVENT = "evento/{id}?iscriviti={iscriviti}"
    const val MY_TOURNAMENT = "torneo/{id}"
    const val RESULTS = "risultati/{id}"
    const val STORE = "negozio/{slug}"
    const val CIRCUIT = "circuito/{slug}"
    const val MANIFESTATION = "manifestazione/{slug}"
    const val ARCHIVE_DECK = "lista-archivio/{id}"
    const val STATS = "statistiche"
    const val PLAYER = "giocatore/{slug}"
    const val DECKS = "liste"
    const val DECK_EDITOR = "lista/{id}"
    const val ACCOUNT = "account"
    const val TICKETS = "segnalazioni"
    const val TICKET = "segnalazione/{id}"
    const val NEW_TICKET = "nuova-segnalazione?profilo={profilo}"
    const val INBOX = "campanella"
    const val MANAGE_LIST = "gestione"
    const val MANAGE = "gestione/{id}?tavolo={tavolo}"
    const val JUDGE = "arbitra"

    fun event(id: Int, register: Boolean = false) = "evento/$id?iscriviti=$register"
    fun myTournament(id: Int) = "torneo/$id"
    fun results(id: Int) = "risultati/$id"

    /** Con un tavolo, la gestione si apre già su quello. */
    fun manage(id: Int, table: Int = 0) = "gestione/$id?tavolo=$table"
    // URLEncoder e non Uri: uno slug non ha spazi, e così si prova senza telefono (RouteOfTest).
    fun store(slug: String) = "negozio/${URLEncoder.encode(slug, "UTF-8")}"
    fun circuit(slug: String) = "circuito/${Uri.encode(slug)}"
    fun manifestation(slug: String) = "manifestazione/${Uri.encode(slug)}"
    fun archiveDeck(id: Int) = "lista-archivio/$id"
    fun player(publicId: String) = "giocatore/${Uri.encode(publicId)}"

    /** 0 è una lista nuova. */
    fun deckEditor(id: Int) = "lista/$id"
    fun ticket(id: Int) = "segnalazione/$id"
    fun newTicket(profileRequest: Boolean = false) = "nuova-segnalazione?profilo=$profileRequest"
}

/** Il colore di ogni schermata, come `data-suit` sul sito. Null: la gestione, che resta nera. */
private fun suitOf(route: String?, discoverTab: Int = 0): Suit? = when (route) {
    Routes.DISCOVER -> DISCOVER_SUITS[discoverTab]
    Routes.RESULTS, Routes.ARCHIVE_DECK -> Suit.Meta
    Routes.STORE -> Suit.Shops
    Routes.CIRCUIT -> Suit.Series
    Routes.MANAGE_LIST, Routes.MANAGE, Routes.JUDGE -> null
    null, Routes.EVENTS, Routes.EVENT, Routes.MANIFESTATION, Routes.LOGIN, Routes.GOOGLE_SIGNUP -> Suit.Play
    else -> Suit.Me
}

/** Una schermata col colore della sua parte. */
private fun NavGraphBuilder.screen(
    route: String,
    arguments: List<NamedNavArgument> = emptyList(),
    content: @Composable (NavBackStackEntry) -> Unit,
) = composable(route, arguments) { entry ->
    CompositionLocalProvider(LocalSuit provides suitOf(route)) { content(entry) }
}

private data class TabItem(val route: String, val icon: ImageVector, @StringRes val label: Int)

private val tabs = listOf(
    TabItem(Routes.EVENTS, Icons.Filled.DateRange, R.string.tab_events),
    TabItem(Routes.DISCOVER, Icons.Filled.Search, R.string.tab_discover),
    TabItem(Routes.MINE, Icons.AutoMirrored.Filled.List, R.string.tab_mine),
    TabItem(Routes.PROFILE, Icons.Filled.Person, R.string.tab_profile),
)

/** In fondo, e solo mentre c'è un torneo in corso in cui si lavora: le altre non si spostano. */
private val judgeTab = TabItem(Routes.JUDGE, Gavel, R.string.tab_judge)

/** Ogni quanto si guarda se è cominciato un torneo da arbitrare, con l'app aperta. */
private const val JUDGE_CHECK_MS = 120_000L

private val idArgument = listOf(navArgument("id") { type = NavType.IntType })
private val slugArgument = listOf(navArgument("slug") { type = NavType.StringType })

private fun NavBackStackEntry.id(): Int = arguments?.getInt("id") ?: 0
private fun NavBackStackEntry.slug(): String = arguments?.getString("slug").orEmpty()

@Composable
fun AppRoot(container: AppContainer) {
    val nav = rememberNavController()
    CompositionLocalProvider(LocalContainer provides container, LocalOpenInbox provides { nav.navigate(Routes.INBOX) }) {
        // Fuori dal NavHost: l'accesso vale per tutta l'attività, e il ritorno da
        // Google può arrivare mentre si guarda qualunque schermata.
        val auth = appViewModel { AuthViewModel(it) }
        // Una scheda si raggiunge cambiando scheda, il resto aprendolo sopra.
        val openRoute: (String) -> Unit = { route ->
            if (tabs.any { it.route == route }) nav.switchTab(route) else nav.navigate(route)
        }

        val context = LocalContext.current
        val incoming by container.incoming.collectAsStateWithLifecycle()
        LaunchedEffect(incoming) {
            // Il NavHost sta dentro lo Scaffold e prende il grafo poco dopo: lo si aspetta.
            nav.currentBackStackEntryFlow.first()
            when (val link = incoming) {
                is Incoming.OpenTournament ->
                    container.attempt { link.ref.toIntOrNull() ?: container.api.tournamentByRef(link.ref).id }
                        .onSuccess { nav.navigate(Routes.event(it, link.register)) }
                        .onFailure { Toast.makeText(context, container.messageOf(it), Toast.LENGTH_LONG).show() }
                is Incoming.GoogleReturn -> auth.finishGoogle(link)
                is Incoming.FromBell -> {
                    openRoute(routeOf(link.url) ?: Routes.INBOX)
                    if (link.id > 0) {
                        container.attempt { container.api.markNotificationsRead(listOf(link.id)) }
                            .onSuccess { container.inbox.setUnread(it.unread) }
                    }
                }
                null -> return@LaunchedEffect
            }
            container.incoming.value = null
        }

        // Appena si entra: il numero sulla campanella e, da Android 13, il permesso
        // per le notifiche del telefono, chiesto una volta sola.
        val user by container.session.user.collectAsStateWithLifecycle()
        val askNotifications = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
        LaunchedEffect(user?.id) {
            if (user == null) return@LaunchedEffect
            // Prima di registrare il telefono: `showNew` segna il punto di partenza
            // della campanella. Senza, il primo messaggio che arriva — l'iscrizione
            // appena fatta — verrebbe preso per quel punto e non comparirebbe fra
            // le notifiche del telefono.
            container.attempt { container.inbox.showNew() }
            // Con Firebase, il server sveglia questo telefono per chi è appena entrato.
            container.attempt { container.inbox.registerDevice() }
            container.attempt { container.tellLanguage() }
            if (container.inbox.needsPermissionPrompt()) {
                container.inbox.permissionAsked()
                askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
        LaunchedEffect(auth) {
            nav.currentBackStackEntryFlow.first()
            auth.events.collect { event ->
                when (event) {
                    AuthEvent.SignedIn -> {
                        nav.popBackStack(Routes.GOOGLE_SIGNUP, inclusive = true)
                        nav.popBackStack(Routes.LOGIN, inclusive = true)
                    }
                    AuthEvent.NeedsGoogleSignup -> nav.navigate(Routes.GOOGLE_SIGNUP)
                }
            }
        }

        val entry by nav.currentBackStackEntryAsState()
        val route = entry?.destination?.route

        val judge = appViewModel { JudgeViewModel(it) }
        val acting by container.session.acting.collectAsStateWithLifecycle()
        val owner = LocalLifecycleOwner.current
        LaunchedEffect(user?.id, owner) {
            owner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
                while (true) {
                    judge.check()
                    delay(JUDGE_CHECK_MS)
                }
            }
        }
        // Finito l'ultimo torneo la scheda sparisce: chi ci stava sopra va fra le sue iscrizioni.
        val nothingToJudge = judge.running?.isEmpty() == true
        LaunchedEffect(route, nothingToJudge) {
            if (route == Routes.JUDGE && nothingToJudge) nav.switchTab(Routes.MINE)
        }
        val shownTabs = if (showsJudgeTab(judge.running, acting != null) || route == Routes.JUDGE) tabs + judgeTab else tabs
        // Fuori dalla schermata: il colore della scheda "Scopri" in basso segue la sua sezione.
        var discoverTab by rememberSaveable { mutableIntStateOf(0) }
        val suit = suitOf(route, discoverTab)
        val back: () -> Unit = { nav.popBackStack() }
        val openEvent: (Int) -> Unit = { nav.navigate(Routes.event(it)) }
        Scaffold(
            contentWindowInsets = WindowInsets(0),
            bottomBar = { if (shownTabs.any { it.route == route }) TabBar(nav, shownTabs, route, suit ?: Suit.Play) },
        ) { padding ->
            NavHost(
                nav,
                startDestination = Routes.EVENTS,
                modifier = Modifier.padding(padding).consumeWindowInsets(padding),
            ) {
                screen(Routes.EVENTS) {
                    EventsScreen(onOpen = openEvent)
                }
                screen(
                    Routes.EVENT,
                    arguments = listOf(
                        navArgument("id") { type = NavType.IntType },
                        navArgument("iscriviti") { type = NavType.BoolType; defaultValue = false },
                    ),
                ) { backStack ->
                    val id = backStack.id()
                    EventScreen(
                        id = id,
                        openRegistration = backStack.arguments?.getBoolean("iscriviti") == true,
                        onBack = back,
                        // Al ritorno dall'accesso la pagina apre da sola il modulo d'iscrizione.
                        onLogin = { nav.navigate(Routes.LOGIN) },
                        onOpenMine = { nav.navigate(Routes.myTournament(id)) },
                        onResults = { nav.navigate(Routes.results(id)) },
                        onStore = { nav.navigate(Routes.store(it)) },
                        onCircuit = { nav.navigate(Routes.circuit(it)) },
                        onManifestation = { nav.navigate(Routes.manifestation(it)) },
                    )
                }
                screen(Routes.RESULTS, arguments = idArgument) { backStack ->
                    val id = backStack.id()
                    ResultsScreen(id, onBack = back, onEvent = { openEvent(id) })
                }

                screen(Routes.DISCOVER) {
                    DiscoverScreen(
                        tab = discoverTab,
                        onTab = { discoverTab = it },
                        onStore = { nav.navigate(Routes.store(it)) },
                        onCircuit = { nav.navigate(Routes.circuit(it)) },
                        onDeck = { nav.navigate(Routes.archiveDeck(it)) },
                        onPlayer = { nav.navigate(Routes.player(it)) },
                    )
                }
                screen(Routes.STORE, arguments = slugArgument) { backStack ->
                    StoreScreen(backStack.slug(), onBack = back, onEvent = openEvent)
                }
                screen(Routes.CIRCUIT, arguments = slugArgument) { backStack ->
                    CircuitScreen(backStack.slug(), onBack = back, onEvent = openEvent)
                }
                screen(Routes.MANIFESTATION, arguments = slugArgument) { backStack ->
                    ManifestationScreen(backStack.slug(), onBack = back, onEvent = openEvent)
                }
                screen(Routes.ARCHIVE_DECK, arguments = idArgument) { backStack ->
                    ArchiveDeckScreen(
                        backStack.id(),
                        onBack = back,
                        onResults = { nav.navigate(Routes.results(it)) },
                        onPlayer = { nav.navigate(Routes.player(it)) },
                    )
                }
                screen(Routes.PLAYER, arguments = slugArgument) { backStack ->
                    PlayerScreen(backStack.slug(), onBack = back, onTournament = { id, completed ->
                        nav.navigate(if (completed) Routes.results(id) else Routes.event(id))
                    })
                }

                screen(Routes.MINE) {
                    MyRegistrationsScreen(
                        onOpen = { nav.navigate(Routes.myTournament(it)) },
                        onLogin = { nav.navigate(Routes.LOGIN) },
                        onBrowse = { nav.switchTab(Routes.EVENTS) },
                        onManage = { nav.navigate(Routes.MANAGE_LIST) },
                    )
                }
                screen(Routes.MY_TOURNAMENT, arguments = idArgument) { backStack ->
                    val id = backStack.id()
                    MyTournamentScreen(
                        id = id,
                        onBack = back,
                        onOpenEvent = { openEvent(id) },
                        onResults = { nav.navigate(Routes.results(id)) },
                    )
                }

                // Gestire un torneo: solo chi è nello staff ci arriva, e il server controlla a ogni chiamata.
                screen(Routes.MANAGE_LIST) {
                    ManageListScreen(onBack = back, onOpen = { nav.navigate(Routes.manage(it)) })
                }
                screen(
                    Routes.MANAGE,
                    arguments = idArgument + navArgument("tavolo") { type = NavType.IntType; defaultValue = 0 },
                ) { backStack ->
                    // Da qui un torneo si avvia e si chiude: la scheda "Arbitra" compare o sparisce subito.
                    DisposableEffect(Unit) { onDispose { judge.checkNow() } }
                    ManageScreen(backStack.id(), backStack.arguments?.getInt("tavolo") ?: 0, onBack = back)
                }
                screen(Routes.JUDGE) {
                    JudgeScreen(judge, onOpen = { id, table -> nav.navigate(Routes.manage(id, table)) })
                }

                screen(Routes.PROFILE) {
                    ProfileScreen(
                        onLogin = { nav.navigate(Routes.LOGIN) },
                        onStats = { nav.navigate(Routes.STATS) },
                        onDecks = { nav.navigate(Routes.DECKS) },
                        onTickets = { nav.navigate(Routes.TICKETS) },
                        onAccount = { nav.navigate(Routes.ACCOUNT) },
                        onLoggedOut = { nav.switchTab(Routes.EVENTS) },
                    )
                }
                screen(Routes.STATS) {
                    StatsScreen(onBack = back, onTournament = { id, completed ->
                        nav.navigate(if (completed) Routes.results(id) else Routes.event(id))
                    })
                }
                screen(Routes.DECKS) {
                    DecksScreen(onBack = back, onOpen = { nav.navigate(Routes.deckEditor(it)) })
                }
                screen(Routes.DECK_EDITOR, arguments = idArgument) { backStack ->
                    DeckEditorScreen(backStack.id(), onBack = back)
                }
                screen(Routes.ACCOUNT) {
                    AccountScreen(
                        onBack = back,
                        onRequestProfile = { nav.navigate(Routes.newTicket(profileRequest = true)) },
                        onSignedOut = back,
                    )
                }
                screen(Routes.TICKETS) {
                    TicketsScreen(
                        onBack = back,
                        onOpen = { nav.navigate(Routes.ticket(it)) },
                        onNew = { nav.navigate(Routes.newTicket()) },
                    )
                }
                screen(Routes.TICKET, arguments = idArgument) { backStack ->
                    TicketScreen(backStack.id(), onBack = back)
                }
                screen(
                    Routes.NEW_TICKET,
                    arguments = listOf(navArgument("profilo") { type = NavType.BoolType; defaultValue = false }),
                ) { backStack ->
                    NewTicketScreen(
                        profileRequest = backStack.arguments?.getBoolean("profilo") == true,
                        onBack = back,
                        // Aperta la segnalazione, si va alla conversazione al posto del modulo.
                        onCreated = { id ->
                            nav.popBackStack()
                            nav.navigate(Routes.ticket(id))
                        },
                    )
                }

                screen(Routes.INBOX) {
                    InboxScreen(onBack = back, onOpen = openRoute)
                }

                screen(Routes.LOGIN) {
                    LoginScreen(auth, onBack = back)
                }
                screen(Routes.GOOGLE_SIGNUP) {
                    GoogleSignupScreen(auth, onBack = back)
                }
            }
        }
    }
}

@Composable
private fun TabBar(nav: NavHostController, tabs: List<TabItem>, route: String?, suit: Suit) {
    NavigationBar {
        tabs.forEach { tab ->
            NavigationBarItem(
                selected = route == tab.route,
                onClick = { nav.switchTab(tab.route) },
                icon = { Icon(tab.icon, contentDescription = null) },
                // Con cinque schede "Anmeldungen" andrebbe a capo a metà parola: si stringe.
                label = {
                    val color = LocalContentColor.current
                    BasicText(
                        stringResource(tab.label),
                        style = LocalTextStyle.current,
                        color = { color },
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        autoSize = TextAutoSize.StepBased(minFontSize = 9.sp, maxFontSize = 12.sp, stepSize = 0.5.sp),
                    )
                },
                colors = NavigationBarItemDefaults.colors(
                    indicatorColor = suit.color,
                    selectedIconColor = Brand.Bg,
                    selectedTextColor = Brand.Ink,
                    unselectedIconColor = Brand.Muted,
                    unselectedTextColor = Brand.Muted,
                ),
            )
        }
    }
}

/** Le schede in basso tengono ognuna la sua storia, come nelle app di sistema. */
private fun NavHostController.switchTab(route: String) {
    navigate(route) {
        popUpTo(graph.findStartDestination().id) { saveState = true }
        launchSingleTop = true
        restoreState = true
    }
}
