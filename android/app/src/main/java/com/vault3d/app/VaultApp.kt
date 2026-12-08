package com.vault3d.app

import android.app.Application
import android.content.Context
import android.os.Build
import android.provider.Settings
import coil3.ImageLoader
import coil3.PlatformContext
import coil3.SingletonImageLoader
import coil3.network.okhttp.OkHttpNetworkFetcherFactory
import coil3.request.crossfade
import com.vault3d.app.api.ApiClient
import com.vault3d.app.api.ApiException
import com.vault3d.app.data.Preferences
import com.vault3d.app.data.Session
import com.vault3d.app.data.SessionStore
import com.vault3d.app.prints.PrintNotifier
import com.vault3d.app.update.UpdateWorker
import com.vault3d.app.update.Updater
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

class VaultApp : Application(), SingletonImageLoader.Factory {
    lateinit var vault: Vault
        private set

    override fun onCreate() {
        super.onCreate()
        vault = Vault(this)
        UpdateWorker.schedule(this, vault.updater.canSelfUpdate && vault.prefs.autoUpdate.value)
        if (vault.session.value != null) PrintNotifier.schedule(this)
    }

    override fun newImageLoader(context: PlatformContext): ImageLoader =
        ImageLoader.Builder(context)
            .components { add(OkHttpNetworkFetcherFactory(callFactory = { vault.http })) }
            .crossfade(true)
            .build()
}

/** App-wide state: the session, the HTTP client, settings and the updater. */
class Vault(private val context: Context) {
    private val store = SessionStore(context)
    val prefs = Preferences(context)

    private val _session = MutableStateFlow(store.load())
    val session: StateFlow<Session?> = _session

    /**
     * One client for the API and images. Requests to the signed-in server get the device token;
     * requests anywhere else (GitHub) never do.
     */
    val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .addInterceptor { chain ->
            var req = chain.request()
            val s = _session.value
            val server = s?.server?.toHttpUrlOrNull()
            if (s != null && server != null && req.header("Authorization") == null && sameServer(req.url, server)) {
                req = req.newBuilder().header("Authorization", "Bearer ${s.token}").build()
            }
            chain.proceed(req)
        }
        .build()

    val updater = Updater(context, http)

    val api: ApiClient?
        get() = _session.value?.let { s -> s.server.toHttpUrlOrNull()?.let { ApiClient(it, s.token, http) } }

    val lastServer get() = store.lastServer

    suspend fun signIn(server: HttpUrl, username: String, password: String) {
        val result = ApiClient.login(http, server, username, password, deviceName())
        val s = Session(server.toString(), result.token, result.user)
        store.save(s)
        _session.value = s
        PrintNotifier.schedule(context)
    }

    suspend fun signOut() {
        api?.logout()
        forget()
    }

    /** Drops the session without telling the server, after it has refused the token. */
    fun forget() {
        store.clear()
        _session.value = null
        PrintNotifier.clear(context)
    }

    /** Runs an API call, signing out if the server no longer accepts the token. */
    suspend fun <T> call(block: suspend (ApiClient) -> T): T {
        val api = api ?: throw ApiException(401, "Signed out")
        try {
            return block(api)
        } catch (e: ApiException) {
            if (e.isUnauthorised) forget()
            throw e
        }
    }

    private fun deviceName(): String =
        Settings.Global.getString(context.contentResolver, Settings.Global.DEVICE_NAME)?.takeIf { it.isNotBlank() }
            ?: "${Build.MANUFACTURER.replaceFirstChar { it.uppercase() }} ${Build.MODEL}"

    private fun sameServer(a: HttpUrl, b: HttpUrl) = a.scheme == b.scheme && a.host == b.host && a.port == b.port
}
