package com.vault3d.app.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vault3d.app.Vault
import com.vault3d.app.data.Appearance
import com.vault3d.app.update.UpdateState
import com.vault3d.app.update.UpdateWorker
import com.vault3d.app.update.Updater
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(vault: Vault, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val session by vault.session.collectAsStateWithLifecycle()
    val appearance by vault.prefs.appearance.collectAsStateWithLifecycle()
    val autoUpdate by vault.prefs.autoUpdate.collectAsStateWithLifecycle()
    val beta by vault.prefs.betaUpdates.collectAsStateWithLifecycle()
    val update by vault.updater.state.collectAsStateWithLifecycle()
    val installError by Updater.installEvents.collectAsStateWithLifecycle()
    var canInstall by remember { mutableStateOf(vault.updater.canInstall()) }
    var confirmSignOut by remember { mutableStateOf(false) }

    // Back from Android's "Install unknown apps" setting.
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { canInstall = vault.updater.canInstall() }

    LaunchedEffect(Unit) {
        if (vault.updater.canSelfUpdate && update is UpdateState.Idle) vault.updater.check(beta)
    }

    Scaffold(
        topBar = {
            TopAppBar(
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") } },
                title = { Text("Settings") },
            )
        },
    ) { padding ->
        LazyColumn(
            Modifier.fillMaxSize().padding(padding),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            item {
                Group("Account") {
                    session?.let { s ->
                        Text(s.user.displayName, style = MaterialTheme.typography.titleMedium)
                        Text("${s.user.username} · ${if (s.user.isAdmin) "Admin" else "Member"}", color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(s.server.removeSuffix("/"), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    OutlinedButton(onClick = { confirmSignOut = true }) { Text("Sign Out", color = MaterialTheme.colorScheme.error) }
                }
            }
            item {
                Group("Appearance") {
                    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                        Appearance.entries.forEachIndexed { i, a ->
                            SegmentedButton(
                                selected = appearance == a,
                                onClick = { vault.prefs.setAppearance(a) },
                                shape = SegmentedButtonDefaults.itemShape(i, Appearance.entries.size),
                            ) { Text(a.label) }
                        }
                    }
                }
            }
            item {
                Group("Updates") {
                    Text("Version ${vault.updater.currentVersion}")
                    if (!vault.updater.canSelfUpdate) {
                        Text("This is a development build, so it doesn't update itself.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    } else {
                        UpdatePanel(vault, update, canInstall, installError, beta)
                        Toggle("Check for updates automatically", "Once a day. Updates are only installed when you choose.", autoUpdate) {
                            vault.prefs.setAutoUpdate(it)
                            UpdateWorker.schedule(context, it)
                        }
                        Toggle("Beta updates", "Also offer releases marked as pre-releases on GitHub.", beta) {
                            vault.prefs.setBetaUpdates(it)
                            scope.launch { vault.updater.check(it) }
                        }
                    }
                }
            }
        }
    }

    if (confirmSignOut) {
        ConfirmDialog(
            title = "Sign Out?",
            text = "This phone's token is revoked on the server. You'll need your password to sign in again.",
            confirm = "Sign Out",
            destructive = true,
            onConfirm = { scope.launch { vault.signOut() } },
            onDismiss = { confirmSignOut = false },
        )
    }
}

@Composable
private fun UpdatePanel(vault: Vault, state: UpdateState, canInstall: Boolean, installError: String?, beta: Boolean) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    when (state) {
        UpdateState.Idle, UpdateState.UpToDate -> Row(verticalAlignment = Alignment.CenterVertically) {
            Text(if (state == UpdateState.UpToDate) "3DVault is up to date." else "", modifier = Modifier.weight(1f))
            TextButton(onClick = { scope.launch { vault.updater.check(beta) } }) { Text("Check Now") }
        }
        UpdateState.Checking -> Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Checking GitHub…", modifier = Modifier.weight(1f))
            LinearProgressIndicator(Modifier.widthIn(max = 120.dp))
        }
        is UpdateState.Available -> Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("3DVault ${state.update.version} is available.", style = MaterialTheme.typography.titleMedium)
            if (state.update.notes.isNotBlank()) {
                Text(state.update.notes.take(1500), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            if (!canInstall) {
                Text(
                    "Android needs your permission for 3DVault to install its own updates. Turn on \"Allow from this source\", then come back.",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Button(onClick = { context.startActivity(vault.updater.openInstallPermission()) }) { Text("Allow Updates") }
            } else {
                Button(onClick = { scope.launch { vault.updater.downloadAndInstall(state.update) } }) { Text("Download and Install") }
            }
            if (installError != null) Text(installError, color = MaterialTheme.colorScheme.error)
            TextButton(onClick = { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(state.update.page))) }) { Text("View on GitHub") }
        }
        is UpdateState.Downloading -> Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("Downloading ${state.update.version}…")
            LinearProgressIndicator(progress = { state.progress }, modifier = Modifier.fillMaxWidth(), gapSize = 0.dp, drawStopIndicator = {})
        }
        is UpdateState.Installing -> Text("Installing ${state.update.version}. Android may ask you to confirm.")
        is UpdateState.Failed -> Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(state.message, color = MaterialTheme.colorScheme.error)
            Row {
                state.update?.let { u -> TextButton(onClick = { scope.launch { vault.updater.downloadAndInstall(u) } }) { Text("Try Again") } }
                TextButton(onClick = { scope.launch { vault.updater.check(beta) } }) { Text("Check Again") }
            }
        }
    }
}

@Composable
private fun Group(title: String, content: @Composable () -> Unit) {
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
        modifier = Modifier.widthIn(max = 600.dp).fillMaxWidth(),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(title.uppercase(), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            content()
        }
    }
}

@Composable
private fun Toggle(title: String, detail: String, on: Boolean, set: (Boolean) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f).padding(end = 12.dp)) {
            Text(title)
            Text(detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Switch(checked = on, onCheckedChange = set)
    }
}
