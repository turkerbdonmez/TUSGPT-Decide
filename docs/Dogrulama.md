# TUSGPT-Decide 1.2.2 · Ölçümler ve doğrulama

**[Built with Bilge](https://bilge.gov.tr/license)**

Bu belge model dosyalarının bütünlüğü, çalışma belleği ve masaüstü uygulamasının davranışıyla ilgilidir. Yazılım kontrolleri klinik doğruluk, güvenlik veya tedaviye uygunluk hakkında kanıt sağlamaz.

## Sürüm kapsamı

- macOS 27.2.1 üzerinde Apple Silicon paketi ve Rosetta ile Intel paketi sınandı. Universal paketinde Reranker BF16 ve Direct Q4_K_M aynı kurgusal olguyu her iki mimaride de işledi. Dört çalıştırma da on ayrı kod döndürdü. Arayüzde beş ve on aday görünümü, ICD kodu gösterimi, ek arama ve oturum geçmişi denetlendi.
- Çalıştırılabilir dosyaların mimarisi ve asgari sistem sürümleri incelendi. Intel’de macOS 12.0, Apple Silicon’da 12.3 hedeflenir. Direct sunucusu 13.3, Apple Silicon MLX kitaplıkları 14.0 gerektirir. Daha eski sistemlerde bu bileşenlerin yüklenmesi engellenir.
- 93 otomatik test ve arayüz denemesi geçti. Dört Reranker ve dört Direct GGUF sürümüyle gerçek yerel çıkarım yapıldı. Katalogdaki sekiz Hugging Face dosyasının boyutları ve özetleri depo kayıtlarıyla eşleşti. Yetkili oturumla her dosyadan küçük bir bölüm indirildi.
- [Windows Server 2022 ve Ubuntu 24.04 paket denetimi](https://github.com/turkerbdonmez/TUSGPT-Decide/actions/runs/52943680244) sürümdeki arşivleri indirdi ve SHA-256 özetlerini doğruladı. Her paketin kendi Python 3.12 yorumlayıcısıyla Qt 6.9.3 karşılama penceresi, ayarlar ve model yönetimi ekransız ortamda açıldı. İki dil arasında geçiş, 20 farklı örnek, motorların içe aktarımı ve llama.cpp sürüm sorgusu geçti. Ubuntu’da libEGL ve Qt sistem bağımlılıkları kuruldu. Windows’ta DirectML ve CPU sağlayıcıları listelendi. Bu makinelerde model ağırlıklarıyla çıkarım, fiziksel GPU veya işletim sisteminin grafik oturumunda çift tıklama sınanmadı. Fiziksel Intel Mac, eski macOS sürümleri, Windows 10/11 ve ARM64 Windows da ayrıca sınanmalıdır.
- Platform hedefleri için [Qt 6.9 sistemleri](https://doc.qt.io/archives/qt-6.9/supported-platforms.html), [Windows 11 ARM emülasyonu](https://learn.microsoft.com/en-us/windows/arm/apps-on-arm-x86-emulation) ve [Prism işlemci özellikleri](https://learn.microsoft.com/en-us/windows/arm/apps-on-arm-program-compat-troubleshooter) esas alındı.

## Dosya doğrulaması

[Modeller.json](Modeller.json) sekiz dağıtım dosyasının adını, tam bayt sayısını, SHA-256 özetini, tensör sayısını, girdi sınırını ve model adresini içerir. `sha256` tüm dosyayı, `data_sha256` tensör verilerini kapsar. Tek başına dosya adı veya uzantısı modeli tanımlamaya yetmez. Üst bilgi değiştiğinde dosya özeti değişebilir. Uygulama [katalogda](../catalog.py) kayıtlı dağıtım kopyalarını ve kimliği ayrıca doğrulanmış uyumlu kopyaları kabul eder.

- Dört Reranker dosyasında 313 tensör vardır. Tam sürüm BF16 biçimindedir. Q8_0, Q6_K ve Q4_K_M sürümleri kodlayıcı ağırlıklarını kuantize eder. Q4_K_M, Q4_K ve Q6_K bloklarını birlikte kullanır. Bu üç sürümde normalizasyon ağırlıkları FP32 olarak saklanır.
- Dört Direct GGUF dosyasında 184 tensör vardır. FP16 tam sürümü dosya adında F16 olarak geçer. Diğer sürümler Q8_0, Q6_K ve Q4_K_M karma hassasiyetli dosyalardır. Sürümler arasında aynı aday sırası garanti edilmez.

## RAM ölçümünü yorumlama

[Model tablosunda](../README.md#model-seçimi) yer alan değerler birer işlem ölçümüdür. Her sürüm macOS arm64 üzerinde CPU ile üç kısa kurgusal olgu için ayrı ayrı başlatıldı. Her çalıştırmada ölçülen en yüksek yerleşik bellek miktarının (RSS) aritmetik ortalaması alındı. JSON’daki `cpu_peak_rss_mean_gib` alanı 2³⁰ baytlık GiB birimini kullanır. Disk boyutları uygulamada 10⁹ baytlık GB olarak gösterilir.

Reranker ölçümleri 64 bit Python 3.12 ile 11, 14 ve 24 tokenlık girdilerde yapıldı. Kuantize sürümlerde kodlayıcı matrislerinin işlem sırasında açılması CPU süresini artırabilir. Direct için llama.cpp b12359, `--no-repack` ve 16.384’lük bağlam, toplu işlem ve mikro işlem grubu kullanıldı. Bu iç ayarlar, uygulamanın 8.192 tokenlık Direct girdi sınırını değiştirmez.

Sistem belleği planlarken işletim sistemine, arayüze ve diğer uygulamalara pay bırakın. Uzun girdiler ve farklı donanımlar sonuçları değiştirebilir. Ana ekrandaki bellek göstergesi etkin motorun gözlenen kullanımını yansıtır. Direct sunucusu macOS’ta belirli anlarda örneklenir. Kısa süreli yükselmeler gözden kaçabilir. Ekran kartının ayrılmış belleği ayrıca ölçülmez.

## Depolama ve indirme

İlk seçim ekranında kullanıcı **Modeli indir** veya **İndir ve çalıştır** düğmesine bastığında varsayılan olarak seçilen dosyanın katalog adresi kullanılır. **Sonra indireceğim** indirme başlatmadan ekranı kapatır. **Yerelde ara**, yalnızca seçilen sürümü arar ve doğru dosyayı bulursa açar. Yerel dosya varsa uygulama boyut ve SHA-256 denetimi yapar. Geçici indirme tamamlanana kadar hedef dosya adı kullanılmaz. Uygulama beklenen özetle eşleşmeyen dosyayı yüklemez.

| Sistem | Varsayılan model dizini |
|---|---|
| macOS | `~/Library/Application Support/TUSGPT-Decide/models` |
| Windows | `%LOCALAPPDATA%\TUSGPT-Decide\models` |
| Linux | `~/.local/share/TUSGPT-Decide/models` veya `$XDG_DATA_HOME/TUSGPT-Decide/models` |

Sonraki açılışlarda uygulama son seçilen sürümü ve gerekirse diğer sürümleri yerel dosyalarda arar. Kaydedilen yollar, uygulama klasörü, model klasörleri, İndirilenler ve desteklenen model önbellekleri taranır. Mac’te bağlı disklerin yalnız TUSGPT-Decide/Models ve TUSGPT-Decide/Release/Models dizinleri de aranır. Yönetilen kurulumlarda `TUSGPT_DECIDE_MODEL` bir dosya veya klasör, `TUSGPT_DECIDE_MODELS` varsayılan klasör belirtir. `TUSGPT_DECIDE_URL` seçim ekranlarındaki ve **Model yönetimi** bölümündeki varsayılan indirme kaynağını değiştirir. **HF ↗** ve bağlantı kopyalama düğmeleri her zaman katalogdaki Hugging Face adresini kullanır. `{filename}` seçilen dosya adıyla değiştirilir.

### Özel Hugging Face erişimi

İlk HTTPS isteği kimlik bilgisi taşımaz. Katalogdaki özgün dosya adresi 401, 403 veya 404 döndürürse uygulama mevcut Hugging Face kimliğini kullanarak aynı adrese bir kez daha istekte bulunabilir. Özel sunuculara veya yönlendirme hedeflerine bu anahtar iletilmez.

Yerel giriş için Hugging Face CLI üzerinden `hf auth login` kullanabilirsiniz. Uygulama sırasıyla `HF_TOKEN`, `HUGGING_FACE_HUB_TOKEN` ve Hugging Face’in yerel anahtar dosyasını kontrol eder. `HF_TOKEN_PATH` ve `HF_HOME` tanımlanmışsa dosya konumu buna göre belirlenir. `HF_HUB_DISABLE_IMPLICIT_TOKEN=1` ayarı otomatik kimlik kullanımını kapatır. İsterseniz yetkili hesabınızla tarayıcıdan indirip **Dosya seç** ile yerel kopyayı açabilirsiniz.

## Donanım seçimi

| Hedef | Reranker | Direct GGUF |
|---|---|---|
| Apple Silicon | MLX ve Metal uygunluk denetimi | llama.cpp aygıt listesinde Metal denetimi |
| Intel Mac | CPU | CPU ve doğrulanmış Intel llama.cpp arşivi |
| Windows x64 | Uygun NVIDIA veya AMD kartında DirectML ile kodlayıcı, CPU ile son sıralama | Uygun NVIDIA veya AMD kartında Vulkan ile katmanların bir bölümü veya tümü |
| Linux x86_64 | CPU | CPU |

Yerel Windows x64 üzerinde 1903 ve sonrasında DirectML için en az 6 GiB ayrılmış belleği olan desteklenen kartlar değerlendirilir. Daha fazla ayrılmış belleği olan kart önce denenir. Etkinleştirme öncesinde kurgusal girdide CPU ile uyum denetlenir. Vulkan için bildirilen boş belleğin 2 GiB’ı diğer işlemlere bırakılarak aktarılabilecek katman sayısı tahmin edilir. Sürücü veya bellek uygun değilse CPU kullanılır.

**Yalnızca CPU** seçeneği hızlandırıcı denemesini kapatır. Otomatik modda GPU çalışırken hata oluşursa uygulama bekleyen sıralamayı CPU ile yeniden dener. Hızlandırılmış işlem aniden kapanırsa bekleyen istek yalnızca bellekte tutularak CPU işlemine aktarılır. **Hazır** satırındaki motor adı uygulamanın kullandığı yolu gösterir.

Kart seçimi, eksik sürücü, işlem kesintisi ve CPU’ya dönüş senaryoları taklit edilen aygıtlarla sınandı. CPU ölçümleri Apple Silicon üzerinde yapıldı. Bu kontroller, fiziksel Intel Mac, Windows, Linux veya NVIDIA ve AMD kartlarında kabul ya da hız testi yerine geçmez. [Intel Mac](../packaging/mac/intel/Intel-Mac.txt) ve [Windows ve Linux](../packaging/portable/README.md) belgeleri cihaz kontrollerini açıklar.

## Girdi ve çıktı

Uygulama tek olguyu işler. Önceki konuşmaları isteğe eklemez. Dört Reranker sürümünün varsayılan girdi sınırı 2.048 token, Direct sınırı 8.192 tokendır. Uygulama her iki ailede de 50.000 karakter sınırı uygular. Özel belirteçler token sayısına dâhildir.

Reranker dosyalarının üst bilgisindeki `context_length` değeri 768 olarak kalır. Masaüstü uygulaması sınırı kendi kataloğundan okur. Ağırlıklar ve dosya özetleri değişmedi. Sınır aşılırsa uygulama metni kesmeden kullanıcıya bildirir.

Dört Reranker sürümünün her biri 2.048 tokenlık kurgusal bir Türkçe metni CPU’da işledi ve on ayrı kod döndürdü. 2.049 tokenlık girdiler reddedildi. Uzun metinde tek koşuda gözlenen tepe bellek BF16 için 5,08 GiB, Q8_0 için 4,23 GiB, Q6_K için 4,01 GiB ve Q4_K_M için 3,80 GiB oldu. Bu ölçümler tek örneğe aittir. Tablodaki ortalamalar üç kısa örneğe dayanır.

Direct sunucusu yalnızca `127.0.0.1` üzerinde rastgele bir bağlantı noktası ve geçici anahtarla çalışır. Tek istekte `/10` komutu, sıfır sıcaklık ve 42 rastgelelik tohumu kullanılır. Önceki istemin önbelleği kapalıdır. Uygulama on ayrı kod içeren yanıtı doğrular ve kullanıcının belirlediği kadar adayı gösterir.

## Genişletilmiş adaylar

**Filtre yok** başlangıçta kapalıdır. Açıkken farklı türdeki adaylar ana sıralamayla tek listede birleşir. Ek arama kayıtları türleriyle işaretlenir. Özgün sonuçlar korunduğundan ayarı kapatmak için yeniden çıkarım gerekmez.

1. Reranker’ın sözcük özellikleri dizinindeki 15.799 sütunun her birinde ağırlığı en yüksek 320 öğe saklanır. Eşit ağırlıklarda küçük özellik numarası önce gelir. Paket 5.055.680 FP16 değer ve başlık tablosu taşır. Ham olgu metni içermez.
2. Olgu sözcüklerinin ilk altı karakteri ve ardışık sözcük çiftleri 262.144 bölmeye eşlenir. Her eşleşmenin ağırlığı bir kez toplanır. Başlık eşleşmesi için Türkiye Türkçesindeki yazım ve bazı çekim ekleri ayrıca ele alınır. Reranker, bütün kodlardaki ilk 64 temsil eşleşmesini de sağlar.
3. Ek adayların sıralaması sözcük, başlık ve mevcutsa temsil kanıtlarını kullanır. Ana modelden gelen adayların kendi aralarındaki sıra korunur. Tüm kodlar aynı dizinde aranır. Bir adaya yer açılması için metin desteği gerekir. Hiçbir türe ayrılmış sabit kontenjan yoktur. Kesin katsayı ve eşikler `scope_rank.py` içindedir.
4. Morfoloji kodları için açık kod veya başlıkta kalan tüm ayırt edici terimler aranır. Bu basit eşleme tüm olumsuzlukları veya patoloji ayrıntılarını kavrayamaz. Kısa girdiler ve birbirine yakın başlıklarda hatalı adaylar görülebilir. Üst kategori, dış neden, belirti ve morfoloji kaydı birincil tanıyla aynı anlamı taşımaz.

Kapsamı değiştirmek bağımsız GGUF’un çıktı sözlüğünü değiştirmez. Uygulamada genişletilen listenin ayrı bir doğrulama çalışmasına ihtiyacı vardır. Varsayılan ölçümler bu seçeneğin başarısını belgelemez.

## Örnek olgular

41 kurgusal Türkçe olgunun her birine, çıkarımdan önce bir hedef ICD kodu atandı. Mac’te varsayılan filtre ile her sürümün verdiği ilk kod hedefle tam eşleştiğinde o olgu seçime uygun sayıldı. Sekiz sürümün ortak kümesindeki 32 olgudan farklı klinik alanları kapsayan 20 olgu seçildi. Seçilen 20 örneği her sürümde hem CPU hem Metal ile çalıştırdık. Hedef kod 320 çalıştırmanın tamamında ilk sıradaydı. Ayrıca Metal ile 160 arayüz gönderiminde Türkçe ve İngilizce arasında geçişi denetledik. Bunlar yalnızca uygulamanın işleyişini göstermek içindir. Sonuçlara göre seçildikleri için bağımsız değerlendirme veya klinik doğrulama amacıyla kullanılamazlar.

Uygulama yalnızca [olgu metinlerini](../demo_cases.py) içerir. Hedef kodları içeren [denetim betiği](../tests/demo_inference.py) model yanıtını değiştirmez. Betik, verilen her modelde olguları arayüzden rastgele getirir, Türkçe ve İngilizce arasında geçiş yapar, Enter ile gönderir ve ilk sonucu denetler. Genişletilmiş arama kapalıdır. Farklı donanım ve çalışma zamanı sürümleri sonuçları etkileyebilir.

İndirme ve ilk açılış denemesinde yetkili Hugging Face oturumuyla yarım kalmış Reranker Q4_K_M aktarımına devam edildi. Uygulama tüm dosyanın SHA-256 özetini kontrol etti, modeli açtı ve sonraki başlatmada kaydedilen konumu kullandı.

## Yazılım kontrollerini tekrar çalıştırma

Python 3.12 ile bağımlılıkları kurulmuş bir ortamda, uygulama kaynak klasöründen çalıştırın.

```sh
python -IB tests/test_demo_language.py -q
python -IB tests/test_picker.py -q
python -IB tests/test_store.py -q
python -IB tests/test_hardware_routing.py -q
python -IB tests/test_windows_gpu.py -q
python -IB tests/test_directml.py -q
python -IB tests/test_reranker_quants.py -q
python -IB tests/test_gguf.py -q
python -IB tests/test_scope.py -q
```

İsteğe bağlı gerçek model testleri için `TUSGPT_TEST_RERANKER_DIR` değişkenini dört Reranker dosyasını içeren klasöre, `TUSGPT_TEST_MODEL` değişkenini bir Direct dosyasına ayarlayın. DirectML karşılaştırması `TUSGPT_TEST_RERANKER` ile bir Reranker dosyası ve ONNX bağımlılıkları gerektirir. Windows’ta gerçek DirectML denemesi için `TUSGPT_TEST_DIRECTML=1` ve gerekirse `TUSGPT_TEST_ADAPTER` kullanılır. Eksik donanım veya dosya nedeniyle atlanan testler başarı olarak sayılmamalıdır.

İki aile arasında geçişi sınamak için `python -IB tests/switch_models.py` komutuna sırasıyla doğrulanmış Reranker ve Direct dosyalarının yollarını ekleyin. [Reranker motorunun test kaydı](../engine/TEST.md) önceki ölçümlerin ayrıntılarını içerir.

Gerçek arayüz ve model denetimini başlatmak için kaynak klasöründen çalıştırın. Birden fazla yerel dosya yolu verebilirsiniz. Direct için uygulamayla uyumlu llama.cpp sunucusunu kullanın.

```sh
python -IB tests/demo_inference.py /path/to/TUSGPT-Decide-Reranker-BF16.gguf
```

## Arayüz örnekleri

- [İlk Reranker seçimi](Ilk-acilis.png) ve [deneysel GGUF seçimi](Deneysel-ayarlar.png)
- [Ana ekran](Ana-ekran.png), [örnek sıralama](Ornek-sonuc.png) ve [genişletilmiş kod listesi](Filtre-yok.png)
- [Ayarlar](Ayarlar.png), [model yönetimi](Model-yonetimi.png) ve [Windows hesaplama seçenekleri](Windows-hesaplama.png)

Görseller Qt ile test ortamında oluşturuldu. İndirme klasörü ve boş alan örnek değerlerdir. Windows seçenekleri yerleşimi göstermek için macOS üzerinde görüntülendi. Örnek sıralama kurgusal bir olgudan, BF16 Reranker ile işlemci üzerinde alındı.
