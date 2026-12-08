# KRAL Genesis execution ledger

Updated: 2026-11-04 UTC. This is a continuation of
`evidence/genesis-v128/`; its 28-section inventory and T01-T26 matrix remain
the starting point, not proof of acceptance. The original roadmap was not
retrieved in this session; its detailed requirements are not yet mapped.

## Evidence and boundaries

- Baseline: `532918be0dfcaa25ce8c3302a299b3d562d985b2`, based on
  `5c365322ca1722d0e837a2785d4fc4401cea56b8`; it includes the 1.0.6
  candidate `b87b1c538be5c777b52ac5e64db2d384e3e18860`. The protected
  1.0.5 source is `276f84109cb32826416d63b8b4d18bb702190f3c`.
- Prior Android CI for `5c36532`, not this change:
  [run 41753708922](https://github.com/mehmetcerdik457-ctrl/Gpt-asistan/actions/runs/41753708922).
- For source `4495de597954a354f53283d7ef5a3a37522c1488`, the Python
  [CI run 41847326490](https://github.com/mehmetcerdik457-ctrl/Gpt-asistan/actions/runs/41847326490)
  succeeded, as did Android build and API 30/36 emulator jobs in
  [run 41847326360](https://github.com/mehmetcerdik457-ctrl/Gpt-asistan/actions/runs/41847326360).
  Android JVM tests: 75 passed, 6 skipped, 0 failed; lint passed with warnings.
  The artifact was downloaded and its recorded SHA-256 verified locally.
- That CI candidate is `com.example.gptasistan.genesis`, versionCode 7,
  versionName `1.0.6-genesis-candidate`, APK SHA-256
  `41ed1881ce788599d15aebc2148612ceff9cbaeeaa522eda4564f71a591e48b3`,
  debug signer SHA-256
  `6fd07125d5d188757967b5ba4c849a98daf07f79c063bce019ce11d58780b9eb`.
  The pinned owner signer is different; owner signing and an in-place upgrade
  were not verified. Do not install over an existing app or treat it as a
  release. Emulator results are separate from physical-device acceptance.
- GitHub account authentication is not proof of KRAL owner/device identity.
  No live provider, physical device, installed signer, upgrade, Drive delivery
  or public release was verified here.
- Local unchanged-baseline `./gradlew :app:assembleDebug --no-daemon`
  failed with Java 27; Android SDK is not configured. Do not label an APK or
  data-preserving update ready.
- Local Python baseline: `python3 -m unittest server.tests.test_android_owner_signing
  server.tests.test_android_upgrade_gate server.tests.test_task_runtime
  server.tests.test_idempotency`: 41 passed. After the change, the same
  command passed 42. A full initial run failed with five missing-dependency
  errors; after installing the existing pinned requirements into an isolated
  virtual environment, `python -m unittest discover -s server/tests` passed
  122 tests. These are local/synthetic tests, not device or provider evidence.

## Queue and dependencies

Each row records requirement → task → source → implementation → test →
evidence → status → next. `TESTED_MOCK_ONLY` denotes the available synthetic
test coverage, not acceptance of the complete requirement.

| Requirement | Task | Source | Implementation | Test and evidence | Status | Next |
|---|---|---|---|---|---|---|
| 11, 16, T17 | RUNTIME-RESTART-OUTCOME | `server/task_runtime.py` | Do not let a late provider outcome replace a non-running task's recorded restart failure. | `server/tests/test_task_runtime.py`: late success and failure with synthetic provider; full local suite above. | TESTED_MOCK_ONLY | Design durable checkpoints, cross-process ownership and safe resume separately; do not automatically repeat an uncertain external action. |
| 11, 16, T17 | RUNTIME-RESUME | `server/task_runtime.py`, `server/idempotency.py` | Not implemented. Existing restart marks queued/running work failed. | No safe-resume or external-effect test. | NOT_STARTED | Define durable encrypted input, leases, replay policy and idempotency before implementation; depends on RUNTIME-RESTART-OUTCOME and security review. |
| 8, 18, T26 | SIGNER-DEVICE | `scripts/check_android_upgrade.py`, `scripts/android_owner_signing.py` | Existing offline signature gate; no changes to signing identity. | Synthetic signing/upgrade tests only; installed APK unavailable. | BLOCKED | Inspect an authorized physical device and compare the actual installed signer and candidate without uninstalling. |
| 2, 21, 24, 27 | ROADMAP-MAP | Original Google document linked in the request; `evidence/genesis-v128/KRAL_TASK_LEDGER.json` | Existing partial section inventory. | Original document retrieval failed DNS in this session. | BLOCKED | Obtain authorized access to the original document; map each criterion without guessing. |
| 4, 5, T04 | DRIVE-INVENTORY | ANNEM folder linked in the request | Not performed. | No authorized Drive connector verified. | BLOCKED | Obtain authorized read access; inventory metadata only before selecting relevant documents. |
| 6, T08 | LIVE-MODELS | `server/gateway.py` | Existing adapter only. | No live provider request was authorized or performed. | BLOCKED | Verify provider authorization and costs separately before any live request. |
| 19, 20 | DURABLE-EXECUTOR | Existing evidence records and GitHub workflows | No autonomous executor was installed. | No unattended continuation or stop control verified. | NOT_STARTED | Design bounded, approval-aware durable execution without unapproved costs or external effects. |

Rollback of RUNTIME-RESTART-OUTCOME: revert its commit on the development
branch; do not reset user data or alter signing identities. The implementation
does not provide checkpoint/resume, exactly-once external actions or a release.

## 2026-12-08 — Canlı Gateway ve üretim kabulü devam noktası

Önceki kayıtlar tarihsel kanıt olarak yukarıda korunur. Bu turdaki durum
**DEVAM_EDİYOR**. Aşağıdaki maddeler 8 Aralık icra emrini kapsar;
yerel test üretim kabulü değildir.

- Başlangıç: [entegrasyon SHA 1422ef2](https://github.com/mehmetcerdik457-ctrl/Gpt-asistan/commit/1422ef2a8b355b8c716c4b12dc0f928d36024af4);
  [CI](https://github.com/mehmetcerdik457-ctrl/Gpt-asistan/actions/runs/48060858610),
  [Android CI](https://github.com/mehmetcerdik457-ctrl/Gpt-asistan/actions/runs/48060858633).
- [#143](https://github.com/mehmetcerdik457-ctrl/Gpt-asistan/pull/143):
  ortak kaynak. [#145](https://github.com/mehmetcerdik457-ctrl/Gpt-asistan/pull/145):
  ayrı ORBA Genesis adayı; API 36 kurulumu başarılı, API 30 kurulumu başarısız.
  [#146](https://github.com/mehmetcerdik457-ctrl/Gpt-asistan/pull/146):
  yalnız sağlık CORS'u. [#147](https://github.com/mehmetcerdik457-ctrl/Gpt-asistan/pull/147):
  CometAPI isteğe bağlı, yalnızca entegrasyon dalına alınmış; gerçek sağlayıcı kanıtı yok.
- Özel Site üretim kaynağı: sürüm 15, `612fd2bb915beaad302a27d3e4460bcf63791750`.
  Yerel kopyada 92/92 regresyon + Chromium PWA güncelleme, çevrimdışı açılış,
  şifreli geçmiş ve durdurma doğrulaması; 0 dış istek, 0 sayfa JS hatası.
  Aynı test fiziksel telefon veya mikrofon tanıma kanıtı değildir.
- Bu değişiklik yalnız `GET /api/health` için dar CORS'u mevcut sağlayıcı
  seçimini koruyarak birleştirir. Varsayılan: kapalı; `provider_verified: false`.
  Doğru HTTPS origin sunucu tarafındaki `KRAL_PANEL_HEALTH_ORIGIN` ile açıkça
  atanır. İmzalı komut rotaları, anahtarlar ve Site üretimi değişmez.

| ID | Öncelik / bağımlılık | Durum | İşlem, kanıt ve sıradaki adım |
|---|---|---|---|
| GEN-01 | P0 / Site sürüm 15 | LOCAL_VERIFIED | 92 yerel regresyon; özel Site sürümü ve erişim modu doğrulandı. |
| GEN-02 | P0 / sahip onayı | GUARDED | Main, erişim, ödeme, imza ve yayın değiştirilmez. |
| GEN-03 | P0 / bağlı hesaplar | PARTIAL | GitHub, Sites, Railway, Render, Vercel ve Neon okundu; her bağlayıcıya ilişkin canlı yetki kanıtı ayrı tutulur. |
| GEN-04 | P0 / doğrulanmış staging | LOCAL_CANDIDATE | Sağlık CORS'u ve CometAPI aynı kaynakta. HTTPS, dağıtım SHA'sı ve kalıcı depolama kanıtı bekleniyor. |
| GEN-05 | P1 / GEN-04, GEN-12 | BLOCKED | Yerel plan canlı görev değildir; dayanıklı kuyruk ve güvenli devam doğrulanmalı. |
| GEN-06 | P1 / bütçe, sağlayıcı | BLOCKED | 12 profil katalogdur. Yetkili gerçek sağlayıcı cevabı bekleniyor. |
| GEN-07 | P2 / GEN-06 | PREVIEW_MODE | Arena için aynı girdiye üç gerçek cevap ve ölçüm gerekli. |
| GEN-08 | P1 / GEN-05, GEN-06 | PARTIAL | Dot ajanları ve 50 yazılım rolü ayrı; rol sayısı icra sayısı değildir. |
| GEN-09 | P1 / hesap izinleri | PARTIAL | 99/15/44 tarihli envanter; 59 kaydın canlı yeniden testi açık. |
| GEN-10 | P1 / OMEGA #25 | BLOCKED | OMEGA [#164](https://github.com/mehmetcerdik457-ctrl/benim-uygulamam/pull/164) ayrı kabul; 0/100 üretim kabulü. |
| GEN-11 | P1 / kaynak ve izin | PARTIAL | Kaynaklar SHA ve CI düzeyinde bağlandı; özel ham içerik dışarı aktarılmaz. |
| GEN-12 | P0 / GEN-04 | PARTIAL | Dar sağlık CORS'u için yerel test; imza politikası korunur. Canlı Owner ve cihaz testi bekleniyor. |
| GEN-13 | P0 / GEN-05, GEN-12 | PARTIAL | Tarayıcı durdurması Chromium'da korundu. Kalıcı sunucu durdurması ayrı. |
| GEN-14 | P1 / fiziksel cihaz | LOCAL_VERIFIED | Chromium PWA güncellemesi ve çevrimdışı açılış doğrulandı; fiziksel test açık. |
| GEN-15 | P2 / fiziksel mikrofon | PARTIAL | Destek yokken yazılı taslak korunuyor; gerçek Türkçe tanıma açık. |
| GEN-16 | P1 / GEN-12, cihaz | PARTIAL | #145 ayrı aday; API 30 tekrar testi ve mevcut sertifika karşılaştırması gerekli. |
| GEN-17 | P1 / Console yetkisi | BLOCKED | Genesis üretim ve paket kaydı doğrulanmadı; Unit Converter ayrı, bu turda dokunulmadı. |
| GEN-18 | P2 / GEN-17, resmi test | BLOCKED | Canlı ürün kaydı/gelir iddiası yok; mevcut ürünlere dokunulmaz. |
| GEN-19 | P1 / GEN-04, GEN-05 | PREVIEW_MODE | Site korunuyor; durum etiketleri canlı icra iddia etmiyor. |
| GEN-20 | P1 / kaynak SHA | PARTIAL | #146 ve #147 kaynak düzeyinde bir araya getirildi; diğer taslaklar doğrulama bekliyor. |
| GEN-21 | P0 / yeni PR, CI | LOCAL_CANDIDATE | Yerel test, CI, staging ve bağımsız kabul ayrı tutulur. |
| GEN-22 | P0 / bu kayıt | ACTIVE | Aynı deftere kanıt ekle, eski satırları silme. |
| GEN-23 | P0 / GEN-04…21 | BLOCKED | Tamamlanma veya üretim kabulü iddiası yok. |
| GEN-24 | P0 / GEN-23 | IN_PROGRESS | Bu defter devam noktasıdır; nihai teslim değildir. |

Geri alma: Yalnız geliştirme dalındaki bu kaynak değişikliğini geri al.
Ayrıca değişken boşken CORS kapalıdır; sunucu verisi veya sertifika değiştirilmez.

## GEN-CHECKPOINT-20261208-B — independent connector verification

Status: DEVAM_EDIYOR. Source candidate: 0e38ffedc68baddb1b0b6453ada41acdfc9cda11 (PR #148); base integration SHA 1422ef2a8b355b8c716c4b12dc0f928d36024af4. This is a documentation-only checkpoint on a separate audit branch. Historical ledger above is preserved.

| Task | Priority / dependency | Actual result | Next |
|---|---|---|---|
| GEN-03 | P0 | GitHub account and PR reads successful; Railway project/service reads, Render workspace/service reads, Vercel project list, Neon project list, Drive metadata on two accounts and Gmail search on two accounts successful. Browser and Opera access unavailable. Supabase returned no projects. This is not a complete connector inventory. | Validate remaining permissions and relevant source artifacts; no permission expansion. |
| GEN-04 | P0 | Existing Railway backend points to OMEGA hosted-preflight branch, latest deployment FAILED and no mounted volume returned. Render backend also points to OMEGA hosted-preflight, not KRAL candidate. Public HTTP checks did not return a verifiable response. No KRAL Gateway deployment or URL confirmed. | Identify authorized staging target, exact SHA and persistent database; verify costs and deployment approval before activation. |
| GEN-05/06/07/08 | P1 / GEN-04 | No actual live task, model, Arena or worker invocation in this session. | One authorized model and worker only after gateway/identity/budget gates. |
| GEN-09/11 | P1 | GitHub plugin-specific permission setting permits actions; provider OAuth scopes not recorded, therefore not inferred. Drive and Gmail searches only, content acceptance pending. | Continue scoped tests and evidence mapping. |
| GEN-12/13 | P0 / GEN-04 | Read server/gateway.py and server/tests/test_gateway_panel_health.py. Health handler explicitly returns provider_verified=false; CORS is health-only. No runtime stop or physical owner test performed. | Staging signed and unsigned request tests plus persistent stop and restart. |
| GEN-14/15 | P1 | Prior 92 Node tests and Chromium result reported in existing ledger/PR #148, not independently rerun in this session. Site/PWA direct retrieval unavailable. | Retrieve exact site source and rerun; physical device/microphone separate. |
| GEN-16/17/18 | P1 | PR #145 CI records 3 successful workflows. APK/AAB artifact archives exist; archive digests do not establish APK/AAB binary hash or release signer. No Console/physical-device/real billing test. | Inspect artifact contents and physical/Console authority; no publication. |
| GEN-10/19/20 | P1 | OMEGA issue #25 still open; PR #147 merged into integration branch, not main; #148 open. No new UI or OMEGA production acceptance. | Continue evidence-linked integration. |
| GEN-21 | P0 | GitHub recorded #143 4/4, #145 3/3, #146 4/4, #147 4/4, #148 3 successful and Android in progress; 18 successful of 19 runs at observation. No new test execution claimed. | Check run 48090323211 and inspect logs/artifacts. |
| GEN-22/24 | P0 | This append-only checkpoint records current state. | Resume GEN-04, GEN-21, GEN-16 and independent evidence tasks; no duplicate initial audit. |
| GEN-02/23 | P0 | No production, financial, main, key or customer mutation in this session. Not all acceptance gates are met. | Keep production HOLD. |

CI references: #148 Python 48090323395, RTDN 48090323256, entitlement 48090323215, Android 48090323211. #145 Android 47724240265. No secrets or private document contents copied. Rollback: revert only this documentation commit on the audit branch; no runtime change.


## GEN-CHECKPOINT-20261208-C — completed CI and deployment gate

Status: DEVAM_EDIYOR / PRODUCTION HOLD. Candidate PR #148 exact source: 0e38ffedc68baddb1b0b6453ada41acdfc9cda11. Read directly from GitHub Actions and cloud connectors on 2026-12-08; no additional local tests executed.

- GEN-21: all four PR #148 workflows completed SUCCESS. Android run [48090323211](https://github.com/mehmetcerdik457-ctrl/Gpt-asistan/actions/runs/48090323211): build, backend, API 30, API 36, backup-copy jobs successful; four release/publish jobs skipped. Backend log reports 659 tests and 1,000,000 synthetic Play boundary cases matching expected outcomes (210002 accepted, 789998 rejected). Android JVM 189 passed, 6 skipped, 0 failures/errors; lint 79 warnings. No production acceptance inferred.
- GEN-16: CI build provenance reports com.example.gptasistan.genesis version 1.0.12 / VC13, debug APK SHA-256 dc7c02386e4f11bdb2073c27c5b1b1e7be97553b9911a801d0010f40f9391fb5, unsigned AAB SHA-256 c78996e3d76d0589aaf2a60316ba79f75621a51442b208ff53c75232b6c5700f. CI-reported hashes only; binaries not independently downloaded or rehashed here. Debug signer differs from owner pin; no in-place upgrade, release signing, Play upload or physical test. Artifacts 16181499866 (APK) and 16183060479 (AAB). Backup-copy job 147570213561 verifies encrypted export/restore and reopen on fresh installations of the same API30 emulator; not a second physical device.
- GEN-04: Railway runtime production environment has 5 offline services, zero active deployments; staging-named project's environment has zero services. Existing backend last deployment b5598d1d-aad4-4faa-bdbe-3244d1d8a9ac failed at PRE_DEPLOY_COMMAND on 2026-10-06; diagnostic absent, deploy log returned zero entries, exact command failure unknown. Its source SHA 55ab515a396980c927a604f72c366211c250d38f is not the candidate. Render omega-signed-backend points to OMEGA integration/omega-hosted-preflight-20261202, not KRAL. Do not repurpose either existing service without explicit scope. Source server/Dockerfile requires private persistent /data volume for SQLite data and nonce DB and trusted HTTPS termination; no such KRAL deployment confirmed. Next: select explicitly authorized isolated existing staging target with verified cost, persistent data and exact source SHA; keep command access closed until owner/device verification. Health alone never proves live provider.
- GEN-22: append-only audit branch update; no main, production, site, signing, payment, or service mutation. Rollback only this documentation commit. GEN-04/05/06/12/16/23 remain unaccepted; no actual paid provider request, new service or publication.


## GEN-CHECKPOINT-20261208-D — offline staging configuration gate

GEN-04: Railway describes MEHMET-AI-STAGING with no services, no volumes, no staged patch. Runtime project has no volumes and existing OMEGA sources. Both Desktop Commander account connections return no devices. No approved live KRAL staging target established. Do not substitute an OMEGA service or create paid infrastructure.

Added offline inventory validator and 12 tests under scripts/ on this audit branch. Local red: 11 failures of 12 with permissive stub (exit 1); green: all 12 pass (exit 0). Local command: cd scripts && python -m unittest test_kral_staging_gate -v. On sanitized snapshot of actual empty staging inventory, CLI reports SERVICE_NOT_FOUND, exit 2. Checks exact environment, repo, successful deployment ID and source SHA, single replica and matching live /data volume. This is an inventory-only check, not live health, TLS, database restore, ownership, cost authorization or provider proof. All positive fixtures synthetic. No runtime or CI integration change; no deployment, keys, main, production or payment changes. Source candidate PR #148 remains unchanged. Next: owner-authorized isolated staging service and persistent volume with verified cost, then live HTTPS and restart/restore evidence.


## GEN-CHECKPOINT-20261208-E — staging gate negative-path hardening

Status DEVAM_EDIYOR / PRODUCTION HOLD. Verified exact D source blob IDs faecad9932381050a74137387058732ba75e016a and da8d85527ecced21a22a3d1bdc8c0654f515903e against local files. Fresh baseline 12/12 pass. Seven new regression tests reproduced false acceptance: wrong/missing deployment environment/service, absent staged inventory field, duplicate /data mount, boolean replica count and simultaneous image source. Red 19 tests / 7 failures (exit 1); green 19 tests / 0 failures (exit 0), command python -m unittest test_kral_staging_gate -v. Existing sanitized empty staging inventory still returns SERVICE_NOT_FOUND and exit 2. Exact tested blob IDs e05d55c1545eb606e16c6083e9074695ad9e7bde and c2f33fa9ee4f785c07c67c909a778122a6742a80.

D push CI run 48098062605 success and Android 48098062737 in progress at observation; not proof that the standalone scripts tests ran in CI. PR #148 candidate unchanged in this turn. Existing task_runtime.py inspected at candidate blob f2b3d63d34c3f3f2d81546ea699b164e7e424413: restart marks queued/running failed; no persistent prompt resume, synchronous provider call cannot be interrupted upstream. GEN-05 and GEN-13 remain open; do not automatically replay uncertain paid calls. GEN-04 remains blocked on authorized isolated staging and disk; no deployment, provider call, production or protected mutation. Rollback only this audit-branch change. Next: durable stop/dispatch gate and independently verified live staging when authorized.


## GEN-CHECKPOINT-20261208-F — persistent task dispatch stop candidate

GEN-05/GEN-13: added server/task_stop.py, real SQLite transaction tests, and a TaskManager integration candidate on this audit branch. Local core red: 10 tests, 8 expected assertion failures, exit 1; green: 10/10 pass, exit 0 (python -m unittest server.tests.test_task_stop -v). Exact tested core blob 071bd2dc7bf25ceceaf0a4a76a218ef1511c1d10; tests blob 04447c5305c047454036d79c14a43b45d599279a. No external model calls. Integration adds startup initialization, new-submission and pre-dispatch admission checks, 503 control-error mapping, and four integration tests. Integration/full CI not yet verified at commit creation; local network DNS cannot retrieve full repository. Scope is task dispatch only: direct chat, catalog/probes, workers, Play and remote-provider cancellation are not controlled. Already admitted synchronous calls may still finish upstream; cancelled task results are discarded. Stop cancels queued/running/approval tasks, retains completed records, persists across restart and requires a fresh generation for explicit resume. No automatic replay. Authorized local database CLI only; no new public route or panel control. Legacy database defaults to running on first migration. No actual owner DB, existing production, main, keys, payment, Cihat or site mutated. Next: verify full CI/integration, extend the separately reviewed owner control boundary; GEN-04 remains staging/disk/cost blocked. Status DEVAM_EDIYOR / PRODUCTION HOLD.


## GEN-CHECKPOINT-20261208-G — signed task control candidate

F source 52f1689be78c453d73e0015142ba13bab7338f09: GitHub Python CI run 48101590591 job 147602051321 confirms 673 tests OK including all 14 task-stop core/integration tests. Android run 48101590806 failed at build job 147602124427 resolving dependencies from Maven Central with HTTP 429; backend job succeeded, no new APK or release. Existing signed release is not affected. No dependency version/pin or verification weakening. A new source push can trigger existing CI; no separate repeated retry storm.

GEN-13: added authenticated control-request handler and three POST routes tasks/control/status, stop, resume under the existing dual-P256 signed Owner envelope and replay protection. The identity comes from the transport and must match configured Owner ID; strict payload; stale generation returns 409. No cross-origin command access, no new auth bypass, no automatic replay or provider invocation. Local real SQLite test command python -m unittest server.tests.test_task_stop server.tests.test_task_control_request -v: 18/18 pass, exit 0. Eight new request tests initially errored because the new entrypoint did not exist; this is not a full assertion-based red-green cycle. Tested module blob 7e03e4f5b000b23aa61b51da7877f2a008b6d5e4 and new tests blob 6b221887d45efd2b7cedcf1a678933a6115d23c3. Five new HTTP tests added to existing real-signature test class; full gateway/CI execution not verified at commit creation. Control scope remains task dispatch only; existing HTTP concurrency gate can reject busy requests, CLI remains separate; admitted upstream calls are not remotely cancelled. Direct chat, probes, workers, Play, live TLS and panel integration not yet covered by this stop. No production, main, signing, payment, service or site mutation. GEN-04 still blocked by isolated staging/disk/cost authorization. DEVAM_EDIYOR / PRODUCTION HOLD.


## GEN-CHECKPOINT-20261208-H — dispatch generation and CI contract correction

G source f01e44f68d96ba4f4277b0ebe969997a2da7e532: Python CI 48104009367 ran 691 tests with two failures of the same HTTP assertion (duplicate discovery). The server includes the standard contract field; the test omitted it. Android 48104009396 build, API30, API36 and backup-copy succeeded; backend failed on the same assertion, release/publish skipped. Corrected expectation to include the existing contract; no auth or response envelope weakening.

GEN-13: added persistent generation admission for new chat, model probes, local worker batches and per-job dispatch. Stop/resume invalidates old-generation waiting work; worker results distinguish admission-blocked tasks and do not count them executed. Control scope label updated consistently to gateway_dispatch_admission. Local actual SQLite suite: 23/23 pass (python -m unittest server.tests.test_task_stop server.tests.test_task_control_request server.tests.test_dispatch_generation -q), including five new generation tests. Initial five tests errored on missing helper; not a full assertion-based red-green cycle. Exact tested module blob b77f11498143a3a9259e58a6ff7a6e7a08fc0656; control tests 8d963da2676cac7883cddb78092370dbb30ce708; generation tests 51563959b090bc2e2dcb019acab4edf7e27c39cf. Two additional HTTP integration tests added; gateway/worker changes require CI verification. Local checkout of full repo unavailable due DNS. An already admitted operation may still run upstream; no remote cancellation claim. Direct catalog metadata, Play, health, owner controls and history are outside this admission gate. No production, site, main, signing, payment, or service mutation. GEN-04 remains blocked; DEVAM_EDIYOR / PRODUCTION HOLD.


## GEN-CHECKPOINT-20261208-I — fleet regression correction and OMEGA source risks

H source 9234d70413920da340bc0a5928ffa8da7a8fb757: CI run 48107288724 and Android backend job 147622379049 ran 700 tests, 2 errors because old FleetTests fixture lacked owner_task_control. Android build passed; emulator/backup jobs in progress at observation. Updated only test fixture and added three tests, preserving production fail-closed admission. Fresh isolated local command python -m unittest discover -s server/tests -v: 29 tests OK, including stop/resume invalidating all 50 waiting jobs (executed=0, blocked=50, provider_calls=0). Normal batch: 6 local reads, 44 NOT_CONFIGURED. Six existing source/test blobs matched GitHub. New test blob 2b63a6ee0720fbff2aea6ce907060b0eb6e7a0f0. Full new CI not yet verified.

GEN-20: PR #147 merged 2026-12-08T12:33:25Z into integration/kral-omega-genesis-final-20261207; merge SHA 1422ef2a8b355b8c716c4b12dc0f928d36024af4 equals current integration head. PR #148 open/unmerged, head 0e38ffedc68baddb1b0b6453ada41acdfc9cda11. No main merge.

GEN-10: OMEGA integration/omega-100-master head 48e9150b2b866b45c4bb092724936fffd6dbf6fd; PR #164 open/unmerged head 46037de9d9889dd62a32120cbe0315cc58a5eaf8. Acceptance JSON parsed: 100 BLOCKED, 0 production accepted. Downloaded V34 source-export artifact 16024543882 from run 47738707695; ZIP SHA256 2d918b4830b3d400ef3bd28e2f886182c2f66058375c40c428bad1aa77064c41; all 27 files match embedded manifest. Manifest source_commit 06e0bdd809c369b3590e98cc222222fa255106f8, not PR #164 head; runtime_executed=false, production_accepted=false. Relevant catalog hashes checked. No secret values exposed.

OMEGA risk audit:
- HMAC: exported omega_audit_checkpoint.py 13-33,37-47; omega_checkpoint_registry.py 10-44; orba_billing.py 24-49. Four HMAC calls receive caller/keyring/constructor keys, minimum 32 bytes; no hardcoded literal HMAC key found in these calls. Production key custody and actual values unverified; not a global secret-risk clearance.
- Concurrency: Queue RLock + BEGIN IMMEDIATE; atomic worker single transaction; operator CLI flock; PostgreSQL FOR UPDATE SKIP LOCKED. CONFIRMED legacy TaskStore.transition race, omega_tasks.py 55-73, SHA256 c9f5f2a54937ab5dd3836a076939315d6f3c3f0d686a532cfd82fdd3a1ffed1d. Two independent SQLite connections synchronized at UPDATE on synthetic DB both returned PLANNED and inserted two CREATED->PLANNED events. Instance-local lock and unchecked UPDATE rowcount. Archive preserved; recommend BEGIN IMMEDIATE across read/check/update/event plus rowcount==1 and two-connection regression.
- Nonce: PR #164 omega_core/002_request_nonces.sql composite primary key and restricted grants; omega_core/main.py 39-43 atomic ON CONFLICT DO NOTHING nonce insert and operation; separate legacy SQLite replay store backend/owner_auth_v1.py 89-98. ci_persisted_migration.sh 96-179 includes rollback, privilege/duplicate nonce and separate cluster restore rehearsal. Production migration and cross-contract replay/nonce cutover unverified.

GEN-04 still blocked on isolated authorized staging/disk/cost. No production, main, site, signing, payment, service or archive mutation. DEVAM_EDIYOR / PRODUCTION HOLD.
