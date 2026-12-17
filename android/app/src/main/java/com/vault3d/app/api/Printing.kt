package com.vault3d.app.api

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.time.Duration
import java.time.LocalDate
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.time.format.TextStyle
import java.util.Locale

@Serializable
data class PrinterTemp(val temp: Double? = null, val target: Double? = null)

@Serializable
data class AmsSlot(val unit: Int = 0, val slot: Int = 0, val type: String = "", val color: String = "", val remaining: Int? = null)

/** An error or warning from the printer, with what it means and a link to the maker's help page. */
@Serializable
data class PrinterAlert(val code: String, val text: String = "", val url: String = "", val severity: String = "info")

@Serializable
data class PrinterStatus(
    /** offline | idle | preparing | printing | paused | finished | failed */
    val state: String = "offline",
    val progress: Double? = null,
    val layer: Int? = null,
    val totalLayers: Int? = null,
    val remainingS: Int? = null,
    val file: String? = null,
    val nozzle: PrinterTemp? = null,
    val bed: PrinterTemp? = null,
    val ams: List<AmsSlot>? = null,
    val message: String? = null,
    val alerts: List<PrinterAlert>? = null,
    /** The printer's light, or null when it has none 3DVault can switch. */
    val light: Boolean? = null,
    /** Print speed level: 1 silent, 2 standard, 3 sport, 4 ludicrous. Null when it can't be set. */
    val speed: Int? = null,
) {
    val isBusy get() = state in setOf("preparing", "printing", "paused")
}

/** A Home Assistant switch, light, fan or toggle attached to a printer. */
@Serializable
data class HomeSwitch(
    val id: Int,
    val entityId: String = "",
    val name: String,
    /** power, light, fan or other. */
    val role: String = "other",
    val autoOff: Boolean = false,
    val autoOffMinutes: Int = 0,
    val offAt: String? = null,
    /** null when the state isn't known. */
    val on: Boolean? = null,
    val error: String = "",
)

@Serializable
data class MachineCamera(val id: Int, val name: String, val fps: Int = 1, val height: Int = 0)

@Serializable
data class Spool(
    val id: Int,
    val brand: String = "",
    val material: String = "",
    val name: String = "",
    val colour: String = "",
    val diameter: Double = 1.75,
    val weightG: Double = 1000.0,
    val leftG: Double = 0.0,
    val emptyWeightG: Double = 0.0,
    val price: Double = 0.0,
    val costPerKg: Double? = null,
    val currency: String = "",
    val notes: String = "",
    val createdAt: String = "",
    val finishedAt: String? = null,
    val machineId: Int? = null,
    val machineName: String? = null,
    /** The AMS slot it's loaded in, or null for the printer's own holder. */
    val slot: Int? = null,
    val prints: Int = 0,
    val spent: Double = 0.0,
    /** The owner's own name for the spool. */
    val nickname: String = "",
) {
    /** The nickname, else "Bambu Lab Basic Blue", or the material when it has no name. */
    val title get() = nickname.ifEmpty { listOf(brand, name.ifEmpty { material }).filter { it.isNotEmpty() }.joinToString(" ") }
}

/** "Slot 2" in the first AMS, "AMS 2 · Slot 1" in others. */
fun amsSlotLabel(slot: Int) = if (slot < 4) "Slot ${slot % 4 + 1}" else "AMS ${slot / 4 + 1} · Slot ${slot % 4 + 1}"

/** One AMS slot: what the printer reports in it and the spool from the library loaded there. */
@Serializable
data class AmsBay(
    val slot: Int,
    val type: String = "",
    val color: String = "",
    val remaining: Int? = null,
    val active: Boolean = false,
    val spool: Spool? = null,
    val warning: String = "",
)

