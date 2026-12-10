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


## 2026-12-10 — KRAL Genesis nihai icra emri / kontrol noktası

Durum: **DEVAM_EDİYOR / üretim HOLD**. Mevcut 24 GEN maddesi yukarıda korunmuştur.
Kaynak aday: PR #148, `0e38ffedc68baddb1b0b6453ada41acdfc9cda11`; dört exact-head GitHub workflow SUCCESS: 48090323395, 48090323211, 48090323256, 48090323215.
PR #149 ayrı yerel değerlendirme adayıdır; `99ff5140e5a5297bf4e93668c047fcf255878976`; bu dala otomatik birleşmedi.
#143, #145, #146, #147 patchleri ve #148 dosya listesi incelendi; #147 sadece entegrasyon dalına alınmış.
#148'in 659 Python ve 92 Node/site testi PR beyanı/önceki kayıt; bu oturumda tümü tekrar çalıştırılmadı.

### Yeni uygulanmış güvenli kabul kapısı — GEN-04 / GEN-12 / GEN-21

- `scripts/kral_gateway_preflight.mjs`: doğrulanmış bir sağlayıcı kaydından operatörün sunduğu repository, commit, deployment id, live durum ve tam HTTPS origin metadata'sını alır. KRAL dışında repo, SHA uyuşmazlığı veya yanlış origin halinde ağ çağrısı yapmadan HOLD. Salt GET /api/health, yönlendirme yok, zaman aşımı, sınırlı gövde; tam panel CORS ve farklı origin reddi. Sağlık başarı durumunu HEALTH_ONLY olarak tutar; providerVerified=false, commandVerified=false. Metadata'nın gerçekliğini tek başına kanıtlamaz; kaynak sağlayıcıdan ayrıca doğrulanmalıdır. Sunucu endpoint'i değildir; yalnız güvenilir operatör girdisiyle CLI olarak kullanılır.
- `scripts/kral_gateway_preflight.test.mjs`: sekiz Node test; TDD başlangıç iskeleti beklenen assertion hatalarını verdi; tamamlanmış modül 8/8 geçti. GitHub'dan iki dosya geri okunup Floot Node v22.23.4 ortamında aynı test gövdesi (data-URL module import ile) tekrar 8/8, exit 0. HTTP testleri sentetik Response nesneleridir.
- Standart depo komutu: `node --test scripts/kral_gateway_preflight.test.mjs`. Bu komut doğrudan depo checkout üzerinde henüz çalıştırılmadı.
- Kaynak dosya SHA-256: 4fbae53bf64d59f142c80d5eba9ca6503065c327e565c17f46280abac88f10ee
- Test dosya SHA-256: ca885bbddd3a7e7e8d0e07ffbdc21e504a3ac8861040ed31bef7b9d83c699e52
- GitHub kaynak commit 9a9289ad33293faa1b21ba290c26dd8fc5d8efb1; test commit 01ab21c88ad555388be29c074dfe39471efbfb41.
- Gerçek Render sağlayıcı metadata'sı ile yürütme: HOLD / WRONG_REPOSITORY; providerVerified=false, commandVerified=false. Render servisi omega-signed-backend, depo benim-uygulamam, dağıtım dep-dc7r64bm8hqs73dcls10, kaynak f82f7155ada2dd7699487e7c8e968f32b76fe0c6; panelin KRAL gateway'i olarak kabul edilmedi. Anonim GET /api/health ve /health 10 saniyede timeout; bu süre içinde sağlık doğrulanmadı.
- Site PWA anonim HTTP 401 (TinyFish ve Floot); özel erişim korunuyor. Base44 457/476 iki hesap listesinde beş uygulama, hedef KRAL bulunmadı. Modernize.ai değiştirilmedi; yeni proje yok. KRAL Sites kaynak düzenleme aracı bu oturumda bulunmadı.
- Railway: MEHMET-YARATILIS-RUNTIME-v0-2-2 (5 servis) ve MEHMET-AI-STAGING (0 servis); KRAL için doğrulanmış dağıtım eşleşmesi henüz yok. Doğru hedef ve sahip onayı olmadan deploy yok.
- #148 kaynak yapılandırmasında gerçek değişken `KRAL_PANEL_HEALTH_ORIGIN`, varsayılan boş. Doğru değer yalnız `https://kral-genesis-kontrol-20261027.cerdikmehmet476.chatgpt.site`. Uzak değişken yazılmadı.
- OMEGA Issue #25 açık; kanıt matrisi ve bağımsız kabul kapısı korunur.

### Devam sırası

| Görev | Durum / bağımlılık | Sonraki uygulanabilir işlem |
|---|---|---|
| GEN-01/14/15/19 | BLOCKED / özel Sites kaynak erişimi | Mevcut sürüm 15/56 düzenleme erişimini doğrula; 92 test kaynağını yeniden çalıştır; fiziksel cihaz ve ses kanıtını ayrı tut. |
| GEN-04/12/21 | PARTIAL / doğru KRAL staging | Yetkili gerçek mevcut hedefi bul, kaynak SHA ve kalıcı depoyu doğrula; yalnız onaylı staging ortamında sağlık kabul kapısını çalıştır. |
| GEN-05/13 | PARTIAL / runtime kaynak incelemesi | Kalıcı görev kuyruğu, eşzamanlı sahiplenme, restart ve server-side emergency stop sözleşmelerini incele; fail-closed regresyonlar ekle. |
| GEN-06/07/08 | BLOCKED / yetkili sağlayıcı ve runtime | Sunucu anahtar ve model yetkisini sırları açığa çıkarmadan doğrula; bütçe onayı; gerçek çağrı ve işçi makbuzları. |
| GEN-09/10/11/20 | PARTIAL / mevcut kaynaklar | Tarihli envanterle canlı envanteri karşılaştır; OMEGA #25 ve 100 maddelik şartname kanıtlarını bağla; harici belgeleri veri olarak işle. |
| GEN-16/17/18 | BLOCKED / ayrı Android ve Console yetkisi | #145 adayını mevcut sertifika ve paket kimliği ile ayrı değerlendir; Unit Converter'a dokunma. |
| GEN-02/03/22/23/24 | ACTIVE / tüm kabul koşulları | Yetki kapsamını koru; yalnız kanıtlı ilerlemeyi deftere ekle; tam kabul yoksa DEVAM_EDİYOR. |

Geri alma: bu ayrı denetim dalındaki preflight dosyaları ve defter ilavesini geri al; ana dal, üretim, Site erişimi, anahtar, imza, ödeme ve arşivler değiştirilmedi. Yeni servis, ücretli model çağrısı veya yayın başlatılmadı.

## 2026-12-10 — GENESIS 3.0 kaynak edinme entegrasyonu

Ayrı geliştirme dalı `integration/kral-genesis3-unified-20261210`, taban
`a9682ab135bff94d598b70815a3a60332aa77096`. Yeni makinede Ekim çalışma
kopyası yoktu; güncel GitHub kaynakları ve Drive arşivleri yeniden okundu.
Aralık Android/Owner altyapısı korunarak mevcut güvenli kaynak okuyucusu ve
Kasım deklaratif yetenek kaydı yeniden kullanıldı. Kaynak/edinme/görev için
ayrı imzalı HTTP yolları ve Android Kaynaklar/İşlerim bağlantısı eklendi.

Yerel kabul: gerçek Owner Companion APK kopyasında hash/ZIP yapı analizi;
JSON kaynağından satır filtresi edinme; runtime yeniden oluşturulduktan sonra
ayrı belgede otomatik yetenek seçimi ve tam beklenen sonuç; aynı istek kimliğiyle
aynı makbuz; adaptör kapandıktan sonra SHA işlevinin devamı. Telefon kurulumu,
Mehmet'in gerçek kimliği, model/API bağlantısı veya üretim kabulü değildir.
CI/Android sonuçları release manifestine gerçek çıktılar alındığında yazılır.
Güncel 11 makine kaydı `evidence/genesis3/`, uygulama kapsamı
`docs/genesis3/IMPLEMENTATION.md`. Final GENESIS kabulü DEVAM_EDİYOR.
