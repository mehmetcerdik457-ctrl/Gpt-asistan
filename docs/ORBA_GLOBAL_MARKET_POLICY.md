# ORBA global distribution proposal (2026-11-30)

Status: proposal / no production activation. This branch does not change the active Android release, bank account, tax profile or Play Console.

- Distribute free app in all legally eligible Play markets after review. Separate app availability from paid base plan availability.
- Google Play provides local currency pricing in supported markets; price, tax category, refund terms and new-market opt-in must be reviewed by merchant before activation.
- Russia: Google Play billing paused. Google describes a Russia payment-policy exception; it does not authorize transactions otherwise prohibited by applicable laws, provider restrictions or sanctions. No crypto or alternate checkout is activated.
- Use only lawful and permitted free/local features where remote providers are unavailable. Do not proxy unsupported remote model access.
- A future alternative payment adapter requires documented legal and provider approval, verified region and counterparty, signed callbacks, idempotent reconciliation, consumer disclosures, refunds, tax handling and independent acceptance.
- The isolated region_policy helper returns PLAY only on trusted marketplace eligibility and verified country input; RU and unverified inputs stay FREE_ONLY. It is not wired to checkout and does not grant entitlements. Before integration supply trusted server-side region evidence, legal screening, policy versioning and negative end-to-end tests.
- Existing merchant payout bank stays unchanged.

Official references:
- https://support.google.com/googleplay/android-developer/answer/11950272
- https://support.google.com/googleplay/android-developer/answer/9858738
- https://support.google.com/googleplay/android-developer/answer/140504
- https://support.google.com/googleplay/android-developer/answer/138000
- https://support.google.com/googleplay/android-developer/answer/7550024
- https://help.openai.com/en/articles/7947663

Local focused test command: python -m unittest discover -s server/tests -p test_region_policy.py -v
Result: 4 tests passed in isolated local workspace. No live Google API, payment or device test for this change.
