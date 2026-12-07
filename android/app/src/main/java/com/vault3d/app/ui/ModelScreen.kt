package com.vault3d.app.ui

import android.content.Intent
import android.net.Uri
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.OpenInNew
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.FavoriteBorder
import androidx.compose.material.icons.filled.Restore
import androidx.compose.material.icons.filled.Star
import androidx.compose.material.icons.filled.StarBorder
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import com.vault3d.app.Vault
import com.vault3d.app.api.FlagKind
import com.vault3d.app.api.ModelDetail
import com.vault3d.app.api.PrintStatus
import com.vault3d.app.api.formatBytes
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun ModelScreen(vault: Vault, id: Int, onBack: () -> Unit, onChanged: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var model by remember(id) { mutableStateOf<ModelDetail?>(null) }
    var error by remember(id) { mutableStateOf<String?>(null) }
    var reload by remember { mutableStateOf(0) }
    var shown by remember(id) { mutableStateOf<Int?>(null) }
    var confirmTrash by remember { mutableStateOf(false) }
    val api = vault.api
    val wide = LocalConfiguration.current.screenWidthDp >= 840

    LaunchedEffect(id, reload) {
        runCatching { vault.call { it.model(id) } }
            .onSuccess { model = it; error = null }
            .onFailure { error = it.message ?: "Couldn't load this model." }
    }

    fun update(block: suspend () -> Unit) {
        scope.launch {
            try {
                block()
                reload++
                onChanged()
            } catch (e: Exception) {
                toast(context, e.message ?: "That didn't work.")
            }
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") } },
                title = { Text(model?.name ?: "", maxLines = 1, overflow = TextOverflow.Ellipsis) },
                actions = {
                    model?.let { m ->
                        IconButton(onClick = { update { vault.call { it.setMyState(m.id, favourite = !m.me.favourite) } } }) {
                            Icon(
                                if (m.me.favourite) Icons.Default.Favorite else Icons.Default.FavoriteBorder,
                                contentDescription = if (m.me.favourite) "Remove from Favourites" else "Add to Favourites",
                                tint = if (m.me.favourite) Color(0xFFFF6B8A) else MaterialTheme.colorScheme.onSurface,
                            )
                        }
                        if (m.deletedAt != null) {
                            IconButton(onClick = { update { vault.call { it.restoreModel(m.id) } } }) { Icon(Icons.Default.Restore, "Restore") }
                        } else {
                            IconButton(onClick = { confirmTrash = true }) { Icon(Icons.Default.Delete, "Move to Trash") }
                        }
                    }
                },
            )
        },
    ) { padding ->
        val m = model
        if (m == null || api == null) {
            Box(Modifier.fillMaxSize().padding(padding), contentAlignment = Alignment.Center) {
                if (error != null) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(error!!, color = MaterialTheme.colorScheme.error)
                        Button(onClick = { reload++ }, modifier = Modifier.padding(top = 8.dp)) { Text("Try Again") }
                    }
                } else CircularProgressIndicator()
            }
            return@Scaffold
        }

        val pictures = m.files.filter { it.hasThumb }
        val current = shown?.let { s -> pictures.firstOrNull { it.id == s } } ?: pictures.firstOrNull { it.id == m.coverFileId } ?: pictures.firstOrNull()

        LazyColumn(
            Modifier.fillMaxSize().padding(padding),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            item {
                Column(Modifier.widthIn(max = if (wide) 900.dp else 600.dp)) {
                    Box(
                        Modifier.fillMaxWidth().aspectRatio(4f / 3f).clip(RoundedCornerShape(12.dp)).background(thumbBackground()),
                        contentAlignment = Alignment.Center,
                    ) {
                        if (current != null) {
                            AsyncImage(model = api.thumbUrl(current.id), contentDescription = current.name, contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize())
                        } else {
                            Text("No preview available", color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                    if (pictures.size > 1) {
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp), contentPadding = PaddingValues(vertical = 10.dp)) {
                            items(pictures, key = { it.id }) { f ->
                                Box(
                                    Modifier.size(64.dp).clip(RoundedCornerShape(8.dp)).background(thumbBackground())
                                        .clickableRow { shown = f.id },
                                ) {
                                    AsyncImage(model = api.thumbUrl(f.id), contentDescription = f.name, contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize())
                                }
                            }
                        }
                    }
                }
            }
            item {
                Column(Modifier.widthIn(max = 600.dp).fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (m.categoryPath.isNotEmpty()) Text(m.categoryPath.joinToString(" › "), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(m.name, style = MaterialTheme.typography.headlineSmall)
                    if (m.tags.isNotEmpty()) {
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            m.tags.forEach { AssistChip(onClick = {}, label = { Text(it) }) }
                        }
                    }
                }
            }
            item {
                Section("My Print Status") {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        PrintStatus.entries.forEach { s ->
                            FilterChip(
                                selected = m.me.status == s.key,
                                onClick = { update { vault.call { it.setMyState(m.id, status = if (m.me.status == s.key) "" else s.key) } } },
                                label = { Text(s.label) },
                            )
                        }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("My rating", modifier = Modifier.width(90.dp))
                        (1..5).forEach { n ->
                            val on = (m.me.rating ?: 0) >= n
                            IconButton(onClick = { update { vault.call { it.setMyState(m.id, rating = if (m.me.rating == n) 0 else n) } } }) {
                                Icon(if (on) Icons.Default.Star else Icons.Default.StarBorder, contentDescription = "$n star${if (n > 1) "s" else ""}", tint = if (on) Color(0xFFE7B53C) else MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                    }
                }
            }
            val openFlags = m.flags.filter { !it.resolved }
            if (openFlags.isNotEmpty()) {
                item {
                    Section("Problems") {
                        openFlags.forEach { f ->
                            Text("⚑ ${FlagKind.of(f.kind).label}${if (f.note.isNotBlank()) ": ${f.note}" else ""}", color = MaterialTheme.colorScheme.error)
                        }
                    }
                }
            }
            item {
                Section("Details") {
                    if (m.sourceUrl.isNotBlank()) {
                        Detail("Source") {
                            Row(Modifier.clickableRow { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(m.sourceUrl))) }, verticalAlignment = Alignment.CenterVertically) {
                                Text(Uri.parse(m.sourceUrl).host ?: m.sourceUrl, color = MaterialTheme.colorScheme.primary)
                                Icon(Icons.AutoMirrored.Filled.OpenInNew, contentDescription = null, modifier = Modifier.size(16.dp).padding(start = 4.dp), tint = MaterialTheme.colorScheme.primary)
                            }
                        }
                    }
                    if (m.author.isNotBlank()) Detail("Author") { Text(m.author) }
                    if (m.license.isNotBlank()) Detail("License") { Text(m.license) }
                    m.dimensions?.let { Detail("Largest part") { Text(it) } }
                    Detail("Parts") { Text("${m.partCount} · ${"%,d".format(m.triCount)} triangles") }
                    Detail("Added") { Text(m.createdAt.take(10) + (m.uploader?.let { " by ${it.displayName}" } ?: "")) }
                    if (m.description.isNotBlank()) Text(m.description, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 6.dp))
                }
            }
            if (m.printNotes.isNotBlank()) {
                item { Section("Print Notes") { Text(m.printNotes) } }
            }
            item {
                Section("Files (${m.files.size})") {
                    OutlinedButton(onClick = { downloadToPhone(context, api, api.modelZipUrl(m.id), "${m.name}.zip") }) {
                        Icon(Icons.Default.Download, contentDescription = null)
                        Text("Download All (.zip)", modifier = Modifier.padding(start = 6.dp))
                    }
                    m.files.forEachIndexed { i, f ->
                        if (i > 0) HorizontalDivider()
                        Row(Modifier.padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                            Box(Modifier.size(40.dp).clip(RoundedCornerShape(6.dp)).background(thumbBackground()), contentAlignment = Alignment.Center) {
                                if (f.hasThumb) AsyncImage(model = api.thumbUrl(f.id), contentDescription = null, modifier = Modifier.fillMaxSize())
                                else Text(f.ext.uppercase(), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            Column(Modifier.weight(1f).padding(horizontal = 10.dp)) {
                                Text(f.name, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text(
                                    listOfNotNull(formatBytes(f.size), com.vault3d.app.api.formatDims(f.sizeX, f.sizeY, f.sizeZ), f.error.takeIf { it.isNotBlank() }).joinToString("  "),
                                    style = MaterialTheme.typography.bodySmall,
                                    color = if (f.status == "error") MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                            IconButton(onClick = { downloadToPhone(context, api, api.fileDownloadUrl(f.id), f.name) }) {
                                Icon(Icons.Default.Download, contentDescription = "Download ${f.name}")
                            }
                        }
                    }
                }
            }
        }

        if (confirmTrash) {
            ConfirmDialog(
                title = "Move to Trash?",
                text = "${m.name} goes to the trash and is deleted for good after 30 days.",
                confirm = "Move to Trash",
                destructive = true,
                onConfirm = {
                    scope.launch {
                        try {
                            vault.call { it.deleteModel(m.id) }
                            onChanged()
                            onBack()
                        } catch (e: Exception) {
                            toast(context, e.message ?: "That didn't work.")
                        }
                    }
                },
                onDismiss = { confirmTrash = false },
            )
        }
    }
}

@Composable
private fun Section(title: String, content: @Composable () -> Unit) {
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
        modifier = Modifier.widthIn(max = 600.dp).fillMaxWidth(),
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(title.uppercase(), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            content()
        }
    }
}

@Composable
private fun Detail(label: String, value: @Composable () -> Unit) {
    Row {
        Text(label, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.width(110.dp))
        Box(Modifier.weight(1f)) { value() }
    }
}
