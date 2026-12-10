package com.example.gptasistan

import org.json.JSONObject

/** Source acquisition/task receipts. Server strings never become commands, paths or links. */
object OwnerSourceTasks {
    val COMMANDS = setOf("APK bileşenlerini incele", "SHA-256 hesapla", "Eşleşen satırları bul")
    internal fun validSha(value: String) = value.matches(Regex("[a-f0-9]{64}"))
    internal fun validId(value: String) = value.matches(Regex("[A-Za-z0-9_-]{1,80}"))
    private fun validCapability(value: String) = value.matches(Regex("[a-z0-9_.-]{1,100}"))

    data class Acquisition(val sourceId: String, val sha256: String, val status: String,
                           val capabilityId: String?, val reason: String?) {
        fun report(): String = "Kaynak: $sourceId\nSHA-256: $sha256\nDurum: $status\n" +
            (capabilityId?.let { "Test edilen yetenek: $it\n" } ?: "") +
            (reason?.let { "Açıklama: $it" } ?: "")
    }
    data class Task(val taskId: String, val requestId: String, val command: String, val sourceId: String,
                    val state: String, val capabilityId: String?, val sourceSha256: String?,
                    val output: JSONObject?, val error: String?, val verified: Boolean) {
        fun report(): String = buildString {
            append("İş: $taskId\n$command\nKaynak: $sourceId\nDurum: $state\n")
            append("Sonuç doğrulandı: ").append(if (verified) "Evet" else "Hayır").append('\n')
            sourceSha256?.let { append("SHA-256: $it\n") }
            error?.let { append("Hata: $it\n") }
            output?.let { append(it.toString(2)) }
        }
    }

    internal fun parseAcquisition(json: JSONObject, sourceId: String, expectedSha: String): Acquisition {
        require(OwnerSourceInspection.validSourceId(sourceId) && validSha(expectedSha))
        require(json.get("contract") == OmegaEnvelope.CONTRACT)
        require(json.get("source_id") == sourceId && json.get("sha256") == expectedSha)
        val status = text(json, "status", 20)
        require(status in setOf("ANALYZED", "TESTED", "BLOCKED"))
        val capability = nullableText(json, "capability_id", 100)
        require(capability == null || validCapability(capability))
        val reason = nullableText(json, "reason", 160)
        require(status != "TESTED" || capability != null)
        require(status == "TESTED" || capability == null)
        return Acquisition(sourceId, expectedSha, status, capability, reason)
    }

    internal fun parseTaskResponse(json: JSONObject, requestId: String, command: String, sourceId: String,
                                   expectedSha256: String? = null): Task {
        require(json.get("contract") == OmegaEnvelope.CONTRACT)
        val task = parseTask(json.getJSONObject("task"))
        require(task.requestId == requestId && task.command == command && task.sourceId == sourceId)
        if (expectedSha256 != null && task.verified) {
            require(validSha(expectedSha256) && task.sourceSha256 == expectedSha256)
        }
        return task
    }

    internal fun parseTaskList(json: JSONObject): List<Task> {
        require(json.get("contract") == OmegaEnvelope.CONTRACT)
        val rows = json.getJSONArray("tasks")
        require(rows.length() <= 100)
        val tasks = (0 until rows.length()).map { parseTask(rows.getJSONObject(it)) }
        require(tasks.map { it.taskId }.distinct().size == tasks.size)
        return tasks
    }

    private fun parseTask(row: JSONObject): Task {
        val task = text(row, "task_id", 80)
        val request = text(row, "request_id", 80)
        require(validId(task) && validId(request))
        val command = text(row, "command", 2000)
        val source = text(row, "source_id", 512)
        require(OwnerSourceInspection.validSourceId(source))
        val state = text(row, "state", 20)
        require(state in setOf("COMPLETED", "FAILED", "BLOCKED", "RUNNING", "CANCELLED"))
        val capability = nullableText(row, "capability_id", 100)
        require(capability == null || validCapability(capability))
        val sha = nullableText(row, "source_sha256", 64)
        require(sha == null || validSha(sha))
        val error = nullableText(row, "error", 160)
        val verified = row.get("verified")
        require(verified is Boolean)
        val output = row.get("output")
        require(output === JSONObject.NULL || output is JSONObject)
        // Success requires a complete, verified receipt; start/accept is never completion.
        require(!verified || (state == "COMPLETED" && capability != null && sha != null &&
            output is JSONObject && error == null))
        require(state != "COMPLETED" || verified)
        require(state == "COMPLETED" || output === JSONObject.NULL)
        if (verified) validateOutput(capability!!, source, sha!!, output as JSONObject)
        return Task(task, request, command, source, state, capability, sha,
            if (output is JSONObject) output else null, error, verified)
    }

    private fun validateOutput(capability: String, source: String, sourceSha: String, output: JSONObject) {
        when (capability) {
            "source.sha256.v1" -> {
                require(output.get("sha256") == sourceSha)
                val bytes = output.get("size_bytes")
                require((bytes is Int || bytes is Long) && (bytes as Number).toLong() in 0..134217728L)
            }
            "source.apk_structure.v1" -> {
                val evidence = JSONObject().put("source_id", source).put("sha256", sourceSha)
                    .put("size_bytes", 0).put("format_hint", "android_apk").put("status", "ANALYZED_STATIC")
                    .put("read_only", true).put("capability_status", "UNTESTED")
                    .put("integration_status", "NOT_CONNECTED").put("apk_structure", output)
                OwnerSourceInspection.parseEvidence(JSONObject().put("contract", OmegaEnvelope.CONTRACT)
                    .put("source", evidence), source)
            }
            else -> {
                require(output.get("id") == capability && output.get("input_sha256") == sourceSha)
                val recipeSha = output.get("source_sha256")
                require(recipeSha is String && validSha(recipeSha))
                require(output.get("external_actions") == 0 && output.get("provider_calls") == 0)
                require(output.get("truncated") is Boolean)
                val lines = output.getJSONArray("lines")
                require(lines.length() <= 20)
                var chars = 0
                for (index in 0 until lines.length()) {
                    val line = lines.get(index)
                    require(line is String)
                    chars += line.length
                    require(chars <= 4096)
                }
            }
        }
    }

    private fun text(json: JSONObject, key: String, limit: Int): String {
        val value = json.get(key)
        require(value is String && value.isNotBlank() && value.length <= limit &&
            value.none { it.isISOControl() })
        return value
    }
    private fun nullableText(json: JSONObject, key: String, limit: Int): String? {
        require(json.has(key))
        return if (json.get(key) === JSONObject.NULL) null else text(json, key, limit)
    }
}
