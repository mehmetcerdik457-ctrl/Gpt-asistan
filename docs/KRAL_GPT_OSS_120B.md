# KRAL GPT Asistan · GPT-OSS 120B
`KRAL_LOCAL_GPT_OSS_120B=1` selects GPT-OSS 120B instead of OpenAI in the existing
signed gateway. Leave unset or set to `0` for the existing OpenAI behavior.
No Android key or APK configuration is added. Use the current signed server model
selector; the model is listed only after the gateway receives a valid live answer.

On a machine provisioned for 120B, install Ollama through its official distribution,
download `gpt-oss:120b` using Ollama, and start the service bound to 127.0.0.1:11434.
Gateway and Ollama must share the same network namespace. Do not expose the Ollama port
or substitute a remote endpoint; remote Android access is to the existing signed HTTPS
gateway only. Start and warm the model before discovery; cold start may exceed the existing
probe deadline. The local mode sends no model request to OpenAI, Gemini or Antigravity.

The integration uses a single local inference slot with no automatic retry or cloud
fallback. Reasoning output is not displayed or saved by this adapter. Response IDs
beginning `kral_local_` are gateway correlation IDs, not Ollama receipts.
Model load and live inference are independent from the protocol fixture tests.
