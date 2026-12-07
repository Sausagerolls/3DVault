package com.vault3d.app.api

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import java.io.IOException

class ApiException(val status: Int, message: String) : IOException(message) {
    val isUnauthorised get() = status == 401
}

/** Filters for `GET /models`. Names match the server's query parameters. */
data class ModelQuery(
    val q: String = "",
    val categoryId: Int? = null,
    val tags: List<String> = emptyList(),
    val statuses: List<String> = emptyList(),
    val favourite: Boolean = false,
    val flagged: Boolean = false,
    val untriaged: Boolean? = null,
    val trashed: Boolean = false,
    /** Print Uploads rather than the library. */
    val uploads: Boolean = false,
    val printerId: Int? = null,
    val collectionId: Int? = null,
    val exts: List<String> = emptyList(),
    val minRating: Int? = null,
    val sort: String = "new",
) {
    fun params(): List<Pair<String, String>> = buildList {
        if (q.isNotBlank()) add("q" to q)
        categoryId?.let { add("category_id" to it.toString()) }
        tags.forEach { add("tags" to it) }
        statuses.forEach { add("status" to it) }
        exts.forEach { add("ext" to it) }
        if (favourite) add("favourite" to "true")
        if (flagged) add("flagged" to "true")
        untriaged?.let { add("untriaged" to it.toString()) }
        if (trashed) add("trashed" to "true")
        if (uploads) add("uploads" to "true")
        printerId?.let { add("printer_id" to it.toString()) }
        collectionId?.let { add("collection_id" to it.toString()) }
        minRating?.let { add("min_rating" to it.toString()) }
        if (sort != "new") add("sort" to sort)
    }

    /** The filters as a smart collection query, in the same shape as the URL parameters. */
    fun smartQuery(): JsonObject {
        val out = linkedMapOf<String, JsonElement>()
        for ((k, v) in params()) {
            if (k in setOf("tags", "status", "ext")) {
                val prev = (out[k] as? JsonArray)?.toList() ?: emptyList()
                out[k] = JsonArray(prev + JsonPrimitive(v))
            } else {
                out[k] = JsonPrimitive(v)
            }
        }
        return JsonObject(out)
    }

    companion object {
        /** A smart collection's saved query, back as filters. */
        fun fromSmart(query: JsonObject?): ModelQuery {
            if (query == null) return ModelQuery()
            fun s(k: String) = (query[k] as? JsonPrimitive)?.content
            fun list(k: String) = (query[k] as? JsonArray)?.map { it.jsonPrimitive.content } ?: s(k)?.let { listOf(it) } ?: emptyList()
            return ModelQuery(
                q = s("q") ?: "",
                categoryId = s("category_id")?.toIntOrNull(),
                tags = list("tags"),
                statuses = list("status"),
                exts = list("ext"),
                favourite = s("favourite") == "true",
                flagged = s("flagged") == "true",
                untriaged = s("untriaged")?.toBooleanStrictOrNull(),
                printerId = s("printer_id")?.toIntOrNull(),
                minRating = s("min_rating")?.toIntOrNull(),
                sort = s("sort") ?: "new",
            )
        }
    }
}

/**
 * The 3DVault REST API, the Android counterpart of VaultKit's APIClient. Every call sends the
 * device token; `http` also adds it to image requests (see Vault).
 */
class ApiClient(val baseUrl: HttpUrl, private val token: String, private val http: OkHttpClient) {

    companion object {
        private val JSON = "application/json".toMediaType()

        /** Accepts "192.168.1.20:8000", "nas.local" or a full URL, and returns it with a trailing slash. */
        fun normalise(input: String): HttpUrl? {
            var s = input.trim()
            if (s.isEmpty()) return null
            if (!s.contains("://")) s = "http://$s"
            if (!s.endsWith("/")) s += "/"
            return s.toHttpUrlOrNull()
        }

        suspend fun status(http: OkHttpClient, server: HttpUrl): AuthStatus = withContext(Dispatchers.IO) {
            val req = Request.Builder().url(server.newBuilder().addPathSegments("api/v1/auth/status").build()).build()
            http.newCall(req).execute().use { r -> VaultJson.decodeFromString(AuthStatus.serializer(), check(r)) }
        }

        /** Signs in and returns a long-lived device token. */
        suspend fun login(http: OkHttpClient, server: HttpUrl, username: String, password: String, deviceName: String): LoginResult =
            withContext(Dispatchers.IO) {
                val body = buildJsonObject {
                    put("username", username)
                    put("password", password)
                    put("device_name", deviceName)
                }.toString().toRequestBody(JSON)
                val req = Request.Builder().url(server.newBuilder().addPathSegments("api/v1/auth/login").build()).post(body).build()
                http.newCall(req).execute().use { r -> VaultJson.decodeFromString(LoginResult.serializer(), check(r)) }
            }

        internal fun check(r: Response): String {
            val text = r.body.string()
            if (!r.isSuccessful) {
                val detail = runCatching {
                    when (val d = VaultJson.parseToJsonElement(text).let { (it as JsonObject)["detail"] }) {
                        is JsonPrimitive -> d.content
                        is JsonArray -> d.joinToString("; ") { e -> ((e as? JsonObject)?.get("msg") as? JsonPrimitive)?.content ?: e.toString() }
                        else -> null
                    }
                }.getOrNull()
                throw ApiException(r.code, detail ?: if (r.code == 401) "Signed out" else "Server error (${r.code})")
            }
            return text
        }
    }

