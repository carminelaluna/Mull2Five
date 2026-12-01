package it.mull2five.app.ui.account

import android.content.Context
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccountCircle
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import it.mull2five.app.AppContainer
import it.mull2five.app.BuildConfig
import it.mull2five.app.R
import it.mull2five.app.data.ActingProfile
import it.mull2five.app.data.GoogleStatus
import it.mull2five.app.data.ManagedProfile
import it.mull2five.app.data.Pkce
import it.mull2five.app.data.User
import it.mull2five.app.ui.ActingBanner
import it.mull2five.app.ui.InfoRow
import it.mull2five.app.ui.Load
import it.mull2five.app.ui.Loaded
import it.mull2five.app.ui.Notice
import it.mull2five.app.ui.Panel
import it.mull2five.app.ui.SectionTitle
import it.mull2five.app.ui.SubScreen
import it.mull2five.app.ui.UiText
import it.mull2five.app.ui.appViewModel
import it.mull2five.app.ui.asString
import it.mull2five.app.ui.openInTab
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

data class AccountData(
    val user: User,
    val google: GoogleStatus?,
    val profiles: List<ManagedProfile>,
    val minAge: Int,
)

sealed interface AccountEffect {
    data class Open(val url: String) : AccountEffect
    data object SaveExport : AccountEffect
    data object SignedOut : AccountEffect
}

/** L'account (la parte "Account e privacy" di my-registrations.html): accesso, profili dei figli, dati. */
class AccountViewModel(private val c: AppContainer) : ViewModel() {
    var state by mutableStateOf<Load<AccountData>>(Load.Loading)
        private set
    var busy by mutableStateOf(false)
        private set
    var message by mutableStateOf<UiText?>(null)
        private set
    var messageIsError by mutableStateOf(false)
        private set
    val acting = c.session.acting

    private var pendingExport: String? = null
    private val _effects = Channel<AccountEffect>(Channel.BUFFERED)
    val effects = _effects.receiveAsFlow()

    init {
        load()
        // Il ritorno da Google arriva all'attività: l'esito passa da qui.
        viewModelScope.launch {
            c.googleLink.collect { outcome ->
                if (outcome != null) {
                    message = outcome.text
                    messageIsError = outcome.isError
                    c.googleLink.value = null
                    load()
                }
            }
        }
    }

    fun load() {
        viewModelScope.launch {
            if (state !is Load.Ready) state = Load.Loading
            c.attempt {
                AccountData(
                    user = c.api.me(),
                    google = c.attempt { c.api.googleStatus() }.getOrNull(),
                    profiles = c.attempt { c.api.profiles() }.getOrDefault(emptyList()),
                    minAge = c.attempt { c.api.rules() }.getOrNull()?.minAccountAge ?: 14,
                )
            }.onSuccess { state = Load.Ready(it) }
                .onFailure { if (state !is Load.Ready) state = Load.Failed(c.messageOf(it)) }
        }
    }

    /** "Collega Google": un biglietto per il giro, che torna all'app con un `code` (AuthViewModel). */
    fun linkGoogle() = act {
        val verifier = Pkce.newVerifier()
        val challenge = Pkce.challenge(verifier)
        val ticket = c.api.googleLinkTicket(challenge)
        c.session.googleVerifier = verifier
        c.session.googleLinking = true
        _effects.send(AccountEffect.Open(c.api.googleLinkUrl(BuildConfig.APPLICATION_ID, challenge, ticket)))
    }

    fun unlinkGoogle() = act {
        c.api.googleUnlink()
        note(R.string.account_google_unlinked)
        load()
    }

    fun clearMessage() {
        message = null
    }

    /** Password nuova da dentro l'account, con quella di adesso. Il server fa
     *  uscire gli altri dispositivi e dà a questo un token nuovo. */
    fun changePassword(current: String, new: String, done: () -> Unit) = act {
        c.session.save(c.api.changePassword(current, new))
        note(R.string.account_password_changed)
        done()
    }

    /** Email nuova: arriva un link alla casella nuova, e il cambio vale col clic. */
    fun changeEmail(newEmail: String, password: String, done: () -> Unit) = act {
        c.api.changeEmail(newEmail.trim(), password)
        note(R.string.account_email_sent)
        done()
    }

