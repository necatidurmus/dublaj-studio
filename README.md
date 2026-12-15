# Dublaj Studio

Replikleri zaman kodlarıyla içe aktar, kaynakla alternatif sesleri karşılaştır, puanla ve seçtiklerini yeni bir tura gönder. Tarayıcı arayüzü, komut satırı ve Codex skill’i aynı proje biçimini kullanır.

**Açık kaynak beta sürümü (`v0.1.0-beta`).** Windows ve Linux için başlatıcılar ve CI iş akışı bulunuyor. Linux x86_64 ve Python 3.11–3.12 üzerinde sentetik PCM16 WAV ve yerel sahte sağlayıcılarla kapsamlı doğrulamadan geçti; gerçek NVIDIA GPU model çıkarımı (VoxCPM2, MOSS, Whisper, Bandit v2, Jüri), ücretli API bağlantıları, canlı mikrofon kaydı, Windows/macOS masaüstü çalışma zamanı ve canlı Google Colab yürütmesi henüz bağımsız kabul testinden geçmemiştir. Kaynak dağıtımında sesler, oyun verileri ve model ağırlıkları bulunmaz.

## Kurulum

Python 3.11 veya 3.12 ile Linux’ta `./start.sh`, Windows’ta `start.bat` kullan. İlk açılışta kurulum menüsü gelir. Kurulumu yeniden yapılandırmak için kaynak dizininde `python install.py` çalıştır. **0** ile model indirmeden başlayabilirsin. Whisper, ajan bağlantısı ve model seçimleri isteğe bağlıdır. Ağ ve disk kullanımı seçime bağlıdır. Kurulum, Vox, MOSS ve Whisper için ayrı Python ortamları hazırlar. MOSS için sabitlenmiş harici bir kod paketi kurulur. Whisper seçilen ağırlığı ilk kullanımda indirebilir.

Ana ortamı Linux’ta `source .venv/bin/activate`, Windows Komut İstemi’nde `.venv\Scripts\activate.bat` ile etkinleştir. Aşağıdaki komutlar kaynak klasöründe bu ortamı kullanır.

| Komut | İşlev |
| --- | --- |
| `python -m dublaj studio --open` | Tarayıcıda yerel Studio’yu açar. Varsayılan adres 127.0.0.1 ve port 8766. Bekleyen işler varsa işçi çalıştırır. |
| `python -m dublaj studio --inspect proje.json --open --port 8768` | Arşiv incelemesi açar. Üretim, çeviri, dönüşüm, yeni ses yükleme ve kuyruk işlemleri kapalıdır. Ayrı port tarayıcı taslaklarını ayırır. |
| `python -m dublaj doctor` | Kurulum ve servis değişkenlerinin varlığını bildirir. Canlı bağlantı kontrolü yapmaz. |
| `python -m dublaj models` | Ağırlık kataloğunu, boyutları ve kaynakları gösterir. |
| `python -m dublaj plan proje.json --mode marked` | Yeni ses üretmeden seçilenlerin planını JSON olarak verir. |

## Model yöneticisi ve sahne hazırlama

**Modeller** paneli, ağırlıkların dosya durumunu, kurulum ortamlarını ve boş disk alanını gösterir. NVIDIA sürücüsünün `nvidia-smi` aracı kullanılabiliyorsa toplam ve boş VRAM ile MOSS 4B veya 8B için bir tahmin de gösterilir. **Final ayarına uygula** modeli seçer ve otomatik bellek modunu açar. Ekran kartı seçimini değiştirmez. Gerçek parti boyutu işlem sırasında kullanılabilir belleğe göre hesaplanır. Bu ekran modelleri başlatmaz ve çalışabilirlik garantisi vermez.

Kaynak dağıtımında **Kur ve indir** onaylandıktan sonra ilgili ortam ve bağımlılıklar kurulur. Vox, MOSS 4B, MOSS 8B ve tam jüri paketi için model dosyaları da alınır. Whisper sahne zamanlama ortamında ağırlık ilk kullanımda indirilebilir. Kısmi jüri kurulumu için `python install.py` menüsünü kullan. Bandit v2 harici ortam gerektirir. Eski bir kurulumda yeni dosya yükleme desteği için proje bağımlılıklarını da güncelle.

**Ara sahne / Video ekle** yerel Studio sunucusunda yalnız oyun seslerinden oluşan video dosyalarını (`MP4`, `MKV`, `MOV`, `WEBM` — 4 saate kadar), tek bir çok kanallı ses dosyasını veya kanal adlarıyla kaydedilmiş mono WAV dosyalarını kabul eder. Video verilirse görüntü akışı kayıpsız saklanır (`-c:v copy`), **Dinle ve düzenle** içinde sahneye senkron önizlenir ve miks bitince dublajlı ses otomatik olarak videoya birleştirilir (`dubbed.mp4` / `dubbed.mkv`). **Hazır konuşma, müzik ve efektler** modunda üç ayrı girdi grubu ver. Zamanlar için SRT, CSV veya proje JSON ekleyebilirsin. Hazır katmanlar ve zaman dosyası birlikte verilirse Bandit ve Whisper gerekmez. Dosyalar ayrıştırıldıktan sonra **Projeyi aç** veya **Proje JSON indir** seçeneklerini kullan. Sesler ve video kaynağı yerel arşivde durur. Başka cihaza taşıma için özel proje paketini kullan.

