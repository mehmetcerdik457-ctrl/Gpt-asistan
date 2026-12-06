package com.example.gptasistan

import java.io.IOException

/** Legacy direct-provider entry point is disabled; use the signed OwnerGateway. */
object OmegaOpenAiClient {
    const val MODEL = "gpt-4.1-mini"
    @Throws(IOException::class)
    fun chat(apiKey: String, prompt: String): String =
        throw IOException("PROVIDER_CREDENTIAL_SERVER_ONLY")
}
