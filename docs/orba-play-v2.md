# ORBA Play 02 | Salt okunur çalışma paketi

Bu paket yalnız mevcut KRAL / ORBA çalışmalarına ek dosyalar koyar. Uygulama kimliği, kodu, imzası, mağaza ayarı, fiyat, banka ve dağıtım değişmez. Play'den veri yoksa sahte sayım yoktur.

## Çalıştırma
Python 3.10+ ile repo kökünden:
```bash
python3 -m unittest discover -s tests -p 'test_master_bot.py' -v
mkdir -p ./orba-input
python3 automation/master_bot.py --input ./orba-input --db ./orba-play.sqlite3
```
Boş girdi HOLD/2 üretir ve SQLite'a bir koşu ekler; PASS/0 yalnız ölçüm kapısını geçer. İşlem hatası 1. Aynı SQLite yoluna yapılan yerel çalıştırmalar birikimli; Actions her çalıştırmanın ayrı, 14 günlük arşivini saklar. Runner arşivleri birleştirilmez. DB'yi veya gerçek CSV'leri Git'e ekleme.

## Gerçek Play okuması
Reporting API v1beta1: crashRateMetricSet ve anrRateMetricSet `:query` sorguları salt okunurdur. API sadece Vitals okur; mağaza/edinim ve aktivasyon/retention CSV olarak ayrı gereklidir. Google'daki oran birimi gerçek Console değerine karşı doğrulanmadıkça varsayılmaz. `fraction` 0.0047 → %0.47; `percent` 0.47 → %0.47. Kaynak veri günlük Los Angeles zaman diliminde, aynı gün ve her metriğin kendi örneklemiyle değerlendirilir. Güvenli varsayılan: API hatası, veri yokluğu, yetersiz örnek, birim belirsizliği, çökme ≥ %0.80 veya ANR ≥ %0.35 → HOLD. D7 yalnız kapanmış olgun kohortla.

En dar izin: yalnız yetkili paket için uygulama bilgisi ve kaliteyi görme (salt okunur); Google Reporting OAuth kapsamı `https://www.googleapis.com/auth/playdeveloperreporting`. Finans, yayın, mağaza, satın alma ve Android Publisher API izni gerekmez. Oturum: mevcut yönetilen ADC veya GitHub Workload Identity Federation. Uzun ömürlü servis hesabı anahtarı yok. Kimlik ve OAuth çıktısı repo/CI loguna gitmez.

`daily.yml` taslak PR'da yalnız sentetik test çalıştırır. Varsayılan dala birleşmeden GitHub cron ve ilk dispatch etkin olmaz. Açık repo canlı Vitals işini her koşulda atlar. Gerçek veri işinin tasarlanmış yeri: özel depo, varsayılan dal, korumalı `orba-play-reporting` GitHub ortamı, paket kapsamına bağlı mevcut WIF kimliği. Repo değişkeni `ORBA_PLAY_ENABLE_LIVE=true`; ortam değişkenleri: `ORBA_PLAY_PACKAGE`, `ORBA_PLAY_API_RATE_UNIT`, `ORBA_PLAY_WIF_PROVIDER`, `ORBA_PLAY_REPORTING_SA`, isteğe bağlı `ORBA_PLAY_CSV_DIR` (çalıştırıcının mevcut özel CSV dizini). İş akışı kullanıcı bilgisi veya üretim kimliği oluşturmaz; CSV beslemesi ayarlanmadıysa canlı Vitals olsa bile gate HOLD kalır. Canlı çalıştırma verileri korumalı özel ortamda tutulur.

## Bir sonraki iş paketi: ilk organik deney
1. ORBA etkinlik uyarısı ve doğru paket/yükleme sertifikası çözülmeden hiçbir dosya veya sürüm yayımlama. KRAL AAB'nin paketi ile Cihat 321 taslağı farklıdır.
2. Türkçe mağaza görselinde tek hipotez: ilk başarılı sohbet/özet akışı. Ekran görüntüsü A mevcut, B yalnız ilk görseli değiştirir. Aynı dil, ülke, kanal ve dönem; Google Experiments yeterli gücü göstermeden kazanan yok. CTR ve edinim ayrı, yapay indirme/yorum yok.
3. Aktivasyon = ilk başarılı görev / aynı kohort ilk açılış; D1/D7 = kendi olgun kohorttan geri dönenler / kohort. Yalnız anonim toplu sayım; sohbet, e-posta, satın alma tokenı ve cihaz kimliği saklama. Sinyal akışı: günlük toplu CSV + Vitals → gate → SQLite → sadece gerçek değişiklik/engelde özel insan incelemesi.
4. Ücretli test öncesi tüketici kimliği ve hak doğrulaması ayrı kabul: bekleyen alım hak açmaz, doğrulanmış ilk alım tek hak, geri yükleme/iptal/iade testleri geçmeli. Önce bir aylık Plus hipotezi; tekrarlanan gerçek fayda ve şeffaf fiyat/yenileme/iptal, geçerli istisna yoksa Google Play Billing. Fiyat veya abonelik otomatik açılmaz. Kullanıcı algılı çökme/ANR eşiği aşıldığında optimizasyon önceliği sürüm kalitesine geçer.
5. Üretken yapay zekâ için uygunsuz içerik filtreleme ve uygulama içinden bildirme; gerçek veri akışını kapsayan veri güvenliği ve gizlilik beyanı. Otomatik fiyat, yayımlama, bildirim, yorum ya da kullanıcı edinme mutasyonu yok.

Kaynaklar: [Reporting erişimi](https://developers.google.com/play/developer/reporting/overview), [Crash](https://developers.google.com/play/developer/reporting/reference/rest/v1beta1/vitals.crashrate/query), [ANR](https://developers.google.com/play/developer/reporting/reference/rest/v1beta1/vitals.anrrate/query), [GitHub zamanlayıcı](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule), [Mağaza ölçümü](https://support.google.com/googleplay/android-developer/answer/9859173), [Ödeme politikası](https://support.google.com/googleplay/android-developer/answer/9858738), [AI içerik politikası](https://support.google.com/googleplay/android-developer/answer/13985936).