    fun url(path: String, query: List<Pair<String, String>> = emptyList()): HttpUrl =
        baseUrl.newBuilder().addPathSegments("api/v1/$path").apply {
            query.forEach { (k, v) -> addQueryParameter(k, v) }
        }.build()

    suspend fun send(path: String, method: String = "GET", query: List<Pair<String, String>> = emptyList(), json: JsonElement? = null): String =
        withContext(Dispatchers.IO) {
            val body = when {
                json != null -> json.toString().toRequestBody(JSON)
                method in setOf("POST", "PUT", "PATCH") -> ByteArray(0).toRequestBody(null)
                else -> null
            }
            val req = Request.Builder().url(url(path, query)).method(method, body).header("Authorization", "Bearer $token").build()
            http.newCall(req).execute().use { check(it) }
        }

    suspend inline fun <reified T> get(path: String, query: List<Pair<String, String>> = emptyList()): T =
        VaultJson.decodeFromString(send(path, query = query))

    suspend inline fun <reified T> call(path: String, method: String, json: JsonElement? = null): T =
        VaultJson.decodeFromString(send(path, method, json = json))

    // Auth

    suspend fun me(): VaultUser = get("auth/me")
    suspend fun logout() {
        runCatching { send("auth/logout", "POST") }
    }

    // Models

    suspend fun models(query: ModelQuery, page: Int = 1, pageSize: Int = 60): Page<ModelSummary> =
        get("models", query.params() + listOf("page" to page.toString(), "page_size" to pageSize.toString()))

    suspend fun model(id: Int): ModelDetail = get("models/$id")

    suspend fun patchModel(id: Int, body: JsonObject): ModelDetail = call("models/$id", "PATCH", body)

    suspend fun setMyState(id: Int, favourite: Boolean? = null, rating: Int? = null, status: String? = null): MyState =
        call("models/$id/me", "PUT", buildJsonObject {
            favourite?.let { put("favourite", it) }
            rating?.let { put("rating", it) }
            status?.let { put("status", it) }
        })

    suspend fun bulk(ids: List<Int>, body: JsonObject): BulkResult =
        call("models/bulk", "POST", JsonObject(body + ("ids" to JsonArray(ids.map { JsonPrimitive(it) }))))

    suspend fun deleteModel(id: Int) {
        send("models/$id", "DELETE")
    }

    suspend fun restoreModel(id: Int) {
        send("models/$id/restore", "POST")
    }

    // Taxonomy

    suspend fun categories(): List<Category> = get("categories")
    suspend fun tags(): List<Tag> = get("tags")
    suspend fun collections(): List<VaultCollection> = get("collections")
    suspend fun stats(): Stats = get("stats")

    suspend fun createCollection(name: String, smartQuery: JsonObject? = null, shared: Boolean = true): VaultCollection =
        call("collections", "POST", buildJsonObject {
            put("name", name)
            put("kind", if (smartQuery == null) "manual" else "smart")
            put("query", smartQuery ?: JsonObject(emptyMap()))
            put("shared", shared)
        })

    suspend fun createCategory(name: String, parentId: Int?): Category =
        call("categories", "POST", buildJsonObject {
            put("name", name)
            put("parent_id", parentId?.let { JsonPrimitive(it) } ?: JsonNull)
        })

    // Files

    fun thumbUrl(fileId: Int) = url("files/$fileId/thumb", listOf("v" to fileId.toString())).toString()
    fun fileDownloadUrl(fileId: Int) = url("files/$fileId/download").toString()
    fun modelZipUrl(modelId: Int) = url("models/$modelId/download").toString()
    val authHeader get() = "Bearer $token"
}

/** Collections ids in a JSON array, for bulk "add to collection" bodies. */
fun ids(values: List<Int>) = JsonArray(values.map { JsonPrimitive(it) })

internal fun JsonElement.stringList() = runCatching { jsonArray.map { it.jsonPrimitive.content } }.getOrDefault(emptyList())
