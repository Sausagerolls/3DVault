package com.vault3d.app.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Label
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.Folder
import androidx.compose.material.icons.filled.GridView
import androidx.compose.material.icons.filled.Inbox
import androidx.compose.material.icons.filled.Print
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.ViewModule
import androidx.compose.material3.DrawerState
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationDrawerItem
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.PermanentDrawerSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.vault3d.app.Vault
import com.vault3d.app.api.Category
import com.vault3d.app.api.ModelQuery
import com.vault3d.app.api.Stats
import com.vault3d.app.api.Tag
import com.vault3d.app.api.VaultCollection
import kotlinx.coroutines.launch

/** Where the library is looking: a fixed section, a category, a collection or a tag. */
sealed class Section(val title: String) {
    data object All : Section("Library")
    data object Untriaged : Section("Untriaged")
    data object Favourites : Section("Favourites")
    data object Uploads : Section("Print Uploads")
    data object Trash : Section("Trash")
    data class InCategory(val id: Int, val name: String) : Section(name)
    data class InCollection(val collection: VaultCollection) : Section(collection.name)
    data class WithTag(val name: String) : Section("#$name")

    fun query(q: String, sort: String): ModelQuery = when (this) {
        All -> ModelQuery()
        Untriaged -> ModelQuery(untriaged = true)
        Favourites -> ModelQuery(favourite = true)
        Uploads -> ModelQuery(uploads = true)
        Trash -> ModelQuery(trashed = true)
        is InCategory -> ModelQuery(categoryId = id)
        is InCollection -> ModelQuery(collectionId = collection.id)
        is WithTag -> ModelQuery(tags = listOf(name))
    }.copy(q = q, sort = sort)
}

enum class Tab(val label: String) { Library("Library"), Printers("Printers") }

sealed interface Route {
    data object Library : Route
    data class Model(val id: Int) : Route
    data object Settings : Route
}

/** Sidebar contents, loaded together and refreshed after changes. */
data class Taxonomy(
    val stats: Stats? = null,
    val categories: List<Category> = emptyList(),
    val collections: List<VaultCollection> = emptyList(),
    val tags: List<Tag> = emptyList(),
)

@Composable
fun MainScreen(vault: Vault, openRequest: String?, onOpened: () -> Unit) {
    var stack by remember { mutableStateOf(listOf<Route>(Route.Library)) }
    var tab by rememberSaveable { mutableStateOf(Tab.Library) }
    var section by remember { mutableStateOf<Section>(Section.All) }
    var taxonomy by remember { mutableStateOf(Taxonomy()) }
    var taxonomyVersion by remember { mutableStateOf(0) }
    val drawer = rememberDrawerState(DrawerValue.Closed)
    val scope = rememberCoroutineScope()
    val wide = LocalConfiguration.current.screenWidthDp >= 840

    fun push(r: Route) {
        stack = stack + r
    }

    fun pop() {
        if (stack.size > 1) stack = stack.dropLast(1)
    }

    LaunchedEffect(openRequest) {
        if (openRequest == "updates") {
            push(Route.Settings)
            onOpened()
        } else if (openRequest == "printers") {
            stack = listOf(Route.Library)
            tab = Tab.Printers
            onOpened()
        }
    }

    LaunchedEffect(taxonomyVersion) {
        runCatching {
            vault.call { api ->
                Taxonomy(api.stats(), api.categories(), api.collections(), api.tags())
            }
        }.onSuccess { taxonomy = it }
    }

    BackHandler(enabled = stack.size > 1) { pop() }
    BackHandler(enabled = stack.size == 1 && drawer.isOpen) { scope.launch { drawer.close() } }
    BackHandler(enabled = stack.size == 1 && tab == Tab.Library && !drawer.isOpen && section != Section.All) { section = Section.All }
    BackHandler(enabled = stack.size == 1 && tab == Tab.Printers) { tab = Tab.Library }

    val refreshTaxonomy: () -> Unit = { taxonomyVersion++ }

    when (val top = stack.last()) {
        is Route.Model -> ModelScreen(vault, top.id, onBack = ::pop, onChanged = refreshTaxonomy)
        Route.Settings -> SettingsScreen(vault, onBack = ::pop)
        Route.Library -> {
            val content: @Composable () -> Unit = {
                when (tab) {
                    Tab.Printers -> PrintersScreen(vault, onSettings = { push(Route.Settings) }, bottomPadding = PaddingValues(0.dp))
                    Tab.Library -> {
                        val drawerContent: @Composable () -> Unit = {
                            Sidebar(taxonomy, section) { s ->
                                section = s
                                scope.launch { drawer.close() }
                            }
                        }
                        val library: @Composable () -> Unit = {
                            LibraryScreen(
                                vault = vault,
                                section = section,
                                taxonomy = taxonomy,
                                drawer = if (wide) null else drawer,
                                onOpen = { push(Route.Model(it)) },
                                onSettings = { push(Route.Settings) },
                                onChanged = refreshTaxonomy,
                            )
                        }
                        if (wide) {
                            Row {
                                PermanentDrawerSheet(Modifier.width(300.dp)) { drawerContent() }
                                library()
                            }
                        } else {
                            ModalNavigationDrawer(drawerState = drawer, drawerContent = { ModalDrawerSheet { drawerContent() } }) { library() }
                        }
                    }
                }
            }
            if (wide) {
                Row {
                    NavigationRail(Modifier.fillMaxHeight()) {
                        Spacer(Modifier.height(12.dp))
                        Tab.entries.forEach { t ->
                            NavigationRailItem(selected = tab == t, onClick = { tab = t }, icon = { Icon(t.icon(), contentDescription = null) }, label = { Text(t.label) })
                        }
                    }
                    Box(Modifier.weight(1f)) { content() }
                }
            } else {
                Column {
                    // The bar below takes the gesture area, so the screen above shouldn't pad for it too.
                    Box(Modifier.weight(1f).consumeWindowInsets(WindowInsets.navigationBars)) { content() }
                    NavigationBar {
                        Tab.entries.forEach { t ->
                            NavigationBarItem(selected = tab == t, onClick = { tab = t }, icon = { Icon(t.icon(), contentDescription = null) }, label = { Text(t.label) })
                        }
                    }
                }
            }
        }
    }
}