## AI Rehberi ile öğren

Proje başlığının yanındaki **AI Rehberi** düğmesini aç. Panel, projenin son ölçümlerine göre bir konu önerir. Başka bir konu seçebilir, ilgili ekrana geçebilir veya **İstemi kopyala** ile Codex’e bir ders isteği götürebilirsin. Bu panel yerel kurallarla çalışır. Dışarıya kendiliğinden mesaj göndermez. Kopyalanacak metni önceden görebilirsin. Proje başlığı, karakter adları, replikler, sesler ve kişisel notlar isteme eklenmez.

- [Dublaj Studio Rehberi](skills/dublaj-rehberi/SKILL.md) adım adım öğretir. Örnek istek “`$dublaj-rehberi` ile bana zamanlamayı ilk sahneden başlayarak öğret. Ses üretme.”
- [Dublaj Studio işlem skill’i](skills/dublaj-studio/SKILL.md) doğrudan istenen işlemleri yürütür. Örnek istek “`$dublaj-studio` ile proje.json dosyasındaki işaretli replikleri planla ve uzak çağrı sayısını söyle.”

Rehber için `skills/dublaj-rehberi` klasörünün tamamını Codex'in skills dizinine kopyala veya oraya bağla. Varsayılan hedef Linux’ta `~/.codex/skills/dublaj-rehberi`, Windows’ta `%USERPROFILE%\.codex\skills\dublaj-rehberi`. CODEX_HOME ayarlıysa onun altındaki skills dizinini kullan. Yeni sohbet açtığında listede görünmüyorsa Codex’i yeniden başlat.

İlk alıştırma için açık taslağı sürüm olarak kaydet. [Örnek sahneyi](skills/dublaj-rehberi/assets/ilk-sahne.csv) **↑ İçe aktar** ile yükle. Ardından [tek satırlık düzeltmeyi](skills/dublaj-rehberi/assets/duzeltme.csv) **CSV güncelle** ile uygula. Üçüncü repliğin metni değişirken süreleri korunur. Bu çalışmada ses, API anahtarı veya model gerekmez.

## Projeler ve sürümler

**Projeler → Sürüm kaydet** ile çalışma durumuna bir not ekle. Aynı başlıklı projeleri kısa kimliğinden ayırt edebilirsin. **Aç** kayıtlı sürümü taslağa getirir. **Kopyasını aç** yeni proje kimliği verir. Replik kimlikleri, notlar, puanlar, alternatifler, onaylar ve miks kararları korunur. Yeni proje, içe aktarma, sürüm, özel paket, sahne/video veya iş sonucu açmadan ve karakterleri uygulamadan önce dolu taslağın bir koruma sürümü otomatik saklanır (koruma kaydı başarısızsa açık taslak değişmez). Normal taslak kaydı çoklu sekme revizyon korumasıyla ayrı çalışır.

Yerel sürümler ve karakter kartları DUBLAJ_HOME içindeki `workspace.sqlite3` dosyasında bulunur. Seslere içerik özetleriyle bağlanırlar. Başka cihaza geçerken **Seslerle indir** ve **Paketi aç** kullan. Özel ZIP, bir projenin etkin kopyasını, o projede saklanan ses profillerini, özgün kesitleri, tüm adayları, kişisel notları ve sahne kanallarını taşır. Diğer sürümler ve karakter kütüphanesi cihazda kalır. Özel ZIP'i herkese açık bir depoya koyma. Büyük projelerde tarayıcı belleği sınırlıysa `pack` ve `unpack` komutlarını kullan.

## Karakterler ve konuşmacı önerileri

1. Vox veya karma motoru seç. Ses profilini hazırla. **Karakterler** ekranında karakter adını, varsa diğer adlarını ve sağlayıcıya ait S3 ses kimliğini kaydet. Karakter kartı o anki profilin bir kopyasıdır. Sonraki profil değişikliklerinde ayrı kart oluştur.
2. Kaynakla Türkçe konuşmacı farklıysa tanıma örneği için net bir özgün kesit seç. Tanıma örneği yalnız eşleştirmede kullanılır. Seçilmezse karttaki ses referansı veya örnek konuşma kullanılır. Farklı bir aktörün dublaj profili kaynak sesini güvenilir biçimde tanımayabilir.
3. İlgili kartları seç. **Adla eşleştir** kayıtlı adları ve takma adları karşılaştırır. **Sesle analiz et** yalnız seçtiğin yerel konuşmacı modellerini çalıştırır. Jüri panelinden CAM++, ECAPA-TDNN ve WavLM-SV seçimini değiştirebilirsin. Ses için her seçilen kartın bir örneği gerekir. Aynı anda en fazla 100 kart seçilebilir.
4. Özgün kesiti dinle. Benzerlik, seçili modellerin ortalama kosinüs benzerliğidir. Fark, en iyi iki kart arasındaki açıklıktır. Bunlar olasılık değildir. Tek kart, yakın sonuç, düşük benzerlik veya adla çelişki otomatik toplu seçime girmez. Eşikleri geçen önerileri tek düğmeyle seçebilir, satır satır değiştirebilirsin.
5. **Atamayı uygula** seçilen satırlara ad ve Vox profilini kopyalar. S3 kimliği aynı sağlayıcı için uygulanır. Kilitli, elle ses atanmış, kayda bağlı, özgün veya sessiz satırlar korunur. Eski adaylar silinmez. Değişen profil yeni üretim planını etkileyebilir. İşlem sentez başlatmaz.

