package com.vault3d.app.prints

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.vault3d.app.MainActivity
import com.vault3d.app.R
import com.vault3d.app.Vault
import com.vault3d.app.VaultApp
import com.vault3d.app.api.PrintJob
import com.vault3d.app.api.formatFinishTime
import com.vault3d.app.api.printJob
import com.vault3d.app.api.printJobs
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.concurrent.TimeUnit

/**
 * This person's prints in the notification shade, with no push service: the app checks the
 * server while it's open and every 15 minutes in the background.
 *
 * - One ongoing notification for everything printing. One print shows its progress bar; with
 *   more, it lists a line per printer, the ones needing someone first. Both count down to the
 *   next finish by themselves, and on Android 16 it's a Live Update with a status bar chip.
 * - A separate notification as each print finishes or fails, so it's clear which printer needs
 *   someone.
 */
object PrintNotifier {
    private const val LIVE_CHANNEL = "prints-live"
    private const val DONE_CHANNEL = "prints-done"
    private const val LIVE_ID = 1100
    private const val DONE_TAG = "print-done"
    private const val WORK = "print-check"

    private val lock = Mutex()
    @Volatile private var lastSync = 0L

    /** Check now, unless the last check was moments ago (the Printers tab polls every 2 seconds). */
    suspend fun syncSoon(context: Context, vault: Vault) {
        if (System.currentTimeMillis() - lastSync > 15_000) sync(context, vault)
    }

    suspend fun sync(context: Context, vault: Vault) = lock.withLock {
        lastSync = System.currentTimeMillis()
        val api = vault.api ?: return@withLock
        val jobs = runCatching { api.printJobs(active = true, mine = true, external = true) }.getOrElse { return@withLock }
        val running = order(jobs.filter { it.state != "queued" })
        val prefs = context.getSharedPreferences("prints", Context.MODE_PRIVATE)
        val before = prefs.getStringSet("running", emptySet()).orEmpty().mapNotNull { it.toIntOrNull() }
        val notified = prefs.getStringSet("notified", emptySet()).orEmpty().toMutableSet()
        for (id in before.filter { id -> running.none { it.id == id } }) {
            val job = runCatching { api.printJob(id) }.getOrNull() ?: continue
            if (job.state in setOf("finished", "failed") && notified.add(id.toString())) notifyEnded(context, job)
        }
        prefs.edit()
            .putStringSet("running", running.map { it.id.toString() }.toSet())
            .putStringSet("notified", notified.toList().takeLast(200).toSet())
            .apply()
        showLive(context, running)
    }

    /** Signed out: nothing more to show. */
    fun clear(context: Context) {
        NotificationManagerCompat.from(context).cancel(LIVE_ID)
        context.getSharedPreferences("prints", Context.MODE_PRIVATE).edit().clear().apply()
        WorkManager.getInstance(context).cancelUniqueWork(WORK)
    }

    fun schedule(context: Context) {
        val request = PeriodicWorkRequestBuilder<PrintWorker>(15, TimeUnit.MINUTES)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .build()
        WorkManager.getInstance(context).enqueueUniquePeriodicWork(WORK, ExistingPeriodicWorkPolicy.KEEP, request)
    }

    /** Prints needing someone first (failed, paused), then the rest by which finishes soonest. */
    fun order(jobs: List<PrintJob>): List<PrintJob> = jobs.sortedWith(
        compareBy<PrintJob>({
            when (it.state) {
                "failed" -> 0
                "paused" -> 1
                else -> 2
            }
        }, { it.remainingS ?: Int.MAX_VALUE }),
    )