private fun Tab.icon() = when (this) {
    Tab.Library -> Icons.Default.GridView
    Tab.Printers -> Icons.Default.Print
}

@Composable
private fun Sidebar(t: Taxonomy, current: Section, select: (Section) -> Unit) {
    val categoryRows = remember(t.categories) { flattenCategories(t.categories) }
    val tags = remember(t.tags) { t.tags.sortedByDescending { it.count ?: 0 }.take(60) }
    LazyColumn(Modifier.fillMaxHeight().padding(horizontal = 12.dp)) {
        item { Spacer(Modifier.height(12.dp)) }
        item { Item("Library", Icons.Default.GridView, current == Section.All, t.stats?.models) { select(Section.All) } }
        item { Item("Untriaged", Icons.Default.Inbox, current == Section.Untriaged, t.stats?.untriaged?.takeIf { it > 0 }) { select(Section.Untriaged) } }
        item { Item("Favourites", Icons.Default.Favorite, current == Section.Favourites, null) { select(Section.Favourites) } }
        item { Item("Print Uploads", Icons.Default.Print, current == Section.Uploads, t.stats?.uploads?.takeIf { it > 0 }) { select(Section.Uploads) } }
        item { Item("Trash", Icons.Default.Delete, current == Section.Trash, t.stats?.trash?.takeIf { it > 0 }) { select(Section.Trash) } }

        if (t.collections.isNotEmpty()) {
            item { Header("Collections") }
            items(t.collections, key = { "c${it.id}" }) { c ->
                val on = (current as? Section.InCollection)?.collection?.id == c.id
                Item(c.name, if (c.isSmart) Icons.Default.AutoAwesome else Icons.Default.ViewModule, on, c.count) { select(Section.InCollection(c)) }
            }
        }
        if (categoryRows.isNotEmpty()) {
            item { Header("Categories") }
            items(categoryRows, key = { "k${it.first.id}" }) { (c, depth) ->
                val on = (current as? Section.InCategory)?.id == c.id
                Row {
                    Spacer(Modifier.width((depth * 16).dp))
                    Item(c.name, Icons.Default.Folder, on, c.count) { select(Section.InCategory(c.id, c.name)) }
                }
            }
        }
        if (tags.isNotEmpty()) {
            item { Header("Tags") }
            items(tags, key = { "t${it.id}" }) { tag ->
                val on = (current as? Section.WithTag)?.name == tag.name
                Item(tag.name, Icons.AutoMirrored.Filled.Label, on, tag.count) { select(Section.WithTag(tag.name)) }
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}

@Composable
private fun Header(text: String) {
    HorizontalDivider(Modifier.padding(vertical = 8.dp))
    Text(text, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(start = 16.dp, bottom = 4.dp))
}

@Composable
private fun Item(label: String, icon: androidx.compose.ui.graphics.vector.ImageVector, selected: Boolean, count: Int?, onClick: () -> Unit) {
    NavigationDrawerItem(
        label = { Text(label, maxLines = 1, overflow = TextOverflow.Ellipsis) },
        icon = { Icon(icon, contentDescription = null) },
        badge = count?.let { { Text("$it") } },
        selected = selected,
        onClick = onClick,
        modifier = Modifier.height(48.dp),
    )
}

/** Categories as a tree, flattened in order with each one's depth. */
fun flattenCategories(all: List<Category>): List<Pair<Category, Int>> {
    val children = all.groupBy { it.parentId }
    val out = mutableListOf<Pair<Category, Int>>()
    fun walk(parent: Int?, depth: Int) {
        children[parent].orEmpty().sortedBy { it.name.lowercase() }.forEach {
            out += it to depth
            walk(it.id, depth + 1)
        }
    }
    walk(null, 0)
    return out
}

/** Used by screens that open the drawer from their top bar. */
typealias Drawer = DrawerState
