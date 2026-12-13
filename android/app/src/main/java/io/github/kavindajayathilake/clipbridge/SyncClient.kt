package io.github.kavindajayathilake.clipbridge

import java.util.concurrent.TimeUnit
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject

/**
 * Keeps a WebSocket to the server open and calls onSeq for every
 * {"seq": n} notification. Reconnects with backoff (1 s up to 15 s).
 * After two failed attempts in a row it calls onUnreachable (the caller can
 * look for a new address). Throws UnauthorizedException if the token is rejected.
 */
suspend fun runSync(
    serverProvider: () -> String,
    token: String,
    onStatus: (String) -> Unit,
    onUnreachable: suspend () -> Unit,
    onSeq: suspend (Long) -> Unit
) {
    val sslContext = Trust.pinnedContext()
    val trustManager = Trust.pinnedTrustManager()
    if (sslContext == null || trustManager == null) {
        onStatus("no trusted CA (forget this device and pair again)")
        return
    }
    val builder = OkHttpClient.Builder()
        .sslSocketFactory(sslContext.socketFactory, trustManager)
        .pingInterval(30, TimeUnit.SECONDS)
    Trust.hostnameVerifier()?.let { builder.hostnameVerifier(it) }
    val client = builder.build()

    var backoff = 1000L
    var failures = 0

    while (currentCoroutineContext().isActive) {
        // Read the address again every time: it may have been updated.
        val url = serverProvider().trim().trimEnd('/')
            .replaceFirst("https://", "wss://") + "/api/v1/sync"
        onStatus("connecting...")
        val events = Channel<Long>(Channel.UNLIMITED)
        var rejected = false
        var gotEvent = false

        val ws = client.newWebSocket(
            Request.Builder().url(url).build(),
            object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) {
                    webSocket.send(JSONObject().put("token", token).toString())
                }

                override fun onMessage(webSocket: WebSocket, text: String) {
                    val seq = runCatching { JSONObject(text).optLong("seq", -1) }
                        .getOrDefault(-1)
                    if (seq >= 0) events.trySend(seq)
                }

                override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                    if (code == 1008) rejected = true
                    webSocket.close(1000, null)
                    events.close()
                }

                override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                    if (code == 1008) rejected = true
                    events.close()
                }

                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                    events.close()
                }
            }
        )

        try {
            for (seq in events) {
                gotEvent = true
                failures = 0
                backoff = 1000L
                onStatus("live")
                onSeq(seq)
            }
        } finally {
            ws.cancel()
        }

        if (rejected) throw UnauthorizedException()
        if (!gotEvent) {
            failures++
            if (failures >= 2) {
                failures = 0
                onUnreachable()
            }
        }
        onStatus("disconnected, retrying in ${backoff / 1000} s")
        delay(backoff)
        backoff = minOf(backoff * 2, 15000L)
    }
}