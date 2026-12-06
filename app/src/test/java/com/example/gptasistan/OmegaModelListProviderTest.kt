package com.example.gptasistan
import org.junit.Assert.*
import org.junit.Test

class OmegaModelListProviderTest {
    @Test fun deviceStoredOpenAiKeyCannotMarkProviderReady() {
        val rows = OmegaModelListProvider.list({ it.id == "openai" || it.id == "gemini" }, { false }, { null })
        assertEquals(OmegaModelReadiness.NEEDS_GATEWAY, rows.first { it.provider.id == "openai" }.readiness)
        assertEquals(OmegaModelReadiness.READY, rows.first { it.provider.id == "gemini" }.readiness)
        val verified = OmegaModelListProvider.list({ false }, { false }, { "unverified-override" }, "verified-server-model")
            .first { it.provider.id == "openai" }
        assertEquals(OmegaModelReadiness.READY, verified.readiness)
        assertEquals("verified-server-model", verified.effectiveModelId)
    }
    @Test fun listsAllModelsEvenWithoutKeys() {
        val l = OmegaModelListProvider.list({ false }, { false }, { null })
        println("ModelListProvider(no key): " + l.joinToString(" | ") { it.label })
        assertEquals(8, l.size)
        assertTrue(l.map { it.provider.id }.containsAll(listOf("openai","gemini","anthropic","xai","groq","llama","mistral","gemma")))
        assertEquals(0, l.count { it.readiness == OmegaModelReadiness.READY })
    }
    @Test fun mockKeysMarkProvidersReadyAndOverrideApplies() {
        val l = OmegaModelListProvider.list({ it.id == "xai" || it.id == "gemini" }, { it.id == "llama" }, { if (it.id == "xai") "grok-ultra-test" else null })
        println("ModelListProvider(mock keys): " + l.joinToString(" | ") { it.label })
        val ready = l.filter { it.readiness == OmegaModelReadiness.READY }.map { it.provider.id }.toSet()
        assertEquals(setOf("xai", "gemini", "llama"), ready)
        assertEquals("grok-ultra-test", l.first { it.provider.id == "xai" }.effectiveModelId)
        assertEquals(OmegaModelReadiness.NEEDS_GATEWAY, l.first { it.provider.id == "openai" }.readiness)
    }
}