```sh
python -m dublaj snapshot proje.json --label "İlk düzenleme"
python -m dublaj versions
python -m dublaj restore SURUM_ID geri.json
python -m dublaj character proje.json --name Deniz --alias D --profile default --original-cue SATIR_ID
python -m dublaj characters
python -m dublaj cast proje.json --character KART_1 --character KART_2 --marked
python -m dublaj cast proje.json --character KART_1 --character KART_2 --audio --marked
python -m dublaj assign proje.json dagitim.json --input secimler.json --marked
```

`secimler.json` dosyasının biçimi `{"SATIR_ID":"KART_1"}` şeklindedir. Öneriler ve uygulama ayrı adımlardır. Komutlar için aynı DUBLAJ_HOME dizinini kullan.

## Yinelenen replikler

**Oturum kuralları** altındaki ham ses paylaşımı başlangıçta kapalıdır. İstersen planda ve yürütmede `--reuse-identical` kullan. Sadece `fill` modunda aynı konuşmacı, metin, ses ayarı, yoğunluk, etiket ve aday sayısı olan yeni satırlar aynı ham kayıtları kullanır. Her aday sırası ayrı tutulur. Mevcut adaylar, kayıtlar, repliğe özel yönergeler, işaretliler ve yeni turlar kapsam dışıdır. Her zaman penceresi için ayrı süre uyumu, teknik puan ve aday kimliği hesaplanır.

`total` yerleştirilecek adayları, `synthesis_calls` planlanan sentezleri, `reused` paylaşılan ham kayıt sayısını gösterir. `remote_calls` uzak çağrıların üst sınırıdır. Tekrar kullanılacak asıl kayıt eksikse işlem durur. Ayarlar uyuşmadan yeni ücretli istek yapılmaz.

## Colab ve arayüzsüz çalışma

[Colab defterini](notebooks/Dublaj-Studio-Colab.ipynb) Colab'da aç. Güvendiğin `Dublaj-Studio-Yerel.zip` kaynak paketini ve `project-private.zip` özel projesini ayrı yükle. Defterdeki dosya yollarını kontrol et. Kurulum hücresi temel Python ortamını hazırlar. Model kurulum listesini boş bırakarak kayıtları dinleyebilir, adaylara puan ve not verebilir, işaretleme yapabilirsin.

Defter aynı skill komutlarını kullanır. Model kurulumu, sentez ve jüri yürütmesi kullanıcı seçimine bağlıdır. Oturumda API anahtarını yalnızca gizli isteme gir. Jüri için `jury`, finale geçtiğinde ek olarak `moss8` veya `moss4` kur. Projenin mevcut motoru ve oturum kuralları kullanılır. Her çalışma yeni bir sürüm oluşturur. `studio.history` önceki yerel yolları gösterir. Oturum kapanmadan son hücreden özel paketi indir. Ses çıktıları kaydedilmiş defterin içinde kalabilir. Özel defterleri paylaşma.

## Dalga formu ve kalite kontrol

1. Genel çizelgede bir repliğe veya satırdaki **Dalga formu** düğmesine tıkla. **+** ve **−** ile yakınlaş veya uzaklaş. Kaydırıcı görünen zaman aralığını taşır. Kırmızı çizgi, zaman sapması veya çakışma olduğunu gösterir.
2. **Kaynak** ile orijinali, **Dublaj** ile seçilen adayı dinle. Farklı adaylar arasında geçiş mevcut miks seçimini korur. Adayı değiştirmek için **Uygulayınca mikste kullan** seçeneğini işaretle. Reddedilen veya eski metne ait kayıtlar yalnızca dinlenebilir.
3. Kenarları sürükleyerek giriş veya bitişi düzenle. Aralığın ortasını sürükleyerek iki sınırı birlikte taşı. Normal adım 10 ms, Shift ile 1 ms. Sayısal kutular da kullanılabilir. Başlangıç komşu repliklerin başlangıç sırasını geçemez. Kilitli ve inceleme modundaki replikler bu editörde salt okunurdur.
4. Ara sahnede **Ön miks** seçili repliği ve tek çıkış kanalının müzik ve efektlerini dinletir. Çalma sırasında düzeyleri ayarlayabilirsin. Bu kısa önizleme tarayıcıda yaklaşık düzey eşleme kullanır. Tüm kanalların yerleşimi, komşu replikler, otomatik hız ayarı ve nihai ses seviyesi için tam sahne miksini incele.
5. **Uygula** değişiklikleri taslağa alır. Ara sahnede değişen kaynak ve zamanlar için yalnızca o replik yeniden kesilir. Müzik ve efekt düzeyleri tüm sahneye uygulanır. **Kapat** değişiklikleri bırakır. **Geri al** en son uygulanan düzenlemeyi geri yükler. Bağımsız replik projelerinde zaman değişikliği yalnızca hedef pencereyi değiştirir.
6. Kalite özeti oturumun puan kaynağını ve kabul eşiğini kullanır. Geçerli seçili adaylar arasındaki ortalamayı ve kabul sayısını gösterir. Puansızlar ortalamaya girmez. Sapma filtresinde kaynağa göre fark, yoksa pencereye göre fark kullanılır. 100 ms üzeri giriş veya çıkış sapması ve çakışmalar ayrı listelenir. Ölçümler son analizden gelir. Eşik altı, puansız, karakter, elenen ve kanal filtreleriyle listeyi daraltıp **Filtreyi seç** ile toplu işlem planlayabilirsin.

