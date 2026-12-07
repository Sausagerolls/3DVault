package com.vault3d.app.update

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.IntentCompat
import com.vault3d.app.BuildConfig
import com.vault3d.app.api.VaultJson
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.IOException
import java.security.MessageDigest

@Serializable
data class GhAsset(val name: String, val browserDownloadUrl: String, val size: Long = 0)

@Serializable
data class GhRelease(
    val tagName: String,
    val name: String? = null,
    val body: String? = null,
    val htmlUrl: String = "",
    val prerelease: Boolean = false,
    val draft: Boolean = false,
    val assets: List<GhAsset> = emptyList(),
)

data class AvailableUpdate(val version: String, val notes: String, val apk: GhAsset, val checksum: GhAsset?, val page: String)

sealed interface UpdateState {
    data object Idle : UpdateState
    data object Checking : UpdateState
    data object UpToDate : UpdateState
    data class Available(val update: AvailableUpdate) : UpdateState
    data class Downloading(val update: AvailableUpdate, val progress: Float) : UpdateState
    data class Installing(val update: AvailableUpdate) : UpdateState
    data class Failed(val message: String, val update: AvailableUpdate? = null) : UpdateState
}

/**
 * Updates from this repository's GitHub releases, with no store involved. CI attaches
 * `3DVault-<version>.apk` and its `.sha256` to every `v*` release (.github/workflows/android.yml).
 *
 * Before installing, the download is checked against its checksum and must be signed with the
 * same certificate as this app. Android also refuses an update signed with another key.
 */
class Updater(private val context: Context, private val http: OkHttpClient) {
    val state = MutableStateFlow<UpdateState>(UpdateState.Idle)

    val currentVersion: String = BuildConfig.VERSION_NAME.removeSuffix("-debug")

    /** Debug builds are signed with a different key, so they can't take release updates. */
    val canSelfUpdate = !BuildConfig.DEBUG

    suspend fun check(beta: Boolean): AvailableUpdate? {
        state.value = UpdateState.Checking
        return try {
            val found = latest(beta)
            state.value = if (found != null) UpdateState.Available(found) else UpdateState.UpToDate
            found
        } catch (e: Exception) {
            state.value = UpdateState.Failed(e.message ?: "Couldn't check for updates")
            null
        }
    }

    /** Checks without changing what the Settings screen shows, for the daily background check. */
    suspend fun latest(beta: Boolean): AvailableUpdate? = withContext(Dispatchers.IO) {
        val repo = BuildConfig.UPDATE_REPO
        val releases: List<GhRelease> = if (beta) {
            VaultJson.decodeFromString(ListSerializer(GhRelease.serializer()), fetch("https://api.github.com/repos/$repo/releases?per_page=10"))
        } else {
            listOf(VaultJson.decodeFromString(GhRelease.serializer(), fetch("https://api.github.com/repos/$repo/releases/latest")))
        }
        val release = releases.firstOrNull { !it.draft && (beta || !it.prerelease) && it.apkAsset() != null } ?: return@withContext null
        val version = release.tagName.removePrefix("v")
        if (compareVersions(version, currentVersion) <= 0) return@withContext null
        val apk = release.apkAsset()!!
        AvailableUpdate(
            version = version,
            notes = release.body.orEmpty().trim(),
            apk = apk,
            checksum = release.assets.firstOrNull { it.name == apk.name + ".sha256" },
            page = release.htmlUrl,
        )
    }

    private fun GhRelease.apkAsset() = assets.firstOrNull { it.name.endsWith(".apk") && it.name.startsWith("3DVault") }

    private fun fetch(url: String): String {
        val req = Request.Builder().url(url)
            .header("Accept", "application/vnd.github+json")
            .header("User-Agent", "3DVault-Android")
            .build()
        http.newCall(req).execute().use { r ->
            if (r.code == 404) return "[]".takeIf { url.contains("per_page") } ?: throw IOException("No releases yet")
            if (!r.isSuccessful) throw IOException("GitHub answered ${r.code}")
            return r.body.string()
        }
    }

    /** Is the app allowed to install updates? Android asks once, in its own settings. */
    fun canInstall() = context.packageManager.canRequestPackageInstalls()

    fun openInstallPermission(): Intent =
        Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    suspend fun downloadAndInstall(update: AvailableUpdate) {
        try {
            state.value = UpdateState.Downloading(update, 0f)
            val apk = download(update)
            verify(apk, update)
            state.value = UpdateState.Installing(update)
            install(apk)
        } catch (e: Exception) {
            state.value = UpdateState.Failed(e.message ?: "The update failed", update)
        }
    }