@Serializable
data class PrintJob(
    val id: Int,
    val machineId: Int = 0,
    val machineName: String = "",
    val modelId: Int? = null,
    val modelName: String = "",
    val fileId: Int? = null,
    val fileName: String = "",
    val plate: Int = 1,
    val user: String? = null,
    val external: Boolean? = null,
    /** queued | uploading | printing | paused | finished | failed | cancelled */
    val state: String = "queued",
    val progress: Double = 0.0,
    val layer: Int? = null,
    val totalLayers: Int? = null,
    val remainingS: Int? = null,
    val estimateS: Int? = null,
    val filamentG: Double? = null,
    val cost: Double? = null,
    val currency: String? = null,
    val warning: String? = null,
    val error: String = "",
    val errorUrl: String? = null,
    val createdAt: String = "",
    val startedAt: String? = null,
    val finishedAt: String? = null,
) {
    val isActive get() = state in setOf("uploading", "printing", "paused")
}

/** A waiting print that needs more filament than the loaded spool has left. */
@Serializable
data class ShortPrint(
    val jobId: Int,
    val name: String = "",
    val needsG: Double = 0.0,
    val leftG: Double = 0.0,
    /** The AMS slot of the spool that's short, or null for the printer's own holder. */
    val slot: Int? = null,
    val spool: String? = null,
)

/** A printer 3DVault can send jobs to. */
@Serializable
data class Machine(
    val id: Int,
    val name: String,
    val kind: String = "",
    val enabled: Boolean = true,
    val needsClear: Boolean = false,
    val hasCamera: Boolean = false,
    val cameras: List<MachineCamera>? = null,
    val status: PrinterStatus = PrinterStatus(),
    val activeJob: PrintJob? = null,
    val queued: Int = 0,
    val queueS: Int? = null,
    val queueUnknown: Int? = null,
    val spool: Spool? = null,
    /** AMS slots with the spool loaded in each. */
    val amsSlots: List<AmsBay>? = null,
    val currency: String? = null,
    val queueG: Double? = null,
    val queueCost: Double? = null,
    val queueWarnings: Int? = null,
    /** The next print, when the loaded spool hasn't enough filament for it. Only set between prints. */
    val nextShort: ShortPrint? = null,
    val switches: List<HomeSwitch>? = null,
    val powerOffAfter: Boolean? = null,
    val swapPending: Boolean? = null,
    /** Night mode is slowing the print down now, until nightEnd ("HH:MM"). */
    val nightNow: Boolean? = null,
    val nightEnd: String? = null,
    /** Night mode settings: prints run at the slowest speed between nightStart and nightEnd. */
    val nightMode: Boolean? = null,
    val nightStart: String? = null,
    val plateCycler: Boolean? = null,
    val cyclerLeft: Int? = null,
) {
    val hasPowerSwitch get() = switches.orEmpty().any { it.role == "power" }
}

// Printing API

suspend fun ApiClient.machines(): List<Machine> = get("machines")

/** pause | resume | cancel */
suspend fun ApiClient.control(machine: Int, action: String) {
    send("machines/$machine/$action", "POST")
}

suspend fun ApiClient.bedCleared(machine: Int): Machine = call("machines/$machine/bed-cleared", "POST")

/** Bambu Lab print speed levels, by number. */
val PRINT_SPEEDS = listOf(1 to "Silent", 2 to "Standard", 3 to "Sport", 4 to "Ludicrous")

/** Night mode hours, in this phone's time zone. */
suspend fun ApiClient.setNightMode(machine: Int, on: Boolean, start: String, end: String) {
    send("machines/$machine/night-mode", "PUT", json = buildJsonObject {
        put("night_mode", on)
        put("night_start", start)
        put("night_end", end)
        put("night_tz", java.util.TimeZone.getDefault().id)
    })
}

suspend fun ApiClient.setSpeed(machine: Int, level: Int) {
    send("machines/$machine/speed", "PUT", json = buildJsonObject { put("level", level) })
}

suspend fun ApiClient.setLight(machine: Int, on: Boolean) {
    send("machines/$machine/light", "PUT", json = buildJsonObject { put("on", on) })
}

