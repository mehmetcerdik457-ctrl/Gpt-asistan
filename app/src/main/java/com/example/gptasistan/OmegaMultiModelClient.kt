package com.example.gptasistan

import java.io.IOException

/** Catalog entries are descriptive. Provider calls must use the signed OwnerGateway. */
object OmegaMultiModelClient {
    fun chat(provider: OmegaModelProvider, apiKey: String?, prompt: String, systemPrompt: String, customEndpoint: String? = null): String =
        throw IOException("PROVIDER_CREDENTIAL_SERVER_ONLY")
}
