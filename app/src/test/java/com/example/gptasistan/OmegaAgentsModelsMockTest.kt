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
    @Test fun everyDirectProviderIsDeniedBeforeNetwork() {
        OmegaModelCatalog.providers.forEach { p ->
            try {
                OmegaMultiModelClient.chat(p, "TEST_KEY", "selam", "sys", "http://127.0.0.1:1")
                fail("Direct provider transport must be disabled")
            } catch (e: java.io.IOException) {
                assertEquals("PROVIDER_CREDENTIAL_SERVER_ONLY", e.message)
            }
        }
        try {
            OmegaOpenAiClient.chat("TEST_KEY", "selam")
            fail("Direct OpenAI transport must be disabled")
        } catch (e: java.io.IOException) {
            assertEquals("PROVIDER_CREDENTIAL_SERVER_ONLY", e.message)
        }
    }
}
