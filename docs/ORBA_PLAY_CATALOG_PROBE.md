# ORBA / KRAL subscription catalogue probe

Read-only, explicit operator opt-in. The exact package is com.example.gptasistan.genesis; no purchases, acknowledgement, activation, prices, payments or account changes. This tool is not part of the already signed APK.

Run offline tests with `python -m unittest discover -s server/tests -p test_play_catalog_probe.py -v`. To query the real catalogue, an authorized private operator runtime must have the existing ADC and ORBA_PLAY_OAUTH_ENABLED=YES, ORBA_PLAY_PUBLISHER_SERVICE_ACCOUNT and optionally ORBA_PLAY_PRODUCTS. Run `python -m server.play_catalog_probe --live`. Never put credentials or real catalogue output into public CI logs. Default invocation makes no network requests and returns exit 2. 401/403/404 are provider status codes, not proof of a specific permission or owner role. No live account or purchase acceptance is implied by catalogue read success.

This probe reads product IDs, base plans, regional plan prices and offer IDs/status. It does not validate offer price phases, Play signing, Play Console roles, RTDN or live entitlement. Keep the original signed release candidate unchanged. The integration is draft-only.

## Catalogue readiness versus API access

A successful read (CLI exit 0) is not commercial readiness. Inspect `catalogue_ready` and `catalogue_readiness`: no configured IDs, missing configured IDs, or configured IDs without an ACTIVE base plan offering at least one priced region available to new subscribers all remain false. A true result only proves the catalogue condition; it does not verify a particular buyer's country, offer eligibility, Play Console roles, payment or entitlement. Production acceptance remains false.
