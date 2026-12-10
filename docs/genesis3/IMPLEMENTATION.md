# GENESIS 3.0 source acquisition

This extension uses the existing December 10 KRAL application and Python Owner
Gateway, based on `a9682ab135bff94d598b70815a3a60332aa77096`.

An enrolled Owner can list and inspect a bounded, server-configured read-only
source directory without a model call. Acquisition accepts a relative source
ID, exact SHA-256, and request ID. Two limited adapters are supported:

* Byte-identical reviewed `apk_static_inventory.py` source activates the deployed
  APK ZIP structure implementation after a self-test. Uploaded Python is never
  imported. Unknown executables remain data.
* A JSON recipe adds a persistent filter using the existing `text.filter_lines`
  implementation. Only a literal needle, case sensitivity, and output limit are
  permitted. Shell, scripts, URLs and model permissions cannot be introduced.

Example owner-provided recipe:

```json
{"version":1,"id":"status.filter","operation":"text.filter_lines","needle":"ERROR","case_sensitive":false,"limit":5}
```

After acquisition, `Eşleşen satırları bul` selects the sole active filter for a
different document, including after runtime reconstruction. Multiple active
filters produce a blocked result. APK analysis and SHA-256 use fixed commands.
This is deterministic Turkish command routing, not unrestricted language
understanding or arbitrary code learning.

All reads stay beneath pinned no-follow directory descriptors. Before use, the
acquired source is rehashed; removal or change disables that capability. Disable
updates both registries. Completed request IDs return the original receipt even
after capability disable. Conflicting payloads and uncertain in-progress results
are blocked rather than automatically replayed. Local read operations only.

| Signed route | Actions |
|---|---|
| `/api/v1/owner/sources` | `list`, `inspect` |
| `/api/v1/owner/sources/acquisition` | `acquire`, `capabilities`, `disable` |
| `/api/v1/owner/sources/tasks` | `run`, `get`, `list` |

Each request uses the existing dual P-256 Owner/device signatures, exact signed
body/path and fresh nonce. No automatic enrollment or provider key is added.
Existing model `/tasks` contracts remain intact. Android Kaynaklar and İşlerim
controls require device unlock and existing enrolled signing identities, and do
not require model discovery. Manual retry retains the request ID.

Set `KRAL_SOURCE_ROOT` to a dedicated absolute read-only mount. Do not select a
home directory, secret directory or the whole server. Keep existing private DB,
Owner enrollment and HTTPS configuration. An empty setting disables source
routes. No deployed server is created by this integration.

```sh
python -m unittest discover -s server/tests -v
python scripts/genesis3_acceptance.py --apk /authorized/copy/owner.apk --output /private/evidence
```

The acceptance script reads a real APK copy, acquires reviewed code and a recipe,
runs a filter task, reconstructs the runtime and checks a different task's exact
output. It also checks APK structure, duplicate receipt identity, preservation
of original bytes, and isolation after adapter disable. Fixture text is
synthetic; this does not authenticate Mehmet or install an APK. Signed loopback
HTTP tests use ephemeral test identities.

The SQLite event hash chain is not an externally anchored audit service.
Recipe state and task outputs are owner-private DB data; exported evidence for
this phase contains synthetic acceptance data only.

Remaining gates include physical Android Owner/multi-step tests, live model
authorization and fallback, direct Drive/Git URL ingestion inside the APK,
background source watching, production gateway deployment, durable external
write recovery, server encrypted backup/restore, stable release signing and
second-device acceptance. This integration does not satisfy all T01–T26.

Rollback: disable the affected capability via the signed API, or revert this
branch and unset `KRAL_SOURCE_ROOT`. Sources are not modified. Do not delete
existing app data to force an installation with an incompatible certificate.
