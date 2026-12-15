# Replik inceleme

## Kaynak ve zamanlama

Listeden mevcut özgün sesi ve alternatifleri karşılaştır. **Dalga formu** içinde **Kaynak**, **Dublaj** ve varsa **Ön miks** kullan. İlk olarak aynı hecenin nerede başladığına, sonra son hecenin kesilip kesilmediğine bak. Görsel karşılaştırmada dinlenen aday ile mikste seçili aday farklı olabilir. **Uygulayınca mikste kullan** seçimi değiştirir.

Pencere farkı altyazı sınırına, kaynak farkı özgün konuşmanın ölçülen sınırına göredir. Pozitif değer geç, negatif değer erken demektir. Kaynak enerjisi tahmini gürültüden etkilenebilir. Giriş +240 ms ve bitiş +250 ms ise yaklaşık ortak gecikme olabilir. Giriş +10 ms ve bitiş +450 ms ise yalnız kaydırmak ilk heceyi erkene çeker. Önce metin uzunluğu, sessizlik ve söyleyiş hızını incele. Örtüşme iki karakterin bilinçli eşzamanlı konuşması olabilir.

**Sapma >100 ms** son ölçümlerle çalışır. Her iki fark da eksikse “uygun” sonucu çıkarma. **Çakışma** komşu zaman aralıklarından da gelebilir. Sıralama mikste seçili aday içindir. Kilitli kaydın dalga formu salt okunur.

## Ses profili ve karakter

**Ses ayarları → Dublaj modu** içinde referanssız, yalnızca ses referansı, örnek ve dökümü veya ikisi birlikte seçilir. İzinli temiz WAV’ın en çok 10 saniyelik kısmını seç. Örnekte duyulan sözleri döküme aynen yaz. Üslup etiketleri ayrı ayardır. Karma modda **Sakin · S3 Pro** ve **Yoğun · Vox** satır seçimini göster. Genel metin içeriği tek başına duygu etiketi sayılmaz.

**Karakterler** içinde özgün konuşmacıyı tanıtan kesit ile Türkçe Vox profili ayrıdır. **Adla eşleştir** model kullanmaz. **Sesle analiz et** yerel modelleri çalıştırır. Tek referans veya iki kartın yakın çıkması durumunda öneriyi elle incele. Benzerlik yüzdesiyle doğruluk olasılığını karıştırma. Elle atanan, kayıtlı ve kilitli satırlar korunur.

Kendi sesini kullanmak isteyenlere **Dinle ve düzenle → Mikrofon** veya **Kayıt ekle**, ardından **Kaydı miks için hazırla** yolunu göster. **Kaynak ses** karşılaştırma içindir. RVC seçeneği için yerel Applio, uygun ses modeli ve kullanılabilir kayıt gerekir. **Dönüştür** işlem başlatır. Sonucu dinlemek ve **Bu sürümü ata** ayrı kararlardır.

## Puan ve yeni tur

**Dinle ve düzenle** içinde adayı seç. **Puanım**, **Anı işaretle**, **Dinleme notu** ve **Yeni aday** alanlarını göster. Örnek not “820 ms’de son hece müziğin altında kalıyor.” **Mikste kullan** seçim yapar, **Onayla ve kilitle** sonraki değişiklikleri sınırlar. **Notlarla işaretle** toplu plan için hazırlık yapar. Notlar takip içindir. Ses sağlayıcısının her notu seslendireceğini veya uygulayacağını söyleme.

**Oturum kuralları** altında puan kaynağı ile kabul puanını ayır. Örneğin ikinci tur sonunda 70 altına dört aday için Tur 2, Alt 0, Üst 70, Adet 4 girilir. Çakışan mevcut kuralı düzenle. 69 girer, 70 girmez. Kabul puanı 80 ise 70–79 aralığı başka kural yoksa incelemeye kalabilir. **Sonraki tur** güncel üretim ayarlarına uyan ve reddedilmemiş adayların en iyi geçerli puanına bakar. Seçili adayın düşük olması tek başına yeterli değildir. Puansız mevcut aday sıfır sayılmaz. Satır ve iş sınırlarına bak. **Seçilenleri yenile** elle işaretlenenleri planlar.

## Jüri

**Jüri · EN → TR** içinde kaynak, ön eleme ve finali ayır. **Ön kontrol** dosyaları sayar. **Analizi başlat** ayrı bir işlemdir. İngilizce özgün ses yoksa metin tek başına yetmez. Whisper döküm, Praat konuşma özellikleri, emotion2vec ve audEERING duygu, CAM++, ECAPA-TDNN ve WavLM-SV konuşmacı karşılaştırması içindir. MOSS finalistleri değerlendirir. Parti üst sınırı 1, 2, 4, 8 veya 16 olabilir. Bellek ve klip süresi gerçek sayıyı etkiler. Jüri sonucu otomatik onay değildir. Yeni rapordaki ses ve zamanların güncel replikle uyuştuğunu kontrol et.