    private fun allowed(context: Context) =
        ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    private fun channels(context: Context) {
        val nm = context.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(LIVE_CHANNEL, "Prints in progress", NotificationManager.IMPORTANCE_LOW))
        nm.createNotificationChannel(NotificationChannel(DONE_CHANNEL, "Finished prints", NotificationManager.IMPORTANCE_HIGH))
    }

    private fun openPrinters(context: Context, request: Int = 0): PendingIntent = PendingIntent.getActivity(
        context, request,
        Intent(context, MainActivity::class.java).putExtra(MainActivity.EXTRA_OPEN, "printers")
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )

    private fun line(j: PrintJob, withModel: Boolean = true): String {
        val parts = mutableListOf(j.machineName)
        if (withModel) parts += j.modelName
        when (j.state) {
            "paused" -> parts += "Paused"
            "failed" -> parts += "Failed"
            "uploading" -> parts += "Sending"
            else -> {
                parts += "${j.progress.toInt()}%"
                j.remainingS?.takeIf { it > 0 }?.let { parts += "done ${formatFinishTime(it)}" }
            }
        }
        return parts.filter { it.isNotBlank() }.joinToString(" · ")
    }

    private fun showLive(context: Context, running: List<PrintJob>) {
        val nm = NotificationManagerCompat.from(context)
        if (running.isEmpty() || !allowed(context)) {
            nm.cancel(LIVE_ID)
            return
        }
        channels(context)
        val first = running.first()
        val soonest = running.filter { it.state == "printing" }.mapNotNull { it.remainingS?.takeIf { s -> s > 0 } }.minOrNull()
        val b = NotificationCompat.Builder(context, LIVE_CHANNEL)
            .setSmallIcon(R.drawable.ic_notification)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setSilent(true)
            .setCategory(NotificationCompat.CATEGORY_PROGRESS)
            .setContentIntent(openPrinters(context))
            .setRequestPromotedOngoing(true)
        if (soonest != null) {
            // Counts down to the next finish by itself between checks.
            b.setWhen(System.currentTimeMillis() + soonest * 1000L).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true)
        } else {
            b.setShowWhen(false)
        }
        if (running.size == 1) {
            val pct = first.progress.toInt().coerceIn(0, 100)
            b.setContentTitle(first.modelName.ifBlank { "Printing" })
                .setContentText(line(first, withModel = false))
                .setShortCriticalText(if (first.state == "paused") "Paused" else "$pct%")
                .setStyle(
                    NotificationCompat.ProgressStyle()
                        .addProgressSegment(NotificationCompat.ProgressStyle.Segment(100).setColor(if (first.state == "paused") 0xFFE7B53C.toInt() else 0xFFF08C3A.toInt()))
                        .setProgress(pct),
                )
        } else {
            val paused = running.count { it.state == "paused" }
            val failed = running.count { it.state == "failed" }
            val title = buildString {
                append("${running.size} prints running")
                if (failed > 0) append(" · $failed failed")
                if (paused > 0) append(" · $paused paused")
            }
            val lines = running.map(::line)
            b.setContentTitle(title)
                .setContentText(lines.first())
                .setShortCriticalText("${running.size} prints")
                .setStyle(NotificationCompat.BigTextStyle().bigText(lines.joinToString("\n")))
        }
        nm.notify(LIVE_ID, b.build())
    }

    private fun notifyEnded(context: Context, job: PrintJob) {
        if (!allowed(context)) return
        channels(context)
        val done = job.state == "finished"
        val text = if (done) "${job.modelName} is done on ${job.machineName}. Clear the bed for the next print."
        else "${job.modelName} stopped on ${job.machineName}. ${job.error}".trim()
        val n = NotificationCompat.Builder(context, DONE_CHANNEL)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(if (done) "Print finished" else "Print failed")
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setContentIntent(openPrinters(context, job.id))
            .setAutoCancel(true)
            .setGroup("printer-${job.machineId}")
            .build()
        NotificationManagerCompat.from(context).notify(DONE_TAG, job.id, n)
    }
}

class PrintWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val vault = (applicationContext as VaultApp).vault
        if (vault.session.value == null) return Result.success()
        PrintNotifier.sync(applicationContext, vault)
        return Result.success()
    }
}