## Vox ve S3 Pro

Studio’da yeni proje **Vox + S3 Pro** seçili açılır. Genel JSON, CLI ve eski projeler sağlayıcı belirtmezse yerel Vox kullanır. CLI’da `--hybrid` ile karma planı seç. S3 için ilk seçenek OpenRouter, diğer seçenek doğrudan Fish Audio. Tamamen yerel çalışmak istersen motoru VoxCPM2 olarak seç.

| Satır | Hibrit modun seçimi |
| --- | --- |
| Yoğun, acı, panik, öfke veya bağırma | Yerel VoxCPM2 |
| Sakin, yumuşak, nötr veya rahat | Fish Audio S3 Pro |
| Bilinmeyen, üslupsuz veya kararsız | Yerel VoxCPM2 |
| Kendi kaydın veya kilitli aday | Kayıt kullanılır veya seçim korunur |

Satırdaki yoğunluk menüsü otomatik kararı geçersiz kılar. Otomatik seçim, üslup alanındaki Türkçe ve İngilizce anahtar kelimelere bakar. İki grup da bulunursa yoğun olan önceliklidir. Ses dinleyerek kendiliğinden duygu sınıflandırması yapmaz. Etiket anahtarı Vox’a üslubun iletilmesini denetler. S3’e sade replik gider. Vox profili ve S3 ses kimliği ayrıdır.

S3 model adları önceki çalışmalardaki `fish-audio/s3-pro:free` ve `s3-pro-free` değerleriyle başlar. Bunları hesabına göre değiştirebilirsin. Erişilebilirlik ve ücret doğrulanmadı. `free` ibaresi sıfır maliyet garantisi vermez. Plan her motorun aday sayısını, uzak çağrı üst sınırını ve hedef satırları gösterir. Bir bağlantı eksikse otomatik sağlayıcı değişimi yapılmaz.

Vox profilleri referanssız, ses referanslı, örnek ve dökümlü veya ikisi birlikte kullanılabilir. PCM16 WAV içinden başlangıcı ve en fazla 10 saniyelik süreyi seç. Örnek metnini kesitle eşleştir. OpenRouter’da S3 için örnek ve döküm paylaşımı ayrıca seçilip onaylanabilir. Kaynak klipler ve kişisel notlar otomatik aktarılmaz. Sadece kullanım iznin olan sesleri kullan.

## Metin, dinleme ve yeni turlar

1. SRT, CSV veya proje JSON’u aç. Örneği [scene.csv](examples/scene.csv) içinde bulabilirsin. Zamanlar milisaniye, metin kodlaması UTF-8. CSV için virgül veya noktalı virgül kullanılabilir.
2. Antigravity ya da Codex için CSV dışa aktar. Kalıcı `cue_id` değerini koru. Çeviri dönüşü için `cue_id,target_text` yeterlidir. Tam tablo gönderirsen başlangıç ve bitiş değişmemeli. **CSV güncelle** kilitli satırları ve kendi kayıtlarını korur. İlk içe aktarmada gerekli alanlar `start_ms,end_ms,text`. İsteğe bağlı alanlar `speaker,source_text,voice,style,intensity,s3_voice`. Yoğunluk değerleri `auto`, `calm`, `intense`.
3. **Dinle ve düzenle** ekranında kaynağı ve adayları sırayla dinle. Kişisel puan, not anı, sorun etiketi, not ve çözüm durumunu kaydet. Adayı seçebilir, reddedebilir veya kilitleyebilirsin. **Notlarım** ayrı bir özel CSV indirir. Mikrofon veya kayıt ekleme, dosyayı yerel ses deposuna ekler. RVC için yapılandırılmış model gerekir.
4. Aday sayısını, Vox adımını, CFG’yi, hızı ve üslubu ayarla. Bir repliği tekrar planla veya birden fazlasını işaretle. Tekli ve ortak notlar yeni adayın geçmişine kaydedilir. Üslubu değiştirmek için ilgili alanı düzenle. Notlar otomatik olarak seslendirilmez.
5. **Sonraki tur** tek tur planlar. En iyi reddedilmemiş adayın seçtiğin puanını kullanır. Kişisel, teknik ve model puanları ayrıdır. Puanı olmayan adaylar tahminle puanlanmaz. Örneğin `after=2, low=0, below=70, count=4` ikinci turdan sonra 70 altında dört ek aday ister. Alt sınır dahil, üst sınır hariçtir. Kabul eşiği önce uygulanır. Elle işaretleme puan eşiğini aşabilir. Kilit, aynı ayarlar için aday sınırı ve iş başına toplam sınır korunur.
6. **Seçilileri miksle** yeni sentez istemez. Eksik ses rapora girer. Miks 48 kHz mono PCM16 olarak yazılır. İşleme kayan noktalıdır. Uzun kayıt zorla kesilmez. Pencere giriş ve bitiş farkı ile kaynak sese göre fark ayrı hesaplanır. Pozitif değer geç, negatif değer erken demektir. Enerji tabanlı sınırlar müzikte yanıltıcı olabilir. Teknik puan süre ve hız uyumunu ifade eder. Dinleyerek onay ver.

