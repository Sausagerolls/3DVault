package com.vault3d.app.data

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import java.net.Inet4Address

data class FoundServer(val name: String, val url: String, val id: String?)

/**
 * Finds 3DVault servers on the local network from the `_3dvault._tcp` service each server
 * announces (server/app/announce.py), so nobody has to type an address.
 */
class ServerDiscovery(private val context: Context) {

    @Suppress("DEPRECATION") // resolveService and host are deprecated from API 34 but still work, and minSdk is 29.
    fun servers(): Flow<List<FoundServer>> = callbackFlow {
        val nsd = context.getSystemService(NsdManager::class.java)
        val lock = Any()
        val found = linkedMapOf<String, FoundServer>()
        val queue = ArrayDeque<NsdServiceInfo>()
        var resolving = false

        fun publish() = trySend(synchronized(lock) { found.values.toList() })

        // NsdManager resolves one service at a time before Android 14, so they queue.
        fun next() {
            val info = synchronized(lock) {
                if (resolving) return
                queue.removeFirstOrNull()?.also { resolving = true }
            } ?: return
            nsd.resolveService(info, object : NsdManager.ResolveListener {
                override fun onResolveFailed(info: NsdServiceInfo, errorCode: Int) {
                    synchronized(lock) { resolving = false }
                    next()
                }

                override fun onServiceResolved(info: NsdServiceInfo) {
                    val host = info.host
                    if (host is Inet4Address) {
                        val path = info.attributes["path"]?.let { String(it) }?.takeIf { it.startsWith("/") } ?: "/"
                        val id = info.attributes["id"]?.let { String(it) }
                        synchronized(lock) {
                            found[info.serviceName] = FoundServer(info.serviceName, "http://${host.hostAddress}:${info.port}$path", id)
                        }
                        publish()
                    }
                    synchronized(lock) { resolving = false }
                    next()
                }
            })
        }

        val listener = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(serviceType: String) {}
            override fun onDiscoveryStopped(serviceType: String) {}
            override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {
                close()
            }

            override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) {}
            override fun onServiceFound(info: NsdServiceInfo) {
                synchronized(lock) { queue.addLast(info) }
                next()
            }

            override fun onServiceLost(info: NsdServiceInfo) {
                synchronized(lock) { found.remove(info.serviceName) }
                publish()
            }
        }

        nsd.discoverServices("_3dvault._tcp", NsdManager.PROTOCOL_DNS_SD, listener)
        awaitClose { runCatching { nsd.stopServiceDiscovery(listener) } }
    }
}