    /** Senza password (chi entra con Google), o se non la ricorda: il link per email, come "Password dimenticata?". */
    fun choosePassword() = act {
        val email = (state as? Load.Ready)?.value?.user?.email ?: return@act
        c.api.forgotPassword(email)
        note(R.string.account_password_sent)
    }

    fun actAs(profile: ManagedProfile) {
        c.session.actAs(ActingProfile(profile.id, profile.displayName))
        note(R.string.account_acting_now)
    }

    fun stopActing() = c.session.actAs(null)

    fun deleteProfile(profile: ManagedProfile) = act {
        c.api.deleteProfile(profile.id)
        if (c.session.acting.value?.id == profile.id) c.session.actAs(null)
        load()
    }

    /** I dati dell'account in un file: prima si chiedono al server, poi si sceglie dove salvarli. */
    fun export() = act {
        pendingExport = c.api.exportData()
        _effects.send(AccountEffect.SaveExport)
    }

    fun writeExport(context: Context, uri: Uri?) {
        val text = pendingExport ?: return
        pendingExport = null
        if (uri == null) return
        viewModelScope.launch {
            val saved = withContext(Dispatchers.IO) {
                runCatching { context.contentResolver.openOutputStream(uri)?.use { it.write(text.toByteArray()) } != null }
                    .getOrDefault(false)
            }
            if (saved) note(R.string.account_export_saved)
            else {
                message = UiText.Res(R.string.error_unexpected)
                messageIsError = true
            }
        }
    }

    fun logoutEverywhere() = act {
        c.api.logoutEverywhere()
        c.session.clear()
        _effects.send(AccountEffect.SignedOut)
    }

    fun deleteAccount() = act {
        c.api.deleteAccount()
        c.session.clear()
        _effects.send(AccountEffect.SignedOut)
    }

    private fun note(text: Int) {
        message = UiText.Res(text)
        messageIsError = false
    }

    private fun act(block: suspend () -> Unit) {
        if (busy) return
        busy = true
        message = null
        viewModelScope.launch {
            c.attempt { block() }.onFailure {
                message = UiText.Raw(c.messageOf(it))
                messageIsError = true
            }
            busy = false
        }
    }
}

private sealed interface Asking {
    data object LogoutAll : Asking
    data object Delete : Asking
    data class DropProfile(val profile: ManagedProfile) : Asking
}

@Composable
fun AccountScreen(onBack: () -> Unit, onRequestProfile: () -> Unit, onSignedOut: () -> Unit) {
    val vm = appViewModel { AccountViewModel(it) }
    val context = LocalContext.current
    val acting by vm.acting.collectAsStateWithLifecycle()
    val save = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri ->
        vm.writeExport(context, uri)
    }
    var asking by remember { mutableStateOf<Asking?>(null) }
    var form by remember { mutableStateOf<CredentialForm?>(null) }
    LaunchedEffect(vm) {
        vm.effects.collect {
            when (it) {
                is AccountEffect.Open -> context.openInTab(it.url)
                AccountEffect.SaveExport -> save.launch("mull2five-dati.json")
                AccountEffect.SignedOut -> onSignedOut()
            }
        }
    }

    SubScreen(stringResource(R.string.account_title), onBack) { padding ->
        Loaded(vm.state, vm::load, Modifier.padding(padding)) { data ->
            Column(
                Modifier.padding(padding).fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                // Con un modulo aperto l'errore lo mostra il modulo: qui sarebbe doppio.
                if (form == null) Notice(vm.message, vm.messageIsError)

                SectionTitle(stringResource(R.string.account_data))
                Panel {
                    Column {
                        InfoRow(Icons.Filled.AccountCircle, data.user.displayName, detail = data.user.email)
                        Text(
                            stringResource(R.string.account_name_note),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        if (data.google?.hasPassword != false) {
                            OutlinedButton(
                                onClick = { vm.clearMessage(); form = CredentialForm.Email },
                                enabled = !vm.busy,
                                modifier = Modifier.padding(top = 10.dp),
                            ) { Text(stringResource(R.string.account_email_change)) }
                        } else {
                            Text(
                                stringResource(R.string.account_email_needs_password),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(top = 10.dp),
                            )
                        }
                    }
                }

                SectionTitle(stringResource(R.string.account_access))
                Access(data.google, vm, onChangePassword = { vm.clearMessage(); form = CredentialForm.Password })

                SectionTitle(stringResource(R.string.account_profiles))
                val who = acting
                if (who != null) {
                    ActingBanner(who.name, onStop = vm::stopActing)
                } else {
                    Profiles(data, vm, onRequestProfile, onDrop = { asking = Asking.DropProfile(it) })
                }

                SectionTitle(stringResource(R.string.account_privacy))
                Panel {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text(
                            stringResource(R.string.account_export_text),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        OutlinedButton(onClick = vm::export, enabled = !vm.busy) { Text(stringResource(R.string.account_export)) }
                        OutlinedButton(onClick = { asking = Asking.LogoutAll }, enabled = !vm.busy) {
                            Text(stringResource(R.string.account_logout_all))
                        }
                        TextButton(onClick = { asking = Asking.Delete }, enabled = !vm.busy) {
                            Text(stringResource(R.string.account_delete), color = MaterialTheme.colorScheme.error)
                        }
                    }
                }
                Column(Modifier.padding(bottom = 24.dp)) {}
            }
        }
    }

    asking?.let { what ->
        val (title, text) = when (what) {
            Asking.LogoutAll -> stringResource(R.string.account_logout_all) to stringResource(R.string.account_logout_all_text)
            Asking.Delete -> stringResource(R.string.account_delete) to stringResource(R.string.account_delete_text)
            is Asking.DropProfile ->
                stringResource(R.string.account_profile_delete) to stringResource(R.string.account_profile_delete_text, what.profile.displayName)
        }
        AlertDialog(
            onDismissRequest = { asking = null },
            title = { Text(title) },
            text = { Text(text) },
            confirmButton = {
                TextButton(onClick = {
                    asking = null
                    when (what) {
                        Asking.LogoutAll -> vm.logoutEverywhere()
                        Asking.Delete -> vm.deleteAccount()
                        is Asking.DropProfile -> vm.deleteProfile(what.profile)
                    }
                }) { Text(stringResource(R.string.confirm), color = MaterialTheme.colorScheme.error) }
            },
            dismissButton = { TextButton(onClick = { asking = null }) { Text(stringResource(R.string.cancel)) } },
        )
    }

    when (form) {
        // Chi annulla si porta via anche l'errore, che altrimenti resterebbe in cima alla schermata.
        CredentialForm.Password -> PasswordForm(vm, onDone = { form = null }, onCancel = { vm.clearMessage(); form = null })
        CredentialForm.Email -> EmailForm(vm, onDone = { form = null }, onCancel = { vm.clearMessage(); form = null })
        null -> Unit
    }
}

private enum class CredentialForm { Password, Email }

@Composable
private fun SecretField(value: String, label: Int, isError: Boolean = false, supporting: String? = null, onChange: (String) -> Unit) {
    OutlinedTextField(
        value, onChange,
        label = { Text(stringResource(label)) },
        singleLine = true,
        isError = isError,
        visualTransformation = PasswordVisualTransformation(),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
        supportingText = supporting?.let { { Text(it) } },
        modifier = Modifier.fillMaxWidth(),
    )
}