## Listeden dinleme ve sıralama

Replik kartında kaynak varsa **Orijinal**, üretilen her kayıt için **Aday** düğmesi görünür. Projedeki `source_language` değeri `en` ise orijinal ses EN olarak işaretlenir. Dinleme, miksteki seçimi değiştirmez. Adayın yanındaki ✓ işareti miks seçimini gösterir. **Adayı incele** ile dinlediğin kayda puan verebilirsin.

**Alternatifli** filtresi birden çok aday bulunan replikleri gösterir. Sıralama tüm filtrelenmiş listeye, sayfalama öncesinde uygulanır. Proje içindeki sıra, zaman kodları ve işaretler korunur. Puan ve sapmalar seçilen adaya aittir. Giriş ve bitiş sapması mutlak değere göre sıralanır. Kaynak farkı eksikse pencere farkı kullanılır. Eksik değerler sona gider.

## Ara sahne incelemesi

`python -m dublaj studio --inspect proje.json --scenes sahneler.json --open-scenes` komutu ayrı inceleme sayfasını açar. Aynı dizin bağlıyken replik sayfasındaki **Ara sahneler** bağlantısı da kullanılabilir. Görev ve konuşmacı araması, durum filtresi, tam sahne dinleme, aynı zaman konumunda dil değiştirme, tek repliği döngüye alma ve önceki adayları dinleme desteklenir. Sahnenin, her repliğin ve alternatiflerinin notları ayrı tutulur. Değerlendirmeler yerel `scene-feedback.sqlite` dosyasına kaydedilir ve JSON olarak indirilebilir. Ses dosyaları değiştirilmez.

Sahne dizini UTF-8 JSON biçimindedir. [Veri modeli](dublaj/scenes.py) alanları tanımlar. `library` arşivin sabit kimliğidir. `scenes` dizisindeki her sahne için `key`, `mission`, `name`, `duration`, `en`, `tr` ve `turns` gerekir. Sahnenin `en` ve `tr` alanları iki tam MP3 dosyasının SHA-256 özetleridir. Repliklerin `id`, `speaker`, `start`, `end`, `en` ve `tr` alanları kimlik, konuşmacı, sahne içi saniye ve iki dilde metin içerir. İsteğe bağlı `alternatives` dizisi her aday için `audio` özeti ve `label` bilgisi taşır. MP3 dosyalarını `DUBLAJ_HOME/scenes/<özet>.mp3`, adayları `DUBLAJ_HOME/takes/<özet>.wav` olarak sakla. Aynı kütüphane ve replik kimliklerini farklı içerikler için tekrar kullanma.

## Komut satırı ve ajanlar

Aşağıdaki işlemler birbirinden bağımsız örneklerdir. İşlem türüne göre kaynak dosya, model, servis veya ses deposu gerekir.

```sh
python -m dublaj plan examples/scene.csv --hybrid --mode fill
python -m dublaj profile metin.csv proje.json --reference ses.wav --prompt ornek.wav --transcript "Örnek sözler" --length-ms 10000 --tagged
python -m dublaj csv proje.json metinler.csv
python -m dublaj merge proje.json yeni.json --input ceviri.csv
python -m dublaj review proje.json notlu.json --cue SATIR --candidate ADAY --rating 68 --note "Son hece erken" --action mark --count 3 --intensity intense
python -m dublaj feedback notlu.json ozel-notlar.csv
python -m dublaj scores proje.json puanli.json --input puanlar.csv
python -m dublaj pack proje.json ozel-proje.zip
python -m dublaj unpack ozel-proje.zip geri.json
```

`plan` ve `render` aynı modları kabul eder. `fill` eksikleri tamamlar, `marked` işaretlenenleri, `next` tur kurallarını, `mix` eldeki seçimleri işler. `render` gerçek üretimi başlatır ve yeni bir klasör alır. Uzak ses çağrısı için `--max-calls N`, örnek aktarımı için ayrıca `--allow-reference` gerekir. Yarım kalan iş aynı proje ve ayarlarla aynı dizinde devam edebilir. Sağlayıcı yanıtı kaydedilmeden kesilirse tekrarda yeniden ücret doğabilir.