suspend fun ApiClient.setPowerOffAfter(machine: Int, on: Boolean) {
    send("machines/$machine/power-off-after", "PUT", json = buildJsonObject { put("on", on) })
}

/** A power switch answers 409 while the printer is printing, unless forced. */
suspend fun ApiClient.setSwitch(id: Int, on: Boolean, force: Boolean = false) {
    send("switches/$id/state", "PUT", json = buildJsonObject {
        put("on", on)
        put("force", force)
    })
}

suspend fun ApiClient.printJob(id: Int): PrintJob = get("jobs/$id")

/** `mine` limits the list to this person's prints; with `external`, prints started outside 3DVault too. */
suspend fun ApiClient.printJobs(
    machineId: Int? = null,
    modelId: Int? = null,
    active: Boolean = false,
    mine: Boolean = false,
    external: Boolean = false,
): List<PrintJob> =
    get("jobs", buildList {
        if (mine) add("mine" to "true")
        if (external) add("external" to "true")
        machineId?.let { add("machine_id" to it.toString()) }
        modelId?.let { add("model_id" to it.toString()) }
        if (active) add("active" to "true")
    })

suspend fun ApiClient.cancelJob(id: Int): PrintJob = call("jobs/$id/cancel", "POST")
suspend fun ApiClient.retryJob(id: Int): PrintJob = call("jobs/$id/retry", "POST")

/** Sets the order of a printer's waiting jobs. Every waiting job must be listed once. */
suspend fun ApiClient.reorderQueue(machine: Int, jobIds: List<Int>) {
    send("machines/$machine/queue", "PUT", json = buildJsonObject { put("job_ids", JsonArray(jobIds.map { JsonPrimitive(it) })) })
}

suspend fun ApiClient.spools(finished: Boolean = false): List<Spool> = get("spools", if (finished) listOf("finished" to "true") else emptyList())

/** Load a spool on the printer's own holder (slot null) or in an AMS slot, or unload it (spool null). */
suspend fun ApiClient.loadSpool(machine: Int, spool: Int?, slot: Int? = null): Machine =
    if (spool != null) {
        call("machines/$machine/spool", "PUT", buildJsonObject {
            put("spool_id", spool)
            if (slot != null) put("slot", slot)
        })
    } else {
        VaultJson.decodeFromString<Machine>(send("machines/$machine/spool", "DELETE", query = listOfNotNull(slot?.let { "slot" to it.toString() })))
    }

/** Change the name a print is shown under. */
suspend fun ApiClient.renameJob(id: Int, name: String): PrintJob = call("jobs/$id/name", "PUT", buildJsonObject { put("name", name) })

fun ApiClient.cameraUrl(machine: Int) = url("machines/$machine/camera").toString()
fun ApiClient.cameraFrameUrl(camera: Int) = url("cameras/$camera/frame").toString()

fun formatDuration(seconds: Int?): String? {
    if (seconds == null) return null
    val h = seconds / 3600
    val m = seconds % 3600 / 60
    return if (h > 0) "${h}h %02dm".format(m) else "${m}m"
}

/** When a print should finish: "17:42" today, "07:10 tomorrow", or "07:10 Wed" further out. */
fun formatFinishTime(secondsFromNow: Int): String {
    val end = ZonedDateTime.now().plus(Duration.ofSeconds(secondsFromNow.toLong()))
    val time = end.format(DateTimeFormatter.ofLocalizedTime(FormatStyle.SHORT))
    val today = LocalDate.now()
    return when (end.toLocalDate()) {
        today -> time
        today.plusDays(1) -> "$time tomorrow"
        else -> "$time ${end.dayOfWeek.getDisplayName(TextStyle.SHORT, Locale.getDefault())}"
    }
}

fun formatMoney(value: Double?, currency: String?): String? {
    if (value == null) return null
    return runCatching {
        java.text.NumberFormat.getCurrencyInstance().apply { this.currency = java.util.Currency.getInstance(currency ?: "GBP") }.format(value)
    }.getOrElse { "%.2f".format(value) }
}
