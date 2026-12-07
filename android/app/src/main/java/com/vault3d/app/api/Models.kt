package com.vault3d.app.api

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNamingStrategy
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlin.math.roundToInt

/** The server sends snake_case names; Kotlin properties are camelCase. Map keys are left alone. */
@OptIn(ExperimentalSerializationApi::class)
val VaultJson = Json {
    ignoreUnknownKeys = true
    namingStrategy = JsonNamingStrategy.SnakeCase
    explicitNulls = false
    coerceInputValues = true
}

@Serializable
data class VaultUser(val id: Int, val username: String, val displayName: String, val role: String) {
    val isAdmin get() = role == "admin"
}

@Serializable
data class LoginResult(val user: VaultUser, val token: String)

@Serializable
data class AuthStatus(val needsSetup: Boolean = false, val version: String? = null, val serverId: String? = null)

enum class PrintStatus(val key: String, val label: String) {
    ToPrint("to_print", "To print"),
    Printed("printed", "Printed"),
    Failed("failed", "Failed"),
    NeedsRemix("needs_remix", "Needs remix");

    companion object {
        fun of(key: String?) = entries.firstOrNull { it.key == key }
    }
}

enum class FlagKind(val key: String, val label: String) {
    BrokenMesh("broken_mesh", "Broken mesh"),
    MissingParts("missing_parts", "Missing parts"),
    BadScale("bad_scale", "Bad scale"),
    Other("other", "Other problem");

    companion object {
        fun of(key: String?) = entries.firstOrNull { it.key == key } ?: Other
    }
}

@Serializable
data class MyState(val favourite: Boolean = false, val rating: Int? = null, val status: String? = null)

@Serializable
data class ModelSummary(
    val id: Int,
    val slug: String = "",
    val name: String,
    val categoryId: Int? = null,
    val tags: List<String> = emptyList(),
    val coverFileId: Int? = null,
    val coverHasPreview: Boolean = false,
    val previewFileId: Int? = null,
    val untriaged: Boolean = false,
    val printUpload: Boolean? = null,
    val sizeX: Double? = null,
    val sizeY: Double? = null,
    val sizeZ: Double? = null,
    val partCount: Int = 0,
    val triCount: Int = 0,
    val flagCount: Int = 0,
    val createdAt: String = "",
    val updatedAt: String = "",
    val deletedAt: String? = null,
    val me: MyState = MyState(),
    val processing: Boolean = false,
) {
    val dimensions get() = formatDims(sizeX, sizeY, sizeZ)
}

@Serializable
data class VaultFile(
    val id: Int,
    val relPath: String,
    val kind: String = "other",
    val ext: String = "",
    val size: Long = 0,
    val sha256: String = "",
    val sizeX: Double? = null,
    val sizeY: Double? = null,
    val sizeZ: Double? = null,
    val triCount: Int? = null,
    val meta: Map<String, JsonElement> = emptyMap(),
    val hasThumb: Boolean = false,
    val hasPreview: Boolean = false,
    val status: String = "ready",
    val error: String = "",
    val createdAt: String = "",
) {
    val name get() = relPath.substringAfterLast('/')
    val isMesh get() = kind == "mesh" || kind == "cad"
    val isImage get() = kind == "image" || kind == "photo"
    /** Files a slicer can open directly. */
    val isSliceable get() = ext in setOf("stl", "3mf", "obj", "step", "stp", "ply", "gcode", "bgcode")
    val isSlicerProject get() = (meta["slicer_project"] as? JsonPrimitive)?.booleanOrNull == true
}

@Serializable
data class Flag(val id: Int, val kind: String, val note: String = "", val userId: Int? = null, val resolved: Boolean = false, val createdAt: String = "")

@Serializable
data class ModelDetail(
    val id: Int,
    val slug: String = "",
    val name: String,
    val categoryId: Int? = null,
    val tags: List<String> = emptyList(),
    val coverFileId: Int? = null,
    val previewFileId: Int? = null,
    val untriaged: Boolean = false,
    val printUpload: Boolean? = null,
    val sizeX: Double? = null,
    val sizeY: Double? = null,
    val sizeZ: Double? = null,
    val partCount: Int = 0,
    val triCount: Int = 0,
    val createdAt: String = "",
    val updatedAt: String = "",
    val deletedAt: String? = null,
    val me: MyState = MyState(),
    val description: String = "",
    val sourceUrl: String = "",
    val author: String = "",
    val license: String = "",
    val printNotes: String = "",
    val printerIds: List<Int> = emptyList(),
    val uploader: VaultUser? = null,
    val categoryPath: List<String> = emptyList(),
    val files: List<VaultFile> = emptyList(),
    val flags: List<Flag> = emptyList(),
    val collectionIds: List<Int> = emptyList(),
) {
    val dimensions get() = formatDims(sizeX, sizeY, sizeZ)

    /** Files to hand to a slicer: a slicer project if there is one, otherwise every mesh. */
    val printableFiles: List<VaultFile>
        get() {
            val sliceable = files.filter { it.isSliceable }
            sliceable.firstOrNull { it.isSlicerProject }?.let { return listOf(it) }
            val meshes = sliceable.filter { it.isMesh }
            return meshes.ifEmpty { sliceable.take(1) }
        }
}

@Serializable
data class Page<T>(val items: List<T>, val total: Int, val page: Int = 1, val pageSize: Int = 100)

@Serializable
data class Category(val id: Int, val name: String, val parentId: Int? = null, val count: Int = 0)

@Serializable
data class Tag(val id: Int, val name: String, val count: Int? = null)

@Serializable
data class VaultCollection(
    val id: Int,
    val name: String,
    val kind: String = "manual",
    val shared: Boolean = true,
    val ownerId: Int = 0,
    val count: Int? = null,
    val query: JsonObject? = null,
) {
    val isSmart get() = kind == "smart"
}

@Serializable
data class Stats(val models: Int = 0, val untriaged: Int = 0, val trash: Int = 0, val uploads: Int? = null)

@Serializable
data class BulkResult(val updated: Int = 0, val skipped: Int = 0, val uploads: Int? = null)

fun formatDims(x: Double?, y: Double?, z: Double?): String? {
    if (x == null || y == null || z == null) return null
    return "${x.roundToInt()} × ${y.roundToInt()} × ${z.roundToInt()} mm"
}

fun formatBytes(n: Long): String {
    if (n < 1000) return "$n B"
    val units = listOf("KB", "MB", "GB", "TB")
    var v = n / 1000.0
    var i = 0
    while (v >= 1000 && i < units.lastIndex) {
        v /= 1000
        i++
    }
    return if (v >= 100) "${v.roundToInt()} ${units[i]}" else "%.1f %s".format(v, units[i])
}
