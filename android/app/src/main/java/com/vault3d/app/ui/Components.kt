package com.vault3d.app.ui

import android.app.DownloadManager
import android.content.Context
import android.net.Uri
import android.os.Environment
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.Star
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import com.vault3d.app.api.ApiClient
import com.vault3d.app.api.ModelSummary
import com.vault3d.app.api.PrintStatus

fun Modifier.clickableRow(onClick: () -> Unit) = clickable(onClick = onClick)

@Composable
fun Pill(text: String, container: Color, content: Color = Color.White) {
    Text(
        text,
        style = MaterialTheme.typography.labelSmall,
        fontWeight = FontWeight.SemiBold,
        color = content,
        modifier = Modifier
            .clip(RoundedCornerShape(50))
            .background(container)
            .padding(horizontal = 7.dp, vertical = 2.dp),
    )
}

@Composable
fun statusColour(s: PrintStatus): Color = when (s) {
    PrintStatus.Printed -> Color(0xFF2E9E5B)
    PrintStatus.Failed -> MaterialTheme.colorScheme.error
    PrintStatus.ToPrint -> VaultOrange
    PrintStatus.NeedsRemix -> Color(0xFF6C6C7A)
}

/** The square thumbnail backdrop the web app uses. */
@Composable
fun thumbBackground(): Brush = Brush.radialGradient(
    listOf(MaterialTheme.colorScheme.surfaceContainerHigh, MaterialTheme.colorScheme.surfaceContainerLow),
)

@OptIn(ExperimentalFoundationApi::class)
@Composable
fun ModelCard(
    m: ModelSummary,
    api: ApiClient?,
    onClick: () -> Unit,
    onLongClick: () -> Unit,
    selected: Boolean = false,
) {
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
        border = if (selected) BorderStroke(2.dp, VaultOrange) else null,
        modifier = Modifier.combinedClickable(onClick = onClick, onLongClick = onLongClick, onLongClickLabel = "Actions"),
    ) {
        Box(Modifier.fillMaxWidth().aspectRatio(1f).background(thumbBackground())) {
            if (m.coverFileId != null && api != null) {
                AsyncImage(
                    model = api.thumbUrl(m.coverFileId),
                    contentDescription = null,
                    contentScale = if (m.coverHasPreview) ContentScale.Fit else ContentScale.Crop,
                    modifier = Modifier.fillMaxSize(),
                )
            } else {
                Text(
                    if (m.processing) "Processing…" else "No preview",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.align(Alignment.Center),
                )
            }
            Row(Modifier.align(Alignment.TopStart).padding(6.dp), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                if (m.untriaged && m.deletedAt == null) Pill("New", VaultOrange, Color(0xFF1A0F05))
            }
            Row(Modifier.align(Alignment.TopEnd).padding(6.dp), horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
                if (m.me.favourite) Icon(Icons.Default.Favorite, contentDescription = "Favourite", tint = Color(0xFFFF6B8A), modifier = Modifier.size(18.dp))
                if (m.flagCount > 0) Pill("⚑ ${m.flagCount}", MaterialTheme.colorScheme.error)
                PrintStatus.of(m.me.status)?.let { Pill(it.label, statusColour(it)) }
            }
        }
        Column(Modifier.padding(horizontal = 10.dp, vertical = 8.dp)) {
            Text(m.name, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    listOfNotNull(
                        if (m.partCount > 0) "${m.partCount} part${if (m.partCount == 1) "" else "s"}" else "No mesh",
                        m.dimensions,
                    ).joinToString(" · "),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
                m.me.rating?.takeIf { it > 0 }?.let {
                    Icon(Icons.Default.Star, contentDescription = null, tint = Color(0xFFE7B53C), modifier = Modifier.size(14.dp))
                    Text("$it", style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }
}

@Composable
fun ConfirmDialog(
    title: String,
    text: String,
    confirm: String,
    destructive: Boolean = false,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
) {
    // Back closes the confirmation and nothing else. Without this the screen's own Back
    // handler also ran, so Back on a printer's confirmation switched to the library.
    BackHandler(onBack = onDismiss)
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = { Text(text) },
        confirmButton = {
            TextButton(onClick = { onDismiss(); onConfirm() }) {
                Text(confirm, color = if (destructive) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary)
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

/** Saves a file from the server to Downloads/3DVault, with Android's own progress notification. */
fun downloadToPhone(context: Context, api: ApiClient, url: String, fileName: String) {
    val safe = fileName.replace(Regex("[\\\\/:*?\"<>|]"), "_")
    val request = DownloadManager.Request(Uri.parse(url))
        .addRequestHeader("Authorization", api.authHeader)
        .setTitle(safe)
        .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
        .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, "3DVault/$safe")
    context.getSystemService(DownloadManager::class.java).enqueue(request)
    Toast.makeText(context, "Downloading $safe", Toast.LENGTH_SHORT).show()
}

fun toast(context: Context, text: String) = Toast.makeText(context, text, Toast.LENGTH_LONG).show()
