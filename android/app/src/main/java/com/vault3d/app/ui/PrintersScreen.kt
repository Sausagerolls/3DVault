package com.vault3d.app.ui

import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.border
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Fullscreen
import androidx.compose.material.icons.filled.Lightbulb
import androidx.compose.material.icons.outlined.Lightbulb
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.vault3d.app.Vault
import com.vault3d.app.api.HomeSwitch
import com.vault3d.app.prints.PrintNotifier
import com.vault3d.app.api.Machine
import com.vault3d.app.api.PrintJob
import com.vault3d.app.api.amsSlotLabel
import com.vault3d.app.api.bedCleared
import com.vault3d.app.api.cameraFrameUrl
import com.vault3d.app.api.cameraUrl
import com.vault3d.app.api.cancelJob
import com.vault3d.app.api.control
import com.vault3d.app.api.formatDuration
import com.vault3d.app.api.formatFinishTime
import com.vault3d.app.api.formatMoney
import com.vault3d.app.api.machines
import com.vault3d.app.api.printJobs
import com.vault3d.app.api.setLight
import com.vault3d.app.api.setPowerOffAfter
import com.vault3d.app.api.setSwitch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.Request
import kotlin.math.roundToInt
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.OutlinedTextField
import com.vault3d.app.api.Spool
import com.vault3d.app.api.spools
import com.vault3d.app.api.loadSpool
import com.vault3d.app.api.renameJob
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import com.vault3d.app.api.PRINT_SPEEDS
import com.vault3d.app.api.setSpeed
import androidx.compose.material3.TimePicker
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.material3.Switch
import com.vault3d.app.api.setNightMode

/** A confirmation waiting for an answer: what to ask, and what to do on yes. */
private data class Ask(val title: String, val text: String, val confirm: String, val destructive: Boolean, val run: suspend () -> Unit)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PrintersScreen(vault: Vault, onSettings: () -> Unit, bottomPadding: PaddingValues) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    var machines by remember { mutableStateOf<List<Machine>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var ask by remember { mutableStateOf<Ask?>(null) }
    var refresh by remember { mutableStateOf(0) }

