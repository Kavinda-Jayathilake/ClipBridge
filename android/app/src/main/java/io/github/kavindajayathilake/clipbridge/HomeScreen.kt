package io.github.kavindajayathilake.clipbridge

import android.Manifest
import android.app.StatusBarManager
import android.content.ClipData
import android.content.ClipboardManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.drawable.Icon as AndroidIcon
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.net.URI

// ---- small icons, drawn from Material icon paths (Apache 2.0), so no icon library is needed ----

private fun icon(name: String, pathData: String): ImageVector =
    ImageVector.Builder(name, 24.dp, 24.dp, 24f, 24f)
        .addPath(PathParser().parsePathString(pathData).toNodes(), fill = SolidColor(Color.Black))
        .build()

private val DownloadIcon = icon("download", "M19,9h-4V3H9v6H5l7,7 7,-7zM5,18v2h14v-2H5z")
private val CopyIcon = icon(
    "copy",
    "M16,1L4,1c-1.1,0 -2,0.9 -2,2l0,14l2,0L4,3l12,0L16,1zM19,5L8,5c-1.1,0 -2,0.9 -2,2l0,14c0,1.1 0.9,2 2,2l11,0c1.1,0 2,-0.9 2,-2L21,7c0,-1.1 -0.9,-2 -2,-2zM19,21L8,21L8,7l11,0l0,14z"
)
private val CheckIcon = icon("check", "M9,16.17L4.83,12l-1.42,1.41L9,19 21,7l-1.41,-1.41z")
private val AddIcon = icon("add", "M19,13h-6v6h-2v-6H5v-2h6V5h2v6h6v2z")
private val PowerIcon = icon(
    "power",
    "M13,3h-2v10h2V3zM17.83,5.17l-1.42,1.42C17.99,7.86 19,9.81 19,12c0,3.87 -3.13,7 -7,7s-7,-3.13 -7,-7c0,-2.19 1.01,-4.14 2.58,-5.42L6.17,5.17C4.23,6.82 3,9.26 3,12c0,4.97 4.03,9 9,9s9,-4.03 9,-9c0,-2.74 -1.23,-5.18 -3.17,-6.83z"
)

private val SyncedGreen = Color(0xFF2E9E57)

/** A round button with an icon and a one-word caption underneath. */
@Composable
private fun RoundIconButton(
    icon: ImageVector,
    description: String,
    label: String,
    container: Color,
    content: Color,
    loading: Boolean = false,
    size: Dp = 64.dp,
    onClick: () -> Unit
) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Box(
            Modifier
                .size(size)
                .clip(CircleShape)
                .background(container)
                .clickable(enabled = !loading, role = Role.Button, onClick = onClick),
            contentAlignment = Alignment.Center
        ) {
            if (loading) {
                CircularProgressIndicator(Modifier.size(28.dp), strokeWidth = 3.dp, color = content)
            } else {
                Icon(icon, contentDescription = description, tint = content, modifier = Modifier.size(28.dp))
            }
        }
        Spacer(Modifier.height(6.dp))
        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** The screen of a paired tablet: how the sync is doing, and three round buttons. */
