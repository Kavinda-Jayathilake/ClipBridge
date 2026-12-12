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

/** What the service tells the screen. */
object SyncState {
    val status = MutableStateFlow("stopped")
    val message = MutableStateFlow("")
    @Volatile var lastSent: String? = null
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
            job = scope.launch { sync(server, token) }
        }
        return START_STICKY
    }

    private suspend fun sync(server: String, token: String) {
        var lastSeq = -1L
        try {
            runSync(server, token, onStatus = { SyncState.status.value = it }) { seq ->
                // First notification only records the current item (see receive.py).
                if (lastSeq >= 0 && seq != lastSeq) {
                    try {
                        val l = withContext(Dispatchers.IO) { Api.latest(server, token) }
                        if (l.kind == "text") {
                            if (l.text == SyncState.lastSent) {
                                SyncState.message.value = "Sent #${l.seq} to the laptop"
                            } else {
                                val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                                cm.setPrimaryClip(ClipData.newPlainText("ClipBridge", l.text))
                                SyncState.message.value = "Copied text #${l.seq} from the laptop"
                            }
                            SyncState.lastSent = null
                        } else {
                            SyncState.message.value = "New image #${l.seq} (images come later)"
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

    private fun startInForeground() {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel("sync", "ClipBridge sync", NotificationManager.IMPORTANCE_LOW)
        )
        val n = Notification.Builder(this, "sync")
            .setContentTitle("ClipBridge")
            .setContentText("Receiving clipboard from your laptop")
            .setSmallIcon(android.R.drawable.stat_notify_sync)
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