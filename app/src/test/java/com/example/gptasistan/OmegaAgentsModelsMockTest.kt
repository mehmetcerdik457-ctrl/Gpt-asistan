package com.example.gptasistan
import org.junit.Assert.*
import org.junit.Test

class OmegaAgentsModelsMockTest {
    @Test fun twelveAgentProfilesAreRecoveredAndRoutable() {
        assertEquals(12, OmegaAgentProfiles.all.size)
        assertEquals(12, OmegaAgentProfiles.all.map { it.id }.toSet().size)
        OmegaAgentProfiles.all.forEach { p ->
            assertTrue(p.instruction.length > 50)
            val r = OmegaAgentHub.route("merhaba", "agent:" + p.id)
            assertEquals(p.title, r.displayName)
            assertTrue(r.systemPrompt.contains(p.instruction.take(40)))
            assertTrue(r.systemPrompt.contains("Model önerir"))
        }
    }
    @Test fun onlyLocalProviderReturnsAnswerFromMockServer() {
        val server = java.net.ServerSocket(0, 50, java.net.InetAddress.getByName("127.0.0.1"))
        val seen = java.util.Collections.synchronizedList(mutableListOf<String>())
        val t = Thread {
            while (!server.isClosed) {
                try {
                    val c = server.accept()
                    val ins = c.getInputStream()
                    val buf = StringBuilder(); var len = 0
                    // oku: başlıklar
                    val bytes = java.io.ByteArrayOutputStream()
                    var last4 = 0
                    while (true) { val b = ins.read(); if (b < 0) break; bytes.write(b); buf.append(b.toChar())
                        if (buf.endsWith("\r\n\r\n")) break }
                    val head = buf.toString()
                    Regex("(?i)content-length: (\\d+)").find(head)?.let { len = it.groupValues[1].toInt() }
                    var read = 0; while (read < len) { val b = ins.read(); if (b < 0) break; read++ }
                    val path = head.lineSequence().first().split(" ")[1]
                    val hdr = head.lineSequence().firstOrNull { it.startsWith("Authorization", true) || it.startsWith("x-api-key", true) || it.startsWith("x-goog-api-key", true) } ?: ""
                    seen += "$path|$hdr"
                    val body = when {
                        path.contains("generateContent") -> """{"candidates":[{"content":{"parts":[{"text":"MOCK_OK"}]}}]}"""
                        path.contains("messages") -> """{"content":[{"type":"text","text":"MOCK_OK"}]}"""
                        else -> """{"choices":[{"message":{"content":"MOCK_OK"}}]}"""
                    }
                    val resp = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: ${body.toByteArray().size}\r\nConnection: close\r\n\r\n$body"
                    c.getOutputStream().write(resp.toByteArray()); c.getOutputStream().flush(); c.close()
                } catch (_: Exception) { }
            }
        }
        t.isDaemon = true; t.start()
        try {
            val base = "http://127.0.0.1:" + server.localPort
            assertEquals(8, OmegaModelCatalog.providers.size)
            val ep = "$base/v1/chat/completions"
            OmegaModelCatalog.providers.filter { it.requiresSecret }.forEach { p ->
                try {
                    OmegaMultiModelClient.chat(p.copy(endpoint = ep), "synthetic", "selam", "sys", ep)
                    fail("Cloud provider must require the signed gateway")
                } catch (e: IllegalArgumentException) {
                    assertEquals("CLOUD_PROVIDER_REQUIRES_OWNER_GATEWAY", e.message)
                }
            }
            val local = OmegaModelCatalog.providers.single { it.kind == OmegaProviderKind.LOCAL_OPENAI_COMPATIBLE }
            assertEquals("MOCK_OK", OmegaMultiModelClient.chat(local, null, "selam", "sys", ep))
            assertEquals(listOf("/v1/chat/completions|"), seen.toList())
        } finally { server.close() }
    }
    @Test fun rejectsRemotePrefixConfusionAndCredentials() {
        listOf("http://127.0.0.1.attacker.invalid/v1/chat/completions",
               "http://localhost@attacker.invalid/v1/chat/completions",
               "http://user@localhost/v1/chat/completions",
               "https://example.org/v1/chat/completions",
               "http://localhost/v1/chat/completions?secret=1").forEach {
            assertFalse(OmegaMultiModelClient.isLoopbackEndpoint(it))
        }
        assertTrue(OmegaMultiModelClient.isLoopbackEndpoint("http://localhost:11434/v1/chat/completions"))
    }
}