/** L'errore del server dentro la finestra, dove si sta scrivendo. */
@Composable
private fun FormError(vm: AccountViewModel) {
    val text = vm.message?.takeIf { vm.messageIsError } ?: return
    Text(text.asString(), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun PasswordForm(vm: AccountViewModel, onDone: () -> Unit, onCancel: () -> Unit) {
    var current by rememberSaveable { mutableStateOf("") }
    var next by rememberSaveable { mutableStateOf("") }
    var repeat by rememberSaveable { mutableStateOf("") }
    val mismatch = repeat.isNotEmpty() && repeat != next
    AlertDialog(
        onDismissRequest = onCancel,
        title = { Text(stringResource(R.string.account_password_change)) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                SecretField(current, R.string.account_password_current) { current = it }
                SecretField(next, R.string.account_password_new, supporting = stringResource(R.string.signup_password_hint)) { next = it }
                SecretField(
                    repeat, R.string.account_password_repeat, isError = mismatch,
                    supporting = if (mismatch) stringResource(R.string.account_password_mismatch) else null,
                ) { repeat = it }
                FormError(vm)
            }
        },
        confirmButton = {
            TextButton(
                onClick = { vm.changePassword(current, next, onDone) },
                enabled = !vm.busy && current.isNotEmpty() && next.length >= 8 && next == repeat,
            ) { Text(stringResource(R.string.account_password_save)) }
        },
        dismissButton = { TextButton(onClick = onCancel) { Text(stringResource(R.string.cancel)) } },
    )
}

@Composable
private fun EmailForm(vm: AccountViewModel, onDone: () -> Unit, onCancel: () -> Unit) {
    var email by rememberSaveable { mutableStateOf("") }
    var password by rememberSaveable { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onCancel,
        title = { Text(stringResource(R.string.account_email_change)) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    stringResource(R.string.account_email_text),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                OutlinedTextField(
                    email, { email = it },
                    label = { Text(stringResource(R.string.account_email_new)) },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email),
                    modifier = Modifier.fillMaxWidth(),
                )
                SecretField(password, R.string.login_password) { password = it }
                FormError(vm)
            }
        },
        confirmButton = {
            TextButton(
                onClick = { vm.changeEmail(email, password, onDone) },
                enabled = !vm.busy && email.contains('@') && password.isNotEmpty(),
            ) { Text(stringResource(R.string.account_email_send)) }
        },
        dismissButton = { TextButton(onClick = onCancel) { Text(stringResource(R.string.cancel)) } },
    )
}

/** Come si entra: la password e Google. Chi ha una password la cambia da qui;
 *  chi non ce l'ha (o non la ricorda) riceve il link per email. */
@Composable
private fun Access(google: GoogleStatus?, vm: AccountViewModel, onChangePassword: () -> Unit) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Panel {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (google != null && (google.available || google.linked)) {
                if (google.linked) {
                    Text(stringResource(R.string.account_google_linked_as, google.email.ifBlank { "Google" }))
                    OutlinedButton(onClick = vm::unlinkGoogle, enabled = !vm.busy && google.hasPassword) {
                        Text(stringResource(R.string.account_google_unlink))
                    }
                    if (!google.hasPassword) {
                        Text(stringResource(R.string.account_google_needs_password), style = MaterialTheme.typography.bodySmall, color = muted)
                    }
                } else {
                    Text(stringResource(R.string.account_google_not_linked))
                    OutlinedButton(onClick = vm::linkGoogle, enabled = !vm.busy) { Text(stringResource(R.string.account_google_link)) }
                }
            }
            val hasPassword = google?.hasPassword != false
            Text(
                stringResource(if (hasPassword) R.string.account_password_text else R.string.account_password_none),
                style = MaterialTheme.typography.bodySmall,
                color = muted,
            )
            if (hasPassword) {
                OutlinedButton(onClick = onChangePassword, enabled = !vm.busy) { Text(stringResource(R.string.account_password_change)) }
                TextButton(onClick = vm::choosePassword, enabled = !vm.busy) { Text(stringResource(R.string.account_password_forgot)) }
            } else {
                OutlinedButton(onClick = vm::choosePassword, enabled = !vm.busy) { Text(stringResource(R.string.account_password_choose)) }
            }
        }
    }
}

/** I profili dei figli: sotto l'età minima non si apre un account, li iscrive e paga il genitore. */
@Composable
private fun Profiles(data: AccountData, vm: AccountViewModel, onRequest: () -> Unit, onDrop: (ManagedProfile) -> Unit) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Panel {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(stringResource(R.string.account_profiles_text, data.minAge), style = MaterialTheme.typography.bodySmall, color = muted)
            data.profiles.forEach { p ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(p.displayName)
                        Text(
                            pluralStringResource(R.plurals.account_profile_tournaments, p.registrations, p.registrations),
                            style = MaterialTheme.typography.bodySmall,
                            color = muted,
                        )
                    }
                    TextButton(onClick = { vm.actAs(p) }) { Text(stringResource(R.string.account_profile_manage)) }
                    if (p.registrations == 0) {
                        TextButton(onClick = { onDrop(p) }, enabled = !vm.busy) {
                            Text(stringResource(R.string.account_profile_delete), color = MaterialTheme.colorScheme.error)
                        }
                    }
                }
            }
            Text(stringResource(R.string.account_profile_request_text), style = MaterialTheme.typography.bodySmall, color = muted)
            OutlinedButton(onClick = onRequest) { Text(stringResource(R.string.account_profile_request)) }
        }
    }
}
