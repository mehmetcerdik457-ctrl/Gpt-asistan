package com.example.gptasistan

import java.io.IOException

/** Legacy compatibility symbol. Direct OpenAI access on Android is intentionally disabled. */
object OmegaOpenAiClient {
    const val MODEL = "gpt-4.1-mini"

    @Suppress("UNUSED_PARAMETER")
    @Throws(IOException::class)
    fun chat(apiKey: String, prompt: String): String {
        throw IOException("OPENAI_SERVER_GATEWAY_REQUIRED")
    }
}