@Composable
fun HomeScreen(onUnpaired: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val syncStatus by SyncState.status.collectAsState()
    val syncMessage by SyncState.message.collectAsState()
    val live = syncStatus == "live"
    // Read again whenever the service reports something, because it can change the address.
    val server = remember(syncMessage, syncStatus) { Store.server(context) ?: "" }
    val shownHost = remember(server) { runCatching { URI(server).host }.getOrNull() ?: server }

    var fetching by remember { mutableStateOf(false) }
    var latestText by remember { mutableStateOf<String?>(null) }
    var note by remember { mutableStateOf("") }
    var copied by remember { mutableStateOf(false) }
    var askForget by remember { mutableStateOf(false) }

    val notifLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { }

    // Being on this screen means we are paired: make sure the background sync runs.
    LaunchedEffect(Unit) {
        if (context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
            != PackageManager.PERMISSION_GRANTED
        ) {
            notifLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
        context.startForegroundService(Intent(context, SyncService::class.java))
    }

    fun leave() {
        context.stopService(Intent(context, SyncService::class.java))
        Store.clear(context)
        SyncState.status.value = "stopped"
        SyncState.message.value = ""
        onUnpaired()
    }

    // The server no longer knows this tablet (the service has already cleared the pairing).
    LaunchedEffect(syncStatus) {
        if (syncStatus == "rejected") leave()
    }

    LaunchedEffect(copied) {
        if (copied) {
            delay(2000)
            copied = false
        }
    }

    Box(Modifier.fillMaxSize().safeDrawingPadding(), contentAlignment = Alignment.TopCenter) {
        Column(Modifier.widthIn(max = 560.dp).fillMaxSize().padding(horizontal = 24.dp, vertical = 16.dp)) {

            // Top: a dot (green = syncing, grey = not connected) and the laptop's address.
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    Modifier
                        .size(12.dp)
                        .clip(CircleShape)
                        .background(if (live) SyncedGreen else MaterialTheme.colorScheme.outline)
                        .semantics { contentDescription = if (live) "Synced" else "Not connected" }
                )
                Spacer(Modifier.size(12.dp))
                Text(shownHost, style = MaterialTheme.typography.titleMedium)
            }

            Spacer(Modifier.weight(1f))

            // Middle: fetch the newest item from the laptop, then copy it.
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(32.dp, Alignment.CenterHorizontally)
            ) {
                RoundIconButton(
                    icon = DownloadIcon,
                    description = "Fetch the latest item from the laptop",
                    label = "Fetch",
                    container = MaterialTheme.colorScheme.primary,
                    content = MaterialTheme.colorScheme.onPrimary,
                    loading = fetching,
                    size = 80.dp
                ) {
                    val token = Store.token(context) ?: return@RoundIconButton
                    fetching = true
                    note = ""
                    scope.launch {
                        try {
                            val l = withContext(Dispatchers.IO) { Api.latest(server, token) }
                            if (l.kind == "text") {
                                latestText = l.text
                            } else {
                                latestText = null
                                note = "The latest item is an image."
                            }
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: UnauthorizedException) {
                            leave()
                        } catch (e: Exception) {
                            note = "Could not reach the laptop."
                        }
                        fetching = false
                    }
                }
                latestText?.let { txt ->
                    RoundIconButton(
                        icon = if (copied) CheckIcon else CopyIcon,
                        description = "Copy to this tablet's clipboard",
                        label = if (copied) "Copied" else "Copy",
                        container = MaterialTheme.colorScheme.secondaryContainer,
                        content = MaterialTheme.colorScheme.onSecondaryContainer,
                        size = 80.dp
                    ) {
                        val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                        cm.setPrimaryClip(ClipData.newPlainText("ClipBridge", txt))
                        copied = true
                    }
                }
            }

            latestText?.let { txt ->
                Spacer(Modifier.height(20.dp))
                Card(
                    shape = RoundedCornerShape(16.dp),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(
                        txt,
                        maxLines = 8,
                        overflow = TextOverflow.Ellipsis,
                        style = MaterialTheme.typography.bodyLarge,
                        modifier = Modifier.padding(16.dp)
                    )
                }
            }
            if (note.isNotBlank()) {
                Spacer(Modifier.height(12.dp))
                Text(
                    note,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.fillMaxWidth()
                )
            }

            Spacer(Modifier.weight(1f))

            // Bottom: add the Quick Settings tile (left), forget this laptop (right, red).
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.Bottom
            ) {
                RoundIconButton(
                    icon = AddIcon,
                    description = "Add the Send clipboard tile to Quick Settings",
                    label = "Add tile",
                    container = MaterialTheme.colorScheme.secondaryContainer,
                    content = MaterialTheme.colorScheme.onSecondaryContainer,
                    size = 56.dp
                ) {
                    val sbm = context.getSystemService(StatusBarManager::class.java)
                    sbm.requestAddTileService(
                        ComponentName(context, SendTileService::class.java),
                        "Send clipboard",
                        AndroidIcon.createWithResource(context, R.drawable.ic_tile),
                        context.mainExecutor
                    ) { result ->
                        note = when (result) {
                            StatusBarManager.TILE_ADD_REQUEST_RESULT_TILE_ADDED -> "Tile added."
                            StatusBarManager.TILE_ADD_REQUEST_RESULT_TILE_ALREADY_ADDED -> "The tile is already there."
                            StatusBarManager.TILE_ADD_REQUEST_RESULT_TILE_NOT_ADDED -> "Tile not added."
                            else -> "Could not add the tile."
                        }
                    }
                }
                RoundIconButton(
                    icon = PowerIcon,
                    description = "Forget this laptop",
                    label = "Forget",
                    container = MaterialTheme.colorScheme.error,
                    content = MaterialTheme.colorScheme.onError,
                    size = 56.dp
                ) { askForget = true }
            }
        }
    }

    if (askForget) {
        AlertDialog(
            onDismissRequest = { askForget = false },
            title = { Text("Forget this laptop?") },
            text = { Text("Syncing stops, and you will have to pair this tablet again.") },
            confirmButton = {
                TextButton(onClick = {
                    askForget = false
                    val token = Store.token(context)
                    scope.launch {
                        if (token != null) {
                            // Tell the laptop too; if it cannot be reached, forgetting here still works.
                            withContext(Dispatchers.IO) { runCatching { Api.forget(server, token) } }
                        }
                        leave()
                    }
                }) { Text("Forget", color = MaterialTheme.colorScheme.error) }
            },
            dismissButton = { TextButton(onClick = { askForget = false }) { Text("Cancel") } }
        )
    }
}