    // Every 2 seconds while this screen is showing, as the web app does.
    LaunchedEffect(refresh) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            while (true) {
                runCatching { vault.call { it.machines() } }
                    .onSuccess { machines = it; error = null }
                    .onFailure { error = it.message ?: "Couldn't reach the server." }
                // Keeps the print notification current while watching (at most every 15 seconds).
                PrintNotifier.syncSoon(context, vault)
                delay(2000)
            }
        }
    }

    fun act(block: suspend () -> Unit) {
        scope.launch {
            try {
                block()
                refresh++
            } catch (e: Exception) {
                toast(context, e.message ?: "That didn't work.")
            }
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Printers") },
                actions = { IconButton(onClick = onSettings) { Icon(Icons.Default.Settings, "Settings") } },
            )
        },
    ) { padding ->
        val list = machines
        LazyColumn(
            Modifier.fillMaxSize().padding(padding).padding(bottomPadding),
            contentPadding = PaddingValues(12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            if (list == null) {
                item {
                    Box(Modifier.fillMaxWidth().padding(40.dp), contentAlignment = Alignment.Center) {
                        if (error != null) Text(error!!, color = MaterialTheme.colorScheme.error) else CircularProgressIndicator()
                    }
                }
            } else if (list.isEmpty()) {
                item { Text("No printers yet. An admin can add them in the web app under Settings > Printers.", color = MaterialTheme.colorScheme.onSurfaceVariant) }
            }
            items(list.orEmpty(), key = { it.id }) { m ->
                PrinterCard(vault, m, onAsk = { ask = it }, act = ::act)
            }
        }
    }

    ask?.let { a ->
        ConfirmDialog(
            title = a.title,
            text = a.text,
            confirm = a.confirm,
            destructive = a.destructive,
            onConfirm = { act(a.run) },
            onDismiss = { ask = null },
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PrinterCard(vault: Vault, m: Machine, onAsk: (Ask) -> Unit, act: (suspend () -> Unit) -> Unit) {
    val context = LocalContext.current
    val api = vault.api ?: return
    val s = m.status
    val job = m.activeJob
    val busy = s.isBusy
    var showQueue by rememberSaveable(m.id) { mutableStateOf(false) }
    var fullScreen by remember { mutableStateOf(false) }
    val feeds = buildList {
        if (m.hasCamera) add(Feed("Printer", api.cameraUrl(m.id), printer = true, fps = 1))
        m.cameras.orEmpty().forEach { add(Feed(it.name, api.cameraFrameUrl(it.id), printer = false, fps = it.fps.coerceIn(1, 10))) }
    }
    var feedIndex by rememberSaveable(m.id) { mutableStateOf(0) }
    val feed = feeds.getOrNull(feedIndex) ?: feeds.firstOrNull()
    var picking by remember { mutableStateOf<SlotPick?>(null) }

    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
        modifier = Modifier.widthIn(max = 700.dp).fillMaxWidth(),
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(m.name, style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                StateChip(if (m.enabled) s.state else "disabled", s.message)
            }
            val temps = listOfNotNull(
                s.nozzle?.temp?.let { "Nozzle ${temp(s.nozzle.temp, s.nozzle.target)}" },
                s.bed?.temp?.let { "Bed ${temp(s.bed.temp, s.bed.target)}" },
            )
            if (temps.isNotEmpty()) Text(temps.joinToString(" · "), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (s.state == "offline" && !s.message.isNullOrBlank()) Text(s.message, color = MaterialTheme.colorScheme.onSurfaceVariant)

            if (feed != null && s.state != "offline") {
                if (feeds.size > 1) {
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        items(feeds.size) { i -> FilterChip(selected = feeds[i] == feed, onClick = { feedIndex = i }, label = { Text(feeds[i].name) }) }
                    }
                }
                Box(Modifier.fillMaxWidth().aspectRatio(16f / 9f).clip(RoundedCornerShape(10.dp)).background(Color.Black)) {
                    CameraImage(vault, feed, fullScreen = false, modifier = Modifier.fillMaxSize())
                    IconButton(onClick = { fullScreen = true }, modifier = Modifier.align(Alignment.TopEnd)) {
                        Icon(Icons.Default.Fullscreen, "Full screen", tint = Color.White)
                    }
                }
            }

            if (job != null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(job.modelName.ifBlank { job.fileName }, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text("${(s.progress ?: job.progress).roundToInt()}%", fontWeight = FontWeight.SemiBold)
                }
                // A plain bar: no gap between the done and remaining parts, and no dot at the end.
                LinearProgressIndicator(
                    progress = { ((s.progress ?: job.progress) / 100).toFloat().coerceIn(0f, 1f) },
                    modifier = Modifier.fillMaxWidth().height(8.dp),
                    color = if (s.state == "paused") Color(0xFFE7B53C) else VaultOrange,
                    trackColor = MaterialTheme.colorScheme.surfaceContainerHighest,
                    strokeCap = StrokeCap.Round,
                    gapSize = 0.dp,
                    drawStopIndicator = {},
                )
                val remaining = s.remainingS ?: job.remainingS
                Text(
                    listOfNotNull(
                        formatDuration(remaining)?.let { "$it left" },
                        remaining?.takeIf { s.state == "printing" }?.let { "Done about ${formatFinishTime(it)}" },
                        s.layer?.let { l -> s.totalLayers?.let { "Layer $l of $it" } },
                        formatMoney(job.cost, job.currency),
                    ).joinToString(" · "),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            s.alerts.orEmpty().forEach { a ->
                val colour = when (a.severity) {
                    "error" -> MaterialTheme.colorScheme.error
                    "warning" -> Color(0xFFD9822B)
                    else -> MaterialTheme.colorScheme.onSurfaceVariant
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(a.text.ifBlank { "Printer code ${a.code}" }, color = colour, modifier = Modifier.weight(1f))
                    if (a.url.isNotBlank()) TextButton(onClick = { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(a.url))) }) { Text("Help") }
                }
            }

            if (m.needsClear && !busy) {
                val short = m.nextShort
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        "Clear the bed before the next print starts." + (short?.let {
                            "\nLoad a new spool${it.slot?.let { n -> " in ${amsSlotLabel(n)}" } ?: ""} too: ${it.name} needs about ${it.needsG.roundToInt()} g, and only about ${it.leftG.roundToInt()} g is left."
                        } ?: ""),
                        color = Color(0xFFD9822B), modifier = Modifier.weight(1f),
                    )
                    Button(onClick = {
                        if (short == null) {
                            act { vault.call { it.bedCleared(m.id) } }
                        } else {
                            onAsk(Ask(
                                "Load a new spool?",
                                "${short.name} needs about ${short.needsG.roundToInt()} g of filament, but only about ${short.leftG.roundToInt()} g is left on ${short.spool ?: "the loaded spool"}${short.slot?.let { n -> " in ${amsSlotLabel(n)}" } ?: ""}. " +
                                    "Load a new spool and choose it in the spool library on the web or the iPhone or Mac app, or start the print with this spool anyway.",
                                "Start Anyway", false,
                            ) { vault.call { it.bedCleared(m.id) } })
                        }
                    }) { Text("Bed Cleared") }
                }
            }

            if (busy) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    if (s.state == "paused") {
                        Button(onClick = { act { vault.call { it.control(m.id, "resume") } } }) { Text("Resume") }
                    } else {
                        OutlinedButton(enabled = s.state == "printing", onClick = {
                            onAsk(Ask("Pause this print?", "${m.name} pauses where it is. You can resume it from here.", "Pause", false) { vault.call { it.control(m.id, "pause") } })
                        }) { Text("Pause") }
                    }
                    OutlinedButton(
                        onClick = { onAsk(Ask("Stop this print?", "It can't be resumed.", "Stop", true) { vault.call { it.control(m.id, "cancel") } }) },
                        colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
                    ) { Text("Stop") }
                    if (m.nightNow == true) {
                        Text(
                            "🌙 Night mode until ${m.nightEnd ?: ""}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.align(Alignment.CenterVertically),
                        )
                    }
                    s.speed?.let { speed ->
                        var open by remember { mutableStateOf(false) }
                        Box {
                            OutlinedButton(onClick = { open = true }) {
                                Text("Speed: " + (PRINT_SPEEDS.firstOrNull { it.first == speed }?.second ?: "?"))
                            }
                            DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                                PRINT_SPEEDS.forEach { (level, name) ->
                                    DropdownMenuItem(
                                        text = { Text(if (level == speed) "$name  ✓" else name) },
                                        onClick = { open = false; if (level != speed) act { vault.call { it.setSpeed(m.id, level) } } },
                                    )
                                }
                            }
                        }
                    }
                    s.light?.let { light ->
                        val flip = { act { vault.call { it.setLight(m.id, !light) } } }
                        if (light) {
                            FilledTonalButton(onClick = flip) {
                                Icon(Icons.Filled.Lightbulb, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(Modifier.width(6.dp))
                                Text("Light On")
                            }
                        } else {
                            OutlinedButton(onClick = flip) {
                                Icon(Icons.Outlined.Lightbulb, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(Modifier.width(6.dp))
                                Text("Light Off")
                            }
                        }
                    }
                    if (m.hasPowerSwitch) {
                        val on = m.powerOffAfter == true
                        if (on) {
                            FilledTonalButton(onClick = { act { vault.call { it.setPowerOffAfter(m.id, false) } } }) { Text("Powering Off After Print") }
                        } else {
                            OutlinedButton(onClick = {
                                val queue = if (m.queued > 0) " The ${m.queued} waiting in the queue won't start until it's back on." else ""
                                onAsk(Ask("Power off after this print?", "Turn ${m.name} off when this print ends and the nozzle has cooled.$queue", "Power Off After", false) {
                                    vault.call { it.setPowerOffAfter(m.id, true) }
                                })
                            }) { Text("Power Off After Print") }
                        }
                    }
                }
            }

            if (m.kind == "bambu" || m.kind == "simulated") {
                var editNight by remember { mutableStateOf(false) }
                TextButton(onClick = { editNight = true }, contentPadding = PaddingValues(horizontal = 0.dp)) {
                    Text(
                        if (m.nightMode == true) "🌙 Night mode ${m.nightStart ?: ""}–${m.nightEnd ?: ""}" else "🌙 Night mode off",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                if (editNight) NightModeDialog(m, onDismiss = { editNight = false }) { on, start, end ->
                    editNight = false
                    act { vault.call { it.setNightMode(m.id, on, start, end) } }
                }
            }

            val switches = m.switches.orEmpty()
            if (switches.isNotEmpty()) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    switches.forEach { w -> SwitchChip(vault, m, w, onAsk, act) }
                }
            }

            val bays = m.amsSlots.orEmpty()
            bays.forEach { b ->
                val sp = b.spool
                SpoolRow(
                    dot = { SlotDot(sp?.colour?.ifEmpty { null } ?: b.color, faded = sp == null && b.type.isEmpty()) },
                    text = amsSlotLabel(b.slot) + (if (b.active) " ▸" else "") + " · " + when {
                        sp != null -> "${sp.title} · ${sp.leftG.roundToInt()} g left"
                        b.type.isNotEmpty() -> b.type + (b.remaining?.let { " · about $it%" } ?: "") + " · no spool chosen"
                        else -> "Empty"
                    },
                    onClick = { picking = SlotPick(b.slot) },
                )
                if (b.warning.isNotEmpty()) Text(b.warning, style = MaterialTheme.typography.bodySmall, color = Color(0xFFD9822B))
            }
            val holder = m.spool
            SpoolRow(
                dot = { SlotDot(holder?.colour ?: "", faded = holder == null) },
                text = (if (bays.isNotEmpty()) "External: " else "Spool: ") +
                    (holder?.let { "${it.title} · ${it.leftG.roundToInt()} g left" } ?: "none chosen"),
                onClick = { picking = SlotPick(null) },
            )

            if (m.queued > 0) {
                HorizontalDivider()
                TextButton(onClick = { showQueue = !showQueue }) {
                    Text(
                        listOfNotNull(
                            "${m.queued} waiting in queue",
                            formatDuration(m.queueS)?.let { "about $it" },
                            if (showQueue) "▾" else "▸",
                        ).joinToString(" · "),
                    )
                }
                if (showQueue) QueueList(vault, m, onAsk)
            }
        }
    }

    picking?.let { pick ->
        val loaded = if (pick.slot == null) m.spool else m.amsSlots?.firstOrNull { it.slot == pick.slot }?.spool
        SpoolPicker(
            vault = vault,
            title = pick.slot?.let { amsSlotLabel(it) } ?: if (m.amsSlots.isNullOrEmpty()) "Spool" else "External Spool",
            loaded = loaded,
            onPick = { id -> act { vault.call { it.loadSpool(m.id, id, pick.slot) } } },
            onDismiss = { picking = null },
        )
    }

    if (fullScreen && feed != null) {
        Dialog(onDismissRequest = { fullScreen = false }, properties = DialogProperties(usePlatformDefaultWidth = false)) {
            Box(Modifier.fillMaxSize().background(Color.Black)) {
                CameraImage(vault, feed, fullScreen = true, modifier = Modifier.fillMaxSize())
                Column(Modifier.align(Alignment.BottomCenter).safeDrawingPadding().padding(16.dp).clip(RoundedCornerShape(14.dp)).background(Color(0xB81C1C20)).padding(12.dp)) {
                    Text(m.name, color = Color.White, style = MaterialTheme.typography.titleMedium)
                    job?.let { Text("${it.modelName} · ${(s.progress ?: it.progress).roundToInt()}%${formatDuration(s.remainingS)?.let { r -> " · $r left" } ?: ""}", color = Color(0xFFE8E8EC)) }
                }
                IconButton(onClick = { fullScreen = false }, modifier = Modifier.align(Alignment.TopEnd).safeDrawingPadding().padding(8.dp)) {
                    Icon(Icons.Default.Close, "Close", tint = Color.White)
                }
            }
        }
    }
}