- `split sahne.mp4 zaman.srt bolum` FFmpeg ile kaynak parçalarını çıkarır. `--center` merkez kanalı olan içerik, `--merge` yakın replikler içindir. `transcribe sahne.mp4 bolum --language tr` Whisper ile zamanı çıkarır.
- `analyze clips --model moss8 --cap 16 --precision auto --score` MOSS notlarını ve ayrıştırılabilen puanları JSONL olarak yazar. MOSS 4B için `moss4` seç. Bellek ve klip süresiyle 1, 2, 4, 8 veya 16 adaylık grup seçilir. Bellek yetmezse grup küçülür. Otomatik hassasiyet bir tahmindir. `native` veya `nf4` seçilebilir. Sonuçlar dosya özetiyle eşleşir. CSV puanlarında `cue_id,take_id,sha256,score` kullan.
- `take kayit.wav` yerel kayıt kimliği verir. `rvc kayit.wav donusum.wav --model SES` Applio’yu ayrı süreçte çağırır. `translate proje.json yeni.json --target Türkçe --max-calls 1` yapılandırılan metin modeline çağrı yapar. Bir metin çağrısına en çok 20 replik girer.
- [Codex skill’i](skills/dublaj-studio/SKILL.md) için skill klasörünü Codex skills dizinine bağla veya kopyala. Kopyada gerekirse `DUBLAJ_STUDIO_ROOT` ve `DUBLAJ_PYTHON` ayarla. `mcp` varsayılan olarak ses üretim aracı sunmaz. `mcp --allow-render` kuyruk aracını açar. Bunun için işçi gerekir.
- `studio --workers 0` ve ayrı `worker` süreçleri aynı yerel SQLite kuyruğunu paylaşır. Aynı GPU için ağır aşamalar dosya kilidiyle sıraya girer. Yerel API yolları `/docs` altında. İş gönderiminde `X-Max-Calls` ile çağrı sınırı, gerekirse `X-Allow-Reference` ile referans aktarımı yetkisi verilir.

## Ayarlar ve dosyalar

| Ortam değişkenleri | Kullanım |
| --- | --- |
| DUBLAJ_HOME, DUBLAJ_MODELS | Varsayılan yerel veri dizini `~/.dublaj`, ağırlıklar altındaki `models` klasörü |
| DUBLAJ_VOX, DUBLAJ_VOX_PYTHON, DUBLAJ_ASR_PYTHON, DUBLAJ_MOSS_PYTHON | İsteğe bağlı yerel yollar |
| DUBLAJ_OPENROUTER_KEY, DUBLAJ_FISH_KEY, DUBLAJ_ELEVENLABS_KEY | Sağlayıcıya özel anahtarlar |
| DUBLAJ_TTS_URL, DUBLAJ_TTS_MODEL, DUBLAJ_TTS_KEY | Özel WAV servisi için tam uç nokta, model ve anahtar |
| DUBLAJ_LLM_URL, DUBLAJ_LLM_MODEL, DUBLAJ_LLM_KEY | Sohbet uyumlu yerel veya uzak metin modelinin tam uç noktası ve ayarları |
| DUBLAJ_APPLIO, DUBLAJ_RVC_PYTHON, DUBLAJ_RVC_MODELS | Applio klasörü, yorumlayıcı ve güvenilir .pth dosyalarının dizini. Aynı adlı .index isteğe bağlıdır. |

Proje JSON’u ses dosyalarının kimliklerini taşır. **Özel taşıma paketi** olan `pack` hem sesleri hem referansları hem de notları içerir. Üretim çıktısı `bundle.zip` seçilen sesleri, miksi, metinleri ve raporu içerir. İçeriğini kontrol etmeden paylaşma. Kaynak lisansı [MIT](LICENSE). Harici kod, veri kümeleri, ağırlıklar ve sağlayıcılar kendi koşullarına tabidir.

## İngilizce kaynak ve Türkçe aday jürisi

`python install.py` menüsünden isteğe bağlı EN/TR jüri paketini seç. Paket .venv-jury ortamını kurar, Whisper large-v3, Emotion2Vec+ Large, audEERING, WavLM-SV, ECAPA-TDNN, CAM++ ve ilgili Seed-VC kodunu indirir. Son aşama için ayrıca MOSS 8B veya 4B seç. Her modelin ve kodun kendi kullanım koşullarını incele. Ağırlıklar bu depoya dahil edilmez.

İngilizce sesleri `source` alanlarına bağlı bir proje ve aynı yerel ses arşivi gerekir. Her komut yeni bir çıktı dizini bekler. Örneklerde ilk iki komut ara inceleme içindir. Son komut eksik aşamaları tamamlar ve önbellekteki ölçümleri kullanır.

```sh
dublaj jury proje.json kaynak --phase source
dublaj jury adayli-proje.json eleme --phase screen
dublaj jury adayli-proje.json sonuc --phase final --model moss8 --cap 16
```

