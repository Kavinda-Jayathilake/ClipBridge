package io.github.kavindajayathilake.clipbridge

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import androidx.core.content.FileProvider
import java.io.File
import android.app.PendingIntent

/** What the service tells the screen. */
object SyncState {
    val status = MutableStateFlow("stopped")
    val message = MutableStateFlow("")
    @Volatile var lastSent: String? = null
    @Volatile var lastSentImage: String? = null
}

class SyncService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var job: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startInForeground()
        val server = Store.server(this)
        val token = Store.token(this)
        if (server == null || token == null) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (job?.isActive != true) {
            job = scope.launch { sync(token) }
        }
        return START_STICKY
    }

    private suspend fun sync(token: String) {
        var lastSeq = -1L
        try {
            runSync(
                serverProvider = { Store.server(this) ?: "" },
                token = token,
                onStatus = { SyncState.status.value = it },
                onUnreachable = {
                    if (refreshAddress(applicationContext)) {
                        SyncState.message.value = "Laptop address updated to ${Store.server(this)}"
                    }
                }
            ) { seq ->
                val server = Store.server(this) ?: return@runSync
                if (lastSeq >= 0 && seq != lastSeq) {
                    try {
                        val l = withContext(Dispatchers.IO) { Api.latest(server, token) }
                        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                        if (l.kind == "text") {
                            if (l.text == SyncState.lastSent) {
                                SyncState.message.value = "Sent #${l.seq} to the laptop"
                            } else {
                                cm.setPrimaryClip(ClipData.newPlainText("ClipBridge", l.text))
                                SyncState.message.value = "Copied text #${l.seq} from the laptop"
                            }
                            SyncState.lastSent = null
                        } else if (l.kind == "image") {
                            if (l.sha256.isNotEmpty() && l.sha256 == SyncState.lastSentImage) {
                                SyncState.message.value = "Sent image #${l.seq} to the laptop"
                            } else {
                                applyImage(cm, server, token, l)
                            }
                            SyncState.lastSentImage = null
                        }
                    } catch (e: UnauthorizedException) {
                        throw e
                    } catch (e: Exception) {
                        SyncState.message.value = "Fetch failed: ${e.message}"
                    }
                }
                lastSeq = seq
            }
        } catch (e: UnauthorizedException) {
            Store.clear(this)
            SyncState.status.value = "rejected"
            SyncState.message.value = e.message ?: "Not paired"
            stopSelf()
        }
    }

    private suspend fun applyImage(
        cm: ClipboardManager, server: String, token: String, l: Latest
    ) {
        val ext = when (l.mime) {
            "image/png" -> "png"
            "image/jpeg" -> "jpg"
            "image/webp" -> "webp"
            "image/gif" -> "gif"
            else -> null
        }
        if (ext == null) {
            SyncState.message.value = "Image type ${l.mime} is not supported"
            return
        }
        val uri = withContext(Dispatchers.IO) {
            val dir = File(cacheDir, "clip")
            dir.mkdirs()
            dir.listFiles()?.forEach { it.delete() } // keep only the newest image
            val file = File(dir, "clipbridge-${l.seq}.$ext")
            Api.downloadImage(server, token, l.seq, file)
            FileProvider.getUriForFile(this@SyncService, "$packageName.fileprovider", file)
        }
        cm.setPrimaryClip(ClipData.newUri(contentResolver, "ClipBridge image", uri))
        SyncState.message.value = "Copied image #${l.seq} from the laptop"
    }

    private fun startInForeground() {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel("sync", "ClipBridge sync", NotificationManager.IMPORTANCE_LOW)
        )
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE
        )
        val n = Notification.Builder(this, "sync")
            .setContentTitle("ClipBridge")
            .setContentText("Receiving clipboard from your laptop")
            .setSmallIcon(R.drawable.ic_tile)
            .setContentIntent(open)
            .setOngoing(true)
            .build()
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING)
        } else {
            startForeground(1, n)
        }
    }

    override fun onDestroy() {
        scope.cancel()
        SyncState.status.value = "stopped"
        super.onDestroy()
    }
}