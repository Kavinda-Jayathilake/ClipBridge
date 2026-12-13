package io.github.kavindajayathilake.clipbridge

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Handler
import android.os.Looper
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.withTimeoutOrNull

data class Laptop(val name: String, val host: String, val port: Int, val hostName: String)

/**
 * Searches the local network for ClipBridge servers. Calls onFound for each one.
 * Returns a function that stops the search.
 */
@Suppress("DEPRECATION")
fun findLaptops(
    context: Context,
    onFound: (Laptop) -> Unit,
    onMessage: (String) -> Unit
): () -> Unit {
    val nsd = context.getSystemService(NsdManager::class.java)
    val main = Handler(Looper.getMainLooper())

    fun newResolveListener(): NsdManager.ResolveListener = object : NsdManager.ResolveListener {
        override fun onResolveFailed(info: NsdServiceInfo, errorCode: Int) {
            main.post { onMessage("Could not resolve ${info.serviceName} (error $errorCode)") }
        }

        override fun onServiceResolved(info: NsdServiceInfo) {
            val host = info.host?.hostAddress ?: return
            val hostName = info.attributes["host"]?.let { String(it) } ?: ""
            main.post { onFound(Laptop(info.serviceName, host, info.port, hostName)) }
        }
    }

    val discovery = object : NsdManager.DiscoveryListener {
        override fun onDiscoveryStarted(serviceType: String) {
            main.post { onMessage("Searching...") }
        }

        override fun onServiceFound(info: NsdServiceInfo) {
            nsd.resolveService(info, newResolveListener())
        }

        override fun onServiceLost(info: NsdServiceInfo) {}
        override fun onDiscoveryStopped(serviceType: String) {}

        override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {
            main.post { onMessage("Search failed (error $errorCode)") }
        }

        override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) {}
    }

    nsd.discoverServices("_clipbridge._tcp", NsdManager.PROTOCOL_DNS_SD, discovery)
    return {
        try {
            nsd.stopServiceDiscovery(discovery)
        } catch (e: IllegalArgumentException) {
            // already stopped
        }
    }
}

/** Looks for the laptop announcing this host name; null if not seen in time. */
suspend fun findLaptopByHostName(
    context: Context,
    hostName: String,
    timeoutMs: Long = 6000
): Laptop? {
    val result = CompletableDeferred<Laptop>()
    val stop = findLaptops(
        context,
        onFound = { l ->
            if (l.hostName.equals(hostName, ignoreCase = true)) result.complete(l)
        },
        onMessage = {}
    )
    val found = withTimeoutOrNull(timeoutMs) { result.await() }
    stop()
    return found
}

/** Finds the paired laptop again and saves its address. True if the address changed. */
suspend fun refreshAddress(context: Context): Boolean {
    val name = Store.serverName(context) ?: return false
    val laptop = findLaptopByHostName(context, name) ?: return false
    val newServer = "https://${laptop.host}:${laptop.port}"
    if (newServer == Store.server(context)) return false
    Store.saveServer(context, newServer)
    return true
}