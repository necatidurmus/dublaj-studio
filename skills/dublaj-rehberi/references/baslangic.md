# İlk kullanım ve örnek ders

## Studio yoksa

Yerel kaynak paketinde Python 3.11 veya 3.12 ile Windows’ta `start.bat`, Linux’ta `./start.sh` kullanılır. Model seçimi için 0 ve isteğe bağlı indirmeler için hayır yapay zekâ ağırlıklarını atlar; ancak temel Python bağımlılıkları ilk kurulumda internet veya yerel paket önbelleği gerektirir. Çalışan Studio varsa aynı oturumu kullan. Başlatıcı bekleyen işleri de işleyebilir. Deneme veya üretim istenmiyorsa komutu kullanıcı adına çalıştırma.

## Düşük donanım ve GPU bilgisi okunamadığında

GPU belleği okunamadığında cihazın kesinlikle desteklenmediğini söyleme; sürücü/araç görünmüyor veya CPU ortamında olunabilir. Önce **modelsiz yolu** (metin düzenleme, CSV/SRT, mevcut sesleri dinleme, puanlama, not ve miks) sun. Ardından donanıma göre seçenekleri ayır: küçük parti (`1–2`) veya hafif Piper ile yerel çalışma; isteğe bağlı Colab (geçici bulut GPU, özel ZIP yüklemesi gerekir); isteğe bağlı harici API (replik metni ve onaylanırsa örnek ses dış servise gider, sağlayıcı ücretlendirmesi geçerlidir). Seçim tek başına işlem başlatmaz.

## İlk ders · üç replikten yalnız birini değiştir

Kullanıcıya örnek dosyaları erişilebilir bağlantılarla ver. İlk açılışta görünen **Gece seferi** örnek projedir; kullanıcı isterse doğrudan örnek uyarısındaki düğmeyle ilk derse geçebilir veya yeni projeye çıkabilir. Gerçek üç repliklik bir kullanıcı projesini örnek sanma. Mevcut işini değiştirmek istemiyorsa satırları sohbet içinde göster ve dosya açmadan süreleri birlikte hesapla. Arşiv incelemesinde yeni proje yükletme.

1. Dolu taslak varsa **Projeler → Sürüm kaydet** ile koru. **↑ İçe aktar** ile [ilk-sahne.csv](../assets/ilk-sahne.csv) aç. Listede iki karakter ve üç replik görünmeli. CSV’de İngilizce metin (`source_text`) ve Türkçe çeviri metni bulunur; özgün ses dosyası yoktur. Dinleme düğmesinin görünmemesi bu örnekte beklenir. Jüri aşamaları için yalnızca İngilizce metin değil, özgün İngilizce ses de gerekir.
2. İkinci repliğe bak. CSV’de başlangıç 2500 ms ve bitiş 4200 ms. Listedeki saniye karşılıkları 2,5 ile 4,2. Kullanıcıya hedef sürenin nasıl bulunacağını göster. Fark 1700 ms. Sonraki başlangıç 4600 ms olduğundan arada 400 ms boşluk var.
3. **CSV güncelle** ile [duzeltme.csv](../assets/duzeltme.csv) uygula. Sadece üçüncü metin “Hâlâ vaktimiz var.” olmalı. Başlangıç ve bitiş aynı kalır. İkinci dosyayı yeni proje olarak içe aktarmak zaman sütunları eksik olduğu için çalışmaz.
4. Kendi sesini kullanmak isteyen kullanıcıya **Dinle ve düzenle → Mikrofon** veya **Kayıt ekle**, ardından **Kaydı miks için hazırla** adımını göster. Merak ederse karma yönlendirmeyi anlat. **Vox + S3 Pro** seçiliyken ilk satır sakin olduğundan S3, ikincisi yoğun olduğundan Vox, etiketsiz üçüncü satır Vox kullanır. **Üretimi planla** önizlemedir. Gönderme düğmesine basmadan kapat. Etkin proje profili ve oturum kuralları sayıları değiştirebilir.

## Kendi verisine geçiş

- Zamanlı SRT veya UTF-8 CSV yeni proje olarak içe alınır. Asgari CSV başlığı `start_ms,end_ms,text`. Kalıcı bir `cue_id` ekle. Virgül içeren metni çift tırnakla çevrele. `source_text` yazıdır. Dinlenebilir kaynak için **Dinle ve düzenle → Kaynak ses** veya sesli proje gerekir.
- Codex veya Antigravity ile mevcut çeviriyi güncellemek için **CSV ↓** al. Örnek talep “Her cue_id değerini aynen koru. Yalnızca cue_id,target_text sütunlarını UTF-8 CSV olarak ver. Türkçe cümleyi mevcut süreye sığacak biçimde kısalt. Satır birleştirme.” Kullanıcının paylaşım kapsamına uy.
- Güncellemede bilinmeyen veya tekrarlı kimlik, değişmiş zaman ve eksik metni ayrı kontrol et. Kilitli ve kayda bağlı satırlar atlanır. Metni değişen repliğin eski adayları korunur, miks seçimi boşalır.
- Arşiv incelemesinde üretim kontrolleri kapalıdır. **Projeyi indir** ile JSON al. Bu dosyanın seslerin kendisini içermediğini açıkla.
