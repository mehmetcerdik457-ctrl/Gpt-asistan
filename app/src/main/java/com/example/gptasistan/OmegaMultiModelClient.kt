package com.example.gptasistan

import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL

/** On-device transport is limited to the loopback model; cloud uses the signed Owner Gateway. */
object OmegaMultiModelClient {
    fun isLoopbackEndpoint(endpoint: String): Boolean = try {
        val uri = URI(endpoint)
        uri.scheme in setOf("http", "https") && uri.host?.lowercase(java.util.Locale.ROOT) in setOf("127.0.0.1", "localhost") &&
            uri.rawUserInfo == null && uri.rawQuery == null && uri.rawFragment == null &&
            (uri.port == -1 || uri.port in 1..65535) && uri.rawPath == "/v1/chat/completions"
    } catch (_: java.net.URISyntaxException) { false }

    fun chat(provider: OmegaModelProvider, apiKey: String?, prompt: String, systemPrompt: String, customEndpoint: String? = null): String {
        require(provider.kind == OmegaProviderKind.LOCAL_OPENAI_COMPATIBLE &&
                !provider.requiresSecret && apiKey == null) { "CLOUD_PROVIDER_REQUIRES_OWNER_GATEWAY" }
        require(prompt.isNotBlank() && prompt.length <= 16000)
        val endpoint = customEndpoint?.trim()?.takeIf { it.isNotBlank() } ?: provider.endpoint
        require(isLoopbackEndpoint(endpoint)) { "LOCAL_ENDPOINT_MUST_BE_LOOPBACK" }
        return openAiCompatible(provider, prompt, systemPrompt, endpoint)
    }

    private fun openAiCompatible(p: OmegaModelProvider, prompt: String, system: String, endpoint: String): String {
        val payload = JSONObject().put("model", p.modelId).put("messages", JSONArray()
            .put(JSONObject().put("role", "system").put("content", system))
            .put(JSONObject().put("role", "user").put("content", prompt)))
        return request(endpoint, payload)
            .let { json ->
                json.optJSONArray("choices")?.optJSONObject(0)?.optJSONObject("message")
                    ?.optString("content")?.trim()?.takeIf { it.isNotBlank() }
                    ?: throw IOException("PROVIDER_EMPTY_RESPONSE")
            }
    }

    private fun request(endpoint: String, payload: JSONObject): JSONObject {
        val connection = (URL(endpoint).openConnection() as HttpURLConnection).apply {
            instanceFollowRedirects = false
            requestMethod = "POST"
            connectTimeout = 15000
            readTimeout = 60000
            doOutput = true
            setRequestProperty("Content-Type", "application/json; charset=utf-8")
            setRequestProperty("Accept", "application/json")
        }
        try {
            connection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
            val status = connection.responseCode
            val stream = if (status in 200..299) connection.inputStream else connection.errorStream
            val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (status !in 200..299) throw IOException("PROVIDER_HTTP_$status")
            return try { JSONObject(body) } catch (_: Exception) { throw IOException("PROVIDER_INVALID_RESPONSE") }
        } finally {
            connection.disconnect()
        }
    }
}
