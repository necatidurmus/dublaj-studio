# Ara sahne ve taşıma

## Sahne kanalları

**Ara sahne / Video ekle** içinde yalnız oyun seslerinden oluşan bir video (MP4, MKV, MOV, WEBM — 4 saate kadar), karışık ses veya hazır konuşma, müzik ve efekt katmanları seçilebilir. Karışık oyun sesi ayrıştırma Bandit v2 (5 dakika üstü videolarda otomatik parçalı çalışır), zaman dosyası eksikliği Whisper işlemi gerektirebilir. Video verildiğinde görüntü akışı kayıpsız saklanır, **Dinle ve düzenle** içinde sahneye senkron önizlenir ve miks tamamlandığında dublajlı ses otomatik olarak videoya birleştirilir (`dubbed.mp4` / `dubbed.mkv`). Modelsiz hazır katman yolunda ayrı **konuşma, müzik ve efekt** katmanlarıyla birlikte bir **zaman dosyası** (SRT, CSV veya JSON) gerekir. Üretimsiz incelemede mevcut sahne verisini kullan.

Beş kanal gördüğünde otomatik olarak 5.1 varsayma. Kanal sırasını kaynaktan doğrula; ayrı `channel-*.wav` dosyaları giriş adlarıyla (ör. `C, L, R, SL, SR`) korunur, çok kanallı `mix-multichannel.wav` dosyası ise standart WAVE_FORMAT_EXTENSIBLE kanal maskesi sırasıyla (`output_order`, ör. `L, R, C, SL, SR`) yazılır. **Sahne miksi** içinde tahmini etiketleri, sonra sorunlu repliği incele. C merkez, L ve R ön, SL ve SR yan, BL ve BR arka konumlardır. LFE konuşma için seçilmez. **Kanal** uyarısı eski kesit veya en güçlü iki kanal arasında 3 dB’den az fark anlamına gelebilir.

**Dinle ve düzenle → Kaynak ve miks → Kaynak kanalı** hangi kaydın kesileceğini, aynı bölümdeki **Çıkış kanalı** ise dublajın mikste hangi kanala yerleşeceğini belirler. Kaynak kanalı veya replik zamanı değiştiğinde **Sahne miksi → Tekrar kes** (veya **İşaretlileri kes**) ile yeniden kesim gerekir. **Çıkış kanalı** değişikliği kesiti değiştirmez, yalnızca miksteki hedef kanalı değiştirir. Kilitli satırlarda ve inceleme modunda **Kaynak ve miks** kontrolleri salt okunurdur; değişiklik için önce kilidi açmak gerekir. **Mikste kullan** altında dublaj, özgün konuşma veya sessizlik seçilebilir. **Ön miks** yaklaşık bir dinleme sağlar. Tam miksi dışa aktarmak ayrıca işlem başlatır. Stereo önizlemeyi ve ZIP’teki kanal dosyalarını ayrı anlat.

## Proje ve Colab

**Projeler → Sürüm kaydet** cihazdaki ses bağlantılarını korur. **Projeyi indir** JSON verir. **Projeler → Seslerle indir** sesler, notlar, referanslar ve alternatiflerle özel ZIP üretir. **İşler** altındaki çıktı ZIP’i farklı amaçlıdır. Yalnız bir JSON varsa özgün sesleri içerdiğini varsayma.

Colab için kaynak paketini ve özel ZIP’i ayır. Kullanıcı yükleme istemediyse yerelde kal. Defterde 1 kurulum, 2 özel paket, 3 dinleme, 4 puan ve notlar, 5 isteğe bağlı modeller, 6 plan, 7 üretim, 8 jüri, 9 özel paketi indirmedir. Dinleme için model indirme listesi boş kalabilir. Puanı kaydetmek için doğru replik ve aday numarasını kontrol edip KAYDET seçilir. Yeni sürümü **Projeler → Paketi aç** ile geri al. Oturum geçicidir. Defter çıktıları ses içerebilir.

## Komut satırında öğretme

Arayüzsüz çalışan kullanıcıya kuruluysa `dublaj plan proje.json --mode marked` ile planı okumayı göster. `total` aday, `synthesis_calls` sentez, `remote_calls` uzak çağrı, `reference_calls` örnek paylaşan çağrı sayısıdır. Birbirine eklenmezler. `fill` eksikleri, `next` puan kurallarını, `marked` işaretlileri, `mix` mevcut seçimleri ele alır. Komutu açıklamak ile çalıştırmak ayrı taleplerdir.