    private suspend fun download(update: AvailableUpdate): File = withContext(Dispatchers.IO) {
        val dir = File(context.cacheDir, "updates").apply { deleteRecursively(); mkdirs() }
        val out = File(dir, "update.apk")
        val req = Request.Builder().url(update.apk.browserDownloadUrl).header("User-Agent", "3DVault-Android").build()
        http.newCall(req).execute().use { r ->
            if (!r.isSuccessful) throw IOException("Download failed (${r.code})")
            val total = r.body.contentLength().takeIf { it > 0 } ?: update.apk.size
            r.body.byteStream().use { input ->
                out.outputStream().use { output ->
                    val buf = ByteArray(64 * 1024)
                    var done = 0L
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        output.write(buf, 0, n)
                        done += n
                        if (total > 0) state.value = UpdateState.Downloading(update, (done.toFloat() / total).coerceAtMost(1f))
                    }
                }
            }
        }
        out
    }

    private suspend fun verify(apk: File, update: AvailableUpdate) = withContext(Dispatchers.IO) {
        update.checksum?.let { sum ->
            val expected = fetch(sum.browserDownloadUrl).trim().split(Regex("\\s+")).first().lowercase()
            if (sha256(apk) != expected) throw IOException("The download is damaged (checksum doesn't match). Try again.")
        } ?: throw IOException("The release has no checksum, so it can't be checked.")

        val pm = context.packageManager
        val archive = pm.getPackageArchiveInfo(apk.path, PackageManager.GET_SIGNING_CERTIFICATES)
            ?: throw IOException("The download isn't a valid app.")
        if (archive.packageName != context.packageName) throw IOException("The download is a different app.")
        val mine = signers(pm.getPackageInfo(context.packageName, PackageManager.GET_SIGNING_CERTIFICATES))
        val theirs = signers(archive)
        if (theirs.isEmpty() || mine.intersect(theirs).isEmpty()) {
            throw IOException("The update isn't signed with 3DVault's key, so it wasn't installed.")
        }
    }

    private fun signers(info: PackageInfo): Set<String> {
        val si = info.signingInfo ?: return emptySet()
        val sigs = if (si.hasMultipleSigners()) si.apkContentsSigners else si.signingCertificateHistory
        return sigs.orEmpty().map { hex(MessageDigest.getInstance("SHA-256").digest(it.toByteArray())) }.toSet()
    }

    private fun install(apk: File) {
        val installer = context.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(context.packageName)
            setSize(apk.length())
            // Once 3DVault has installed itself, Android may skip the confirmation.
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
        }
        val id = installer.createSession(params)
        installer.openSession(id).use { session ->
            session.openWrite("base.apk", 0, apk.length()).use { out ->
                apk.inputStream().use { it.copyTo(out) }
                session.fsync(out)
            }
            val intent = Intent(context, InstallResultReceiver::class.java)
            val pending = PendingIntent.getBroadcast(context, id, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE)
            session.commit(pending.intentSender)
        }
    }

    companion object {
        fun compareVersions(a: String, b: String): Int {
            fun parts(v: String) = v.split('.', '-').map { p -> p.takeWhile(Char::isDigit).toIntOrNull() ?: 0 }
            val pa = parts(a)
            val pb = parts(b)
            for (i in 0 until maxOf(pa.size, pb.size)) {
                val c = pa.getOrElse(i) { 0 }.compareTo(pb.getOrElse(i) { 0 })
                if (c != 0) return c
            }
            return 0
        }

        private fun sha256(f: File): String {
            val md = MessageDigest.getInstance("SHA-256")
            f.inputStream().use { input ->
                val buf = ByteArray(64 * 1024)
                while (true) {
                    val n = input.read(buf)
                    if (n < 0) break
                    md.update(buf, 0, n)
                }
            }
            return hex(md.digest())
        }

        private fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it) }

        /** Where the install result goes, so the Settings screen can show a failure. */
        val installEvents = MutableStateFlow<String?>(null)
    }
}

/** Receives the result of an install session and shows Android's confirmation when it's needed. */
class InstallResultReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                IntentCompat.getParcelableExtra(intent, Intent.EXTRA_INTENT, Intent::class.java)?.let {
                    context.startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                }
            }
            PackageInstaller.STATUS_SUCCESS -> Updater.installEvents.value = null
            PackageInstaller.STATUS_FAILURE_ABORTED -> Updater.installEvents.value = "The update was cancelled."
            else -> Updater.installEvents.value =
                intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE) ?: "The update couldn't be installed."
        }
    }
}