- **source** aşaması her açık İngilizce kayda Whisper dökümü ve kelime zamanları, Praat perde ve enerji eğrileri, duygu dağılımı, uyarılma, baskınlık, duygu yönü ve üç konuşmacı modeliyle ses profili çıkarır. Mevcut altyazıyı korur.
- **screen** aşaması Türkçe adayları sırayla süre ve ses seviyesi, Whisper metin doğruluğu, ses kimliği ve duygu benzerliğine göre eler. Özgün kayda göre giriş ve çıkış farklarını milisaniye olarak raporlar. Pozitif değer gecikmedir. Her konuşmacı için kendisine ait profil referansı veya en fazla 12 kaynak örneği kullanılır. Tek konuşmacıda rakip farkı ölçülmez.
- **final** aşamasında MOSS yalnızca finalist Türkçe sesi dinler. İngilizce performans bilgileri metin ve sayısal profil olarak iletilir. Normal replik başına en çok iki farklı ses, `--scope cutscene` ile üç ses değerlendirilir. Ara sahnede replik sonunu aşan konuşma elenir. `--top-k 1` ile `--top-k 16` arasında seçim yapılabilir. `--marked` yalnız işaretlileri ve onların konuşmacılarını kapsar. Kilitli replikler atlanır. Bağımsız `analyze` komutu klasördeki tüm WAV dosyalarını elemesiz işler.
- **Puanlama** için ön puan %44 oyunculuk, %30 ses kimliği, %26 süre ve metin uyumu üzerinden hesaplanır. Perde ve enerji farkları puanı düşürür. Son puanın %55'i MOSS, %45'i ön puandır. Elenenlere ve geçersiz MOSS yanıtlarına son puan verilmez. Eşikler otomatik gevşetilmez.

`report.json` kaynak profillerini, nedenleri ve sıralamayı içerir. `project.json` inceleme için açılabilen ayrı bir kopyadır. Ön eleme kopyası yalnızca o aşamanın sonuçlarını taşır. Jüri mevcut seçimi, onayı veya kişisel puanı değiştirmez. Arayüzde jüri puanıyla sıralayabilir, sonraki tur için puan kaynağı seçebilirsin. Son puan alamayanları rapordaki `needs_review` alanından incele. Otomatik üretim başlamaz.

`DUBLAJ_JURY_PYTHON` ve `DUBLAJ_MOSS_PYTHON` ile ortam seçilebilir. Yerel model dizinleri için `DUBLAJ_JURY_` önekine WHISPER, EMOTION, ADV, CAMP, SEED, ECAPA veya WAVLM eklenir. `--asr medium` ve `--asr large-v3-turbo` için ilgili yerel Whisper dosyası gerekir. Model değiştiğinde önbellek yeniden oluşur. `DUBLAJ_HOME/jury-cache` ses kimliği vektörleri ve dökümler içerir. Bu dizini, yerel proje ve raporları özel tut.

### Jüri paneli ve eksik dosyalar

Studio'da **Jüri · EN → TR** panelini aç. Aşamayı, replik türünü ve konuşmacı modellerini seç. **Ön kontrol** kaydı oynatmadan ve model yüklemeden yerel dosyaları sayar. Bu kontrol, ağırlıkların model ortamında başarıyla açılacağını garanti etmez. Aynı kontrolü komut satırında da yapabilirsin.

```sh
dublaj jury proje.json --preview --phase final --scope cutscene
dublaj jury proje.json eleme --phase screen --speakers camp ecapa
```

Varsayılan seçim CAM++, ECAPA-TDNN ve WavLM-SV. Kurulumda ve analizde model sayısı azaltılabilir. `camp`, `ecapa`, `wavlm` adlarından en az birini seç. Eksik ağırlıkta işlem durur. 1 veya 2 modelde eşikler üçlü seçimle aynıdır. Farklı seçimlerden elde edilen puanlar değişebilir.

**Analizi başlat** işi yerel kuyruğa alır. **İşler** bölümünden durumu, iptali, yeniden denemeyi ve raporu yönetebilirsin. **Jüri sonuçlarını taslağa al** aynı proje, kayıt ve replikle eşleşen açık adayların jüri alanlarını günceller. Puanlarını, notlarını ve seçimini korur. **Karakter uyuşmazlığı** filtresi ses kimliği kontrolünde elenen adayları olan replikleri gösterir. Adayı açarak model başına benzerliği, en yakın diğer karakteri ve aradaki farkı incele.

## Ara sahneleri ve oyun videolarını ayırma ve miksleme

Studio'da **Ara sahne / Video ekle** ile dosyaları seç. Komut satırı veya skill kullanırsan sonraki düzenlemeler için oluşan `project.json` dosyasını Studio'ya aktar. Ara sahne arşivinin dinleme ekranı değişmez. Aşağıdaki hazırlama örnekleri birbirinden bağımsızdır.

```sh
dublaj video oyun-videosu.mp4 ayrilmis-video --language en --asr medium
dublaj cutscene sahne.mkv ayrilmis --script zamanlar.srt
dublaj cutscene bes-kanal.wav ayrilmis-5 --layout C,L,R,SL,SR --asr medium
dublaj cutscene kanallar hazir --script sahne.csv --channel L
dublaj cutscene konusma.wav hazir-katmanlar --music muzik.wav --effects efekt.wav --script sahne.csv
```

