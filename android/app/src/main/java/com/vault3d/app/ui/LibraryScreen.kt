package com.vault3d.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Sort
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.SystemUpdate
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vault3d.app.Vault
import com.vault3d.app.api.ModelSummary
import com.vault3d.app.api.PrintStatus
import com.vault3d.app.update.UpdateState
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.launch

private val SORTS = listOf(
    "new" to "Newest",
    "old" to "Oldest",
    "name" to "Name",
    "updated" to "Recently edited",
    "rating" to "My rating",
    "size" to "Largest",
    "tris" to "Most triangles",
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LibraryScreen(
    vault: Vault,
    section: Section,
    taxonomy: Taxonomy,
    drawer: Drawer?,
    onOpen: (Int) -> Unit,
    onSettings: () -> Unit,
    onChanged: () -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var searching by remember { mutableStateOf(false) }
    var search by remember { mutableStateOf("") }
    var debounced by remember { mutableStateOf("") }
    var sort by remember { mutableStateOf(vault.prefs.sort) }
    var sortMenu by remember { mutableStateOf(false) }
    var reload by remember { mutableStateOf(0) }
    val updateState by vault.updater.state.collectAsStateWithLifecycle()

    LaunchedEffect(search) {
        delay(300)
        debounced = search
    }

    val query = remember(section, debounced, sort) { section.query(debounced, sort) }
    val items = remember(query, reload) { mutableStateListOf<ModelSummary>() }
    var total by remember(query, reload) { mutableStateOf<Int?>(null) }
    var page by remember(query, reload) { mutableStateOf(0) }
    var loading by remember(query, reload) { mutableStateOf(false) }
    var refreshing by remember { mutableStateOf(false) }
    var error by remember(query, reload) { mutableStateOf<String?>(null) }
    var menuFor by remember { mutableStateOf<ModelSummary?>(null) }
    val grid = rememberLazyGridState()

    suspend fun loadNext() {
        if (loading || (total != null && items.size >= total!!)) return
        loading = true
        try {
            val p = vault.call { it.models(query, page + 1) }
            items.addAll(p.items.filter { n -> items.none { it.id == n.id } })
            total = p.total
            page += 1
            error = null
        } catch (e: Exception) {
            error = e.message ?: "Couldn't load the library."
        } finally {
            loading = false
        }
    }

    LaunchedEffect(query, reload) {
        loadNext()
        refreshing = false
        // Lists keep the first visible item in view as items arrive, which was the loading
        // footer, so a new list opened at its end. Start at the top instead.
        grid.scrollToItem(0)
    }

    // Load the next page when the end comes into view.
    val nearEnd by remember { derivedStateOf { (grid.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: 0) >= items.size - 12 } }
    LaunchedEffect(query, reload) {
        snapshotFlow { nearEnd }.distinctUntilChanged().filter { it }.collect { loadNext() }
    }

    fun change(m: ModelSummary, block: suspend () -> Unit, message: String? = null) {
        scope.launch {
            try {
                block()
                message?.let { toast(context, it) }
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
                navigationIcon = {
                    if (searching) {
                        IconButton(onClick = { searching = false; search = "" }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Close search") }
                    } else if (drawer != null) {
                        IconButton(onClick = { scope.launch { drawer.open() } }) { Icon(Icons.Default.Menu, "Sections") }
                    }
                },
                title = {
                    if (searching) {
                        val focus = remember { FocusRequester() }
                        LaunchedEffect(Unit) { focus.requestFocus() }
                        TextField(
                            value = search,
                            onValueChange = { search = it },
                            placeholder = { Text("Search models, tags, files") },
                            singleLine = true,
                            colors = TextFieldDefaults.colors(
                                focusedContainerColor = Color.Transparent,
                                unfocusedContainerColor = Color.Transparent,
                                focusedIndicatorColor = Color.Transparent,
                                unfocusedIndicatorColor = Color.Transparent,
                            ),
                            trailingIcon = {
                                if (search.isNotEmpty()) IconButton(onClick = { search = "" }) { Icon(Icons.Default.Close, "Clear") }
                            },
                            modifier = Modifier.fillMaxWidth().focusRequester(focus),
                        )
                    } else {
                        Column {
                            Text(section.title, maxLines = 1)
                            total?.let { Text("$it model${if (it == 1) "" else "s"}", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                        }
                    }
                },
                actions = {
                    if (!searching) IconButton(onClick = { searching = true }) { Icon(Icons.Default.Search, "Search") }
                    Box {
                        IconButton(onClick = { sortMenu = true }) { Icon(Icons.AutoMirrored.Filled.Sort, "Sort") }
                        DropdownMenu(expanded = sortMenu, onDismissRequest = { sortMenu = false }) {
                            SORTS.forEach { (key, label) ->
                                DropdownMenuItem(
                                    text = { Text(if (key == sort) "✓  $label" else "     $label") },
                                    onClick = {
                                        sort = key
                                        vault.prefs.sort = key
                                        sortMenu = false
                                    },
                                )
                            }
                        }
                    }
                    if (!searching) IconButton(onClick = onSettings) { Icon(Icons.Default.Settings, "Settings") }
                },
            )
        },
    ) { padding ->
        PullToRefreshBox(
            isRefreshing = refreshing,
            onRefresh = {
                refreshing = true
                reload++
                onChanged()
            },
            modifier = Modifier.fillMaxSize().padding(padding),
        ) {
            LazyVerticalGrid(
                state = grid,
                columns = GridCells.Adaptive(150.dp),
                contentPadding = PaddingValues(12.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
                modifier = Modifier.fillMaxSize(),
            ) {
                (updateState as? UpdateState.Available)?.let { s ->
                    item(span = { GridItemSpan(maxLineSpan) }, key = "update") { UpdateBanner(s.update.version, onSettings) }
                }
                if (section is Section.InCollection && section.collection.isSmart) {
                    item(span = { GridItemSpan(maxLineSpan) }, key = "smart") {
                        Text(
                            "Smart collection: models matching its saved filters.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                if (section == Section.Trash) {
                    item(span = { GridItemSpan(maxLineSpan) }, key = "trash") {
                        Text("Items in the trash are deleted for good after 30 days.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                items(items, key = { it.id }) { m ->
                    Box {
                        ModelCard(m, vault.api, onClick = { onOpen(m.id) }, onLongClick = { menuFor = m })
                        if (menuFor?.id == m.id) {
                            ModelMenu(
                                m = m,
                                onDismiss = { menuFor = null },
                                onFavourite = { change(m, { vault.call { it.setMyState(m.id, favourite = !m.me.favourite) } }) },
                                onStatus = { s -> change(m, { vault.call { it.setMyState(m.id, status = if (m.me.status == s.key) "" else s.key) } }) },
                                onTrash = {
                                    if (m.deletedAt != null) change(m, { vault.call { it.restoreModel(m.id) } }, "Restored ${m.name}")
                                    else change(m, { vault.call { it.deleteModel(m.id) } }, "Moved ${m.name} to the trash")
                                },
                            )
                        }
                    }
                }
                item(span = { GridItemSpan(maxLineSpan) }) {
                    Box(Modifier.fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) {
                        when {
                            loading -> CircularProgressIndicator()
                            error != null -> Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                Text(error!!, color = MaterialTheme.colorScheme.error, textAlign = TextAlign.Center)
                                Button(onClick = { reload++ }, modifier = Modifier.padding(top = 8.dp)) { Text("Try Again") }
                            }
                            total == 0 -> Text(emptyText(section, debounced), color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
                        }
                    }
                }
            }
        }
    }
}

private fun emptyText(section: Section, q: String) = when {
    q.isNotBlank() -> "No models match \"$q\"."
    section == Section.Untriaged -> "Nothing waiting. Everything is categorised."
    section == Section.Trash -> "Trash is empty."
    section == Section.Uploads -> "Nothing sent to a printer yet."
    section == Section.All -> "Your library is empty. Upload models from the web app or the Mac."
    else -> "No models here."
}

@Composable
private fun UpdateBanner(version: String, onOpen: () -> Unit) {
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer)) {
        Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Default.SystemUpdate, contentDescription = null)
            Text("3DVault $version is available.", modifier = Modifier.weight(1f).padding(horizontal = 12.dp))
            Button(onClick = onOpen) { Text("See Update") }
        }
    }
}

@Composable
private fun ModelMenu(
    m: ModelSummary,
    onDismiss: () -> Unit,
    onFavourite: () -> Unit,
    onStatus: (PrintStatus) -> Unit,
    onTrash: () -> Unit,
) {
    DropdownMenu(expanded = true, onDismissRequest = onDismiss) {
        DropdownMenuItem(text = { Text(if (m.me.favourite) "Remove from Favourites" else "Add to Favourites") }, onClick = { onDismiss(); onFavourite() })
        HorizontalDivider()
        PrintStatus.entries.forEach { s ->
            DropdownMenuItem(text = { Text(if (m.me.status == s.key) "✓  ${s.label}" else "     ${s.label}") }, onClick = { onDismiss(); onStatus(s) })
        }
        HorizontalDivider()
        DropdownMenuItem(
            text = { Text(if (m.deletedAt != null) "Restore" else "Move to Trash", color = if (m.deletedAt != null) Color.Unspecified else MaterialTheme.colorScheme.error) },
            onClick = { onDismiss(); onTrash() },
        )
    }
}