@Composable
private fun SwitchChip(vault: Vault, m: Machine, w: HomeSwitch, onAsk: (Ask) -> Unit, act: (suspend () -> Unit) -> Unit) {
    val on = w.on == true
    FilterChip(
        selected = on,
        enabled = w.on != null,
        onClick = {
            if (on && w.role == "power") {
                val text = if (m.status.isBusy) "${m.name} is printing. Turn ${w.name} off anyway? The print will be ruined." else "Turn ${w.name} off?"
                onAsk(Ask("Turn ${w.name} off?", text, "Turn Off", true) { vault.call { it.setSwitch(w.id, false, force = true) } })
            } else {
                act { vault.call { it.setSwitch(w.id, !on) } }
            }
        },
        label = { Text("${w.name}: ${when (w.on) { true -> "On"; false -> "Off"; null -> "Unknown" }}") },
    )
}

@Composable
private fun QueueList(vault: Vault, m: Machine, onAsk: (Ask) -> Unit) {
    var jobs by remember(m.id) { mutableStateOf<List<PrintJob>?>(null) }
    LaunchedEffect(m.id, m.queued) {
        jobs = runCatching { vault.call { it.printJobs(machineId = m.id) } }.getOrNull()?.filter { it.state == "queued" }
    }
    var renaming by remember { mutableStateOf<PrintJob?>(null) }
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    renaming?.let { j ->
        var name by remember(j.id) { mutableStateOf(j.modelName.ifBlank { j.fileName }) }
        BackHandler { renaming = null }
        AlertDialog(
            onDismissRequest = { renaming = null },
            title = { Text("Rename Print") },
            text = {
                OutlinedTextField(name, { name = it }, singleLine = true, label = { Text("Name") }, modifier = Modifier.fillMaxWidth())
            },
            confirmButton = {
                TextButton(enabled = name.isNotBlank(), onClick = {
                    renaming = null
                    scope.launch {
                        runCatching { vault.call { it.renameJob(j.id, name.trim()) } }
                            .onSuccess { done -> jobs = jobs?.map { if (it.id == done.id) done else it } }
                            .onFailure { toast(context, it.message ?: "Couldn't rename the print.") }
                    }
                }) { Text("Rename") }
            },
            dismissButton = { TextButton(onClick = { renaming = null }) { Text("Cancel") } },
        )
    }
    val list = jobs ?: return
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        list.forEachIndexed { i, j ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("${i + 1}.", modifier = Modifier.padding(end = 8.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
                Column(Modifier.weight(1f)) {
                    Text(j.modelName.ifBlank { j.fileName }, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(
                        listOfNotNull(formatDuration(j.estimateS), j.filamentG?.let { "${it.roundToInt()} g" }, j.user, j.warning).joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall,
                        color = if (j.warning != null) Color(0xFFD9822B) else MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                TextButton(onClick = { renaming = j }) { Text("Rename") }
                TextButton(onClick = {
                    onAsk(Ask("Remove from queue?", "${j.modelName.ifBlank { j.fileName }} won't be printed.", "Remove", true) {
                        vault.call { it.cancelJob(j.id) }
                        jobs = jobs?.filter { it.id != j.id }
                    })
                }) { Text("Remove", color = MaterialTheme.colorScheme.error) }
            }
        }
    }
}

@Composable
private fun StateChip(state: String, message: String?) {
    val (label, colour) = when (state) {
        "printing" -> "Printing" to VaultOrange
        "preparing" -> "Preparing" to VaultOrange
        "paused" -> "Paused" to Color(0xFFE7B53C)
        "finished" -> "Finished" to Color(0xFF2E9E5B)
        "failed" -> "Failed" to MaterialTheme.colorScheme.error
        "idle" -> "Idle" to Color(0xFF2E9E5B)
        "disabled" -> "Disabled" to Color(0xFF6C6C7A)
        else -> (if (message == "Switched off") "Switched off" else "Offline") to Color(0xFF6C6C7A)
    }
    AssistChip(onClick = {}, label = { Text(label, color = colour) })
}

private fun temp(t: Double?, target: Double?): String =
    if (t == null) "–" else "${t.roundToInt()}°" + (target?.takeIf { it > 0 }?.let { " / ${it.roundToInt()}°" } ?: "")

/** A camera to watch: the printer's own, or a network camera added to it. */
private data class Feed(val name: String, val url: String, val printer: Boolean, val fps: Int)

/**
 * Pictures from a camera, each asked for once the last has arrived so it can't outrun the
 * camera. The printer's own camera is slow to give pictures, so it is asked less often.
 */
@Composable
private fun CameraImage(vault: Vault, feed: Feed, fullScreen: Boolean, modifier: Modifier) {
    var frame by remember(feed.url) { mutableStateOf<ImageBitmap?>(null) }
    var failed by remember(feed.url) { mutableStateOf(false) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(feed.url, fullScreen) {
        val interval = if (feed.printer) (if (fullScreen) 500L else 3000L) else 1000L / feed.fps
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            while (true) {
                val started = System.currentTimeMillis()
                val bmp = withContext(Dispatchers.IO) {
                    runCatching {
                        vault.http.newCall(Request.Builder().url(feed.url).build()).execute().use { r ->
                            if (!r.isSuccessful) null else r.body.bytes().let { BitmapFactory.decodeByteArray(it, 0, it.size) }
                        }
                    }.getOrNull()
                }
                if (bmp != null) {
                    frame = bmp.asImageBitmap()
                    failed = false
                } else {
                    failed = true
                    delay(3000)
                }
                delay((interval - (System.currentTimeMillis() - started)).coerceAtLeast(0))
            }
        }
    }
    Box(modifier, contentAlignment = Alignment.Center) {
        frame?.let { Image(it, contentDescription = "Camera: ${feed.name}", contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize()) }
        if (frame == null) {
            if (failed) Text("Camera not available", color = Color(0xFFAAAAAA)) else CircularProgressIndicator(Modifier.size(28.dp), color = Color.White)
        }
    }
}


/** A spool or AMS slot colour as a small dot. */
/** Which spool holder is being chosen for: an AMS slot, or the printer's own holder (null). */
private data class SlotPick(val slot: Int?)

@Composable
private fun SpoolRow(dot: @Composable () -> Unit, text: String, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).clickable(onClick = onClick).padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        dot()
        Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
        Text("Change", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
    }
}

/** Choose the spool from the library loaded in a slot, or take it out. */
@Composable
private fun SpoolPicker(vault: Vault, title: String, loaded: Spool?, onPick: (Int?) -> Unit, onDismiss: () -> Unit) {
    var spools by remember { mutableStateOf<List<Spool>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(Unit) {
        runCatching { vault.call { it.spools() } }
            .onSuccess { spools = it }
            .onFailure { error = it.message ?: "Couldn't load the spools." }
    }
    BackHandler(onBack = onDismiss)
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = {
            val list = spools
            when {
                error != null -> Text(error!!, color = MaterialTheme.colorScheme.error)
                list == null -> Box(Modifier.fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
                list.isEmpty() -> Text("No spools in the library yet. Add them in the web app or the iPhone or Mac app.")
                else -> LazyColumn(Modifier.heightIn(max = 420.dp)) {
                    items(list, key = { it.id }) { sp ->
                        Row(
                            Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp))
                                .clickable { onDismiss(); if (sp.id != loaded?.id) onPick(sp.id) }
                                .padding(vertical = 8.dp, horizontal = 4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            SlotDot(sp.colour, faded = false)
                            Column(Modifier.weight(1f)) {
                                Text(sp.title + if (sp.id == loaded?.id) "  ✓" else "", maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text(
                                    listOfNotNull(
                                        "${sp.leftG.roundToInt()} g left",
                                        sp.machineName?.let { n -> "in $n" + (sp.slot?.let { " · ${amsSlotLabel(it)}" } ?: "") },
                                    ).joinToString(" · "),
                                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
        dismissButton = {
            if (loaded != null) {
                TextButton(onClick = { onDismiss(); onPick(null) }) { Text("Unload", color = MaterialTheme.colorScheme.error) }
            }
        },
    )
}

@Composable
private fun SlotDot(hex: String, faded: Boolean) {
    val colour = runCatching { Color(android.graphics.Color.parseColor(hex.take(7))) }.getOrNull() ?: Color.Gray
    Box(
        Modifier.size(12.dp).alpha(if (faded) 0.3f else 1f).clip(CircleShape).background(colour)
            .border(1.dp, Color.Gray.copy(alpha = 0.5f), CircleShape),
    )
}


/** Night mode: prints run at the slowest speed between two times, then go back to their speed. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun NightModeDialog(m: Machine, onDismiss: () -> Unit, onSave: (Boolean, String, String) -> Unit) {
    fun parse(t: String?, fallback: Pair<Int, Int>): Pair<Int, Int> {
        val p = t?.split(":")?.mapNotNull { it.toIntOrNull() }
        return if (p != null && p.size == 2) p[0] to p[1] else fallback
    }
    var on by remember { mutableStateOf(m.nightMode == true) }
    var start by remember { mutableStateOf(parse(m.nightStart, 22 to 0)) }
    var end by remember { mutableStateOf(parse(m.nightEnd, 7 to 0)) }
    var picking by remember { mutableStateOf<String?>(null) }
    val fmt = { t: Pair<Int, Int> -> "%02d:%02d".format(t.first, t.second) }

    val which = picking
    if (which != null) {
        val initial = if (which == "start") start else end
        val state = rememberTimePickerState(initial.first, initial.second, is24Hour = true)
        AlertDialog(
            onDismissRequest = { picking = null },
            confirmButton = {
                TextButton(onClick = {
                    val t = state.hour to state.minute
                    if (which == "start") start = t else end = t
                    picking = null
                }) { Text("OK") }
            },
            dismissButton = { TextButton(onClick = { picking = null }) { Text("Cancel") } },
            text = { TimePicker(state = state) },
        )
        return
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Night Mode") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Night mode", modifier = Modifier.weight(1f))
                    Switch(checked = on, onCheckedChange = { on = it })
                }
                if (on) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = { picking = "start" }) { Text("From ${fmt(start)}") }
                        OutlinedButton(onClick = { picking = "end" }) { Text("Until ${fmt(end)}") }
                    }
                }
                Text(
                    "Prints on ${m.name} run at the slowest speed (Silent) in these hours, then go back to the speed they had. " +
                        "Set a faster speed during the night and that print stays at it.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        },
        confirmButton = {
            TextButton(enabled = !on || start != end, onClick = { onSave(on, fmt(start), fmt(end)) }) { Text("Save") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