- **Bandit v2** her giriş kanalında konuşma, müzik ve efektleri ayrı çıkarır (5 dakikadan uzun oyun videolarında VRAM taşmasını önlemek için otomatik 3 dakikalık örtüşmeli parçalarla çalışır). Bas efektleri kanalı LFE özgün sesten efektlere geçirilir. `DUBLAJ_BANDIT` güvenilen yerel Bandit klasörüdür. İçinde `msst/utils/settings.py`, `weights/config_dnr_bandit_v2_mus64.yaml` ve `weights/checkpoint-multi_fixed.ckpt` beklenir. `DUBLAJ_BANDIT_PYTHON` MSST bağımlılıklarını ve PyTorch'u içeren ortamın Python yoludur. Bu harici ortamı ve ağırlıkları kurulum menüsü indirmez.
- **Hazır kanallarda** ilk girdi konuşmadır. `--music` ve `--effects` birlikte verilince Bandit atlanır. Üç girdinin kanal düzeni aynı olmalı. Süre farkı en çok 20 ms olabilir. Her girdi tek bir çok kanallı dosya veya etiketli mono WAV dosyalarından oluşan bir klasör olabilir. Dosya girdisinde ilk ses akışı seçilir. Ayrı ses akışları içeren kaplarda önce istenen kanalları dışa aktar.
- **Kanal eşlemesi ve video süresi** için 1–8 kanal ve 80 ms ile 4 saat arasındaki sahneler veya oyun videoları desteklenir. Klasörde `C.wav`, `L.wav`, `R.wav`, `SL.wav` ve `SR.wav` gibi adlar kullan. Çok kanallı girişte FFmpeg'in verdiği kanal maskesi okunur. Maske yoksa kanal sayısından tahmin yapılır. Beş kanal için tahmin L, R, C, SL, SR sırasıdır. Kaynağın farklıysa gerçek sırayı `--layout C,L,R,SL,SR` gibi açıkça belirt. BL ve BR arka, SL ve SR yan kanallardır. LFE bas efektleri içindir.
- **Zamanlama** için `--script` ile SRT, CSV veya proje ver. Metin yoksa Whisper konuşma izinden İngilizce taslak hazırlar. İlk kullanımda Whisper modeli indirilebilir. Konuşmacı adlarını ve Türkçe çeviriyi üretimden önce kontrol et. Whisper konuşmacı ataması yapmaz. Aynı anda konuşan kişileri ayrı replikler olarak işaretlemek gerekebilir.

### Düzenleme sırası

1. **Sahne miksi** panelinde her kanalı açıp konuşma, müzik ve efektleri tek başına dinle. Otomatik seçim her replikte ayrılmış konuşma enerjisi en yüksek kanalı kullanır. `--channel L` tüm sahne için sol kanalı sabitler. Replik ayarı sahne ayarına göre önceliklidir. En güçlü iki kanalın farkı 3 dB'den azsa **Kanalı kontrol et** filtresiyle incele. Bu bir seviye tahminidir. Diyaloğu müzikten kusursuz ayırmayı veya aynı kanaldaki konuşmacıları ayırmayı garanti etmez.
2. **Dinle ve düzenle → Kaynak ve miks** içinde repliğin kaynağını ve çıkışını ayrı seç. Zamanı veya kaynak kanalını değiştirdiğinde **Tekrar kes** ya da **İşaretlileri kes** ile kaynağı yenile. Kilitli kayıtlar korunur. Kaynak yeniden kesimi mevcut dublajı değiştirmez. Gerekirse jüriyi yeniden çalıştır.
3. Her replikte dublaj, özgün konuşma veya sessizlik seç. Özgün konuşma seçimi ilgili konuşma kesitini kullanır. Replik aralarındaki kaynak konuşma otomatik eklenmez. Dublajı eksik satırlar rapora girer. Eşzamanlı repliklerde farklı çıkış kanalları seçebilirsin.
4. Otomatik hizalama, ses başlangıcını kaynak konuşmaya taşır. Otomatik düzey eşleme en fazla ±9 dB uygular. Replikte bunları kapatabilir, giriş zamanını ve ses düzeyini elle değiştirebilirsin. Kanal bazında düzey veya susturma, sahne genelinde müzik, efekt, konuşma, arka plan kısma, geçiş süreleri ve tepe sınırı düzenlenebilir.
5. **Sahne miksini planla** yalnızca eldeki seslerle miks hazırlar. Onaydan sonra **İşler** bölümünde stereo önizleme ve ZIP görünür. Çıktıda `mix.wav`, kanal başına `channel-*.wav`, çok kanallı sahnede `mix-multichannel.wav` ve `report.json` yer alır. Çok kanallı WAV standart kanal maskesi sırasındadır. Raporda `input_order` ve `output_order` ayrı verilir. Taşan sesler kesilmez. `extra_ms` sahnenin ne kadar uzadığını gösterir. Sabit süre gerekiyorsa taşmayı düzelterek yeniden miksle.

```sh
dublaj recut duzenlenmis.json yeni-kesitler.json --marked
dublaj render yeni-kesitler.json sahne-miksi --mode mix
```

Kaynak dosyaları, ayrıştırılmış kanallar ve proje özel çalışma verileridir. Taşımak için `pack` tüm sahne kanallarını da arşivler. Çıktı ZIP'inde özgün konuşma, müzik ve efekt bulunabilir. Paylaşım öncesi içeriği kontrol et.

## Lisans

Bu proje [MIT Lisansı](LICENSE) ile lisanslanmıştır. İsteğe bağlı üçüncü taraf modellerin ve ses ağırlıklarının (VoxCPM2, MOSS-Audio, Whisper, Bandit v2, Piper, CAM++, ECAPA-TDNN, WavLM-SV, Emotion2Vec+, audEERING) kendi lisans ve kullanım koşulları geçerlidir.
