# TUSGPT-Decide

**[Built with Bilge](https://bilge.gov.tr/license)** · Masaüstü uygulaması 1.2.3 · [English quick start](docs/English.md)

<p align="center">
  <a href="https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-Reranker"><img src="docs/links/reranker.svg" width="32%" alt="Reranker · Hugging Face"></a>
  <a href="https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-GGUF"><img src="docs/links/gguf.svg" width="32%" alt="Direct GGUF · Hugging Face"></a>
  <a href="https://huggingface.co/spaces/TUSGPT-Labs/TUSGPT-Decide"><img src="docs/links/labs-tr.svg" width="32%" alt="TUSGPT Labs’ta karşılaştır"></a>
</p>

**Çevrimiçi demolar** · [Reranker](https://huggingface.co/spaces/turkerberkdonmez/TUSGPT-Decide-Reranker-Demo) · [Direct GGUF](https://huggingface.co/spaces/turkerberkdonmez/TUSGPT-Decide-GGUF-Demo)<br>
Demolar olgu metnini Hugging Face’e gönderir. Yalnızca kurgusal olgu girin.

Türkçe bir olgu yazın. TUSGPT-Decide, ICD-10 kodlarını Türkçe başlıklarıyla sıralar. İlk görünümde beş aday gösterir. Her olguyu bilgisayarınızda bağımsız olarak işler.

**Araştırma amaçlıdır.** Sıralama hastalık olasılığını göstermez. Uygulama klinik kullanım için doğrulanmamıştır. Yalnızca kurgusal olgularla deneyin.

[Uygulamayı indir](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/tag/v1.2.3) · [GitHub Packages](#github-packages-ile-indirme) · [Model seçimi](#model-seçimi) · [Doğrulama](docs/Dogrulama.md) · [Dosya özetleri](docs/SHA256SUMS)

![İlk açılış, Hugging Face’ten indirme, doğrulama, olgu yazma, ayarlar ve Enter ile alınan üç sonuç](docs/TUSGPT-Decide.gif)

*Kurgusal olgu, gerçek model çıktısı. İndirme kaldığı yerden sürdürüldü ve bekleme süreleri kısaltıldı.* [Hareketsiz sonuç ekranı](docs/Ornek-sonuc.png)

## Kurulum

Aşağıdaki paketlerden **birini** indirin. Mac’in işlemci tipini bilmiyorsanız Universal paketini seçin. Python ve yerel çıkarım motorları pakete dahildir. İlk açılışta **Modeli indir** ile Hugging Face’ten indirme ve kurulumu uygulamaya bırakabilirsiniz. Model depoları özelken [yetkili bir oturum](#özel-depolara-erişim) gerekir.

| Sistem | İndir | Çalıştırma |
|---|---|---|
| **Mac · Intel ve Apple Silicon** | [Universal ZIP](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/download/v1.2.3/TUSGPT-Decide-macOS-Universal.zip) | Arşivi açıp TUSGPT-Decide uygulamasını Uygulamalar klasörüne taşıyın. |
| Apple Silicon · macOS 12.3+ | [Yalnızca arm64](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/download/v1.2.3/TUSGPT-Decide-macOS-arm64.zip) | Universal ile aynı Apple Silicon bileşenlerini içerir. |
| Intel Mac · macOS 12.0+ | [Yalnızca x86_64](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/download/v1.2.3/TUSGPT-Decide-macOS-x86_64.zip) | [Intel kullanım notları](packaging/mac/intel/Intel-Mac.txt) |
| Windows 10 1809+ veya Windows 11 · x64 | [Windows ZIP](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/download/v1.2.3/TUSGPT-Decide-Windows-x64.zip) | ZIP’i tamamen çıkarın. Klasör yapısını koruyarak TUSGPT-Decide.exe dosyasını açın. |
| Linux · x86_64 | [Linux tar.gz](https://github.com/turkerbdonmez/TUSGPT-Decide/releases/download/v1.2.3/TUSGPT-Decide-Linux-x86_64.tar.gz) | İzinleri ve bağlantıları koruyarak arşivi çıkarın. Uygulama klasöründe `./TUSGPT-Decide` çalıştırın. |

**Mac.** Universal pakette Reranker için Intel’de macOS 12.0, Apple Silicon’da 12.3 hedeflenir. Direct GGUF için macOS 13.3 gerekir. Apple Silicon üzerinde Reranker, macOS 14 ve sonrasında MLX ile Metal’i deneyebilir. Önceki sürümlerde CPU kullanır. Intel sürümü CPU kullanır.

**Windows.** Windows 10 1809’da işlemci kullanılır. Yerel x64 sistemlerde Windows 10 1903 ve sonrasında uygun NVIDIA veya AMD donanımı denenir. Windows 11 ARM64 24H2 ve üzerinde aynı x64 paketi emülasyonla deneysel olarak CPU’da çalıştırmayı hedefler. Microsoft Visual C++ x64 bileşenleri gerekebilir. [Windows notları](packaging/portable/win.txt)

**Linux.** Grafik oturumu, XCB veya Wayland, libgomp ve uyumlu sistem kitaplıkları gerekir. Reranker için glibc 2.28+, Direct için glibc 2.34+, GLIBCXX_3.4.30 ve OpenSSL 3 hedeflenir. [Linux notları](packaging/portable/linux.txt)

Ubuntu 24.04’te Qt açılırken bir sistem kitaplığının eksik olduğu bildirilirse [paket testinde](https://github.com/turkerbdonmez/TUSGPT-Decide/actions/workflows/portable.yml) kullanılan bileşenleri kurabilirsiniz.

```sh
sudo apt-get install libegl1 libgl1 libxkbcommon-x11-0 libx11-xcb1 libxcb-cursor0 libgomp1
```

Windows Server 2022 ve Ubuntu 24.04 üzerinde indirilen paketlerin arayüzleri modeller yüklenmeden sınandı. Diğer sürüm hedefleri paket bileşenlerine ve kod yollarına dayanır. Fiziksel cihaz ve sürüm kapsamı için [denetim notlarına](docs/Dogrulama.md) bakın. Mac paketlerinde yerel imza vardır. Apple noter onayı ve Windows yayıncı imzası yoktur. Çalıştırmadan önce [dosya özetini kontrol edin](docs/paket-kontrolu.txt).

## İlk açılış

Karşılama penceresinden **Türkçe** veya **English** seçin. Daha sonra **Ayarlar → Dil / Language** ile dili değiştirebilirsiniz. Seçim kaydedilir. Dil ayarı arayüzü değiştirir. Olguları Türkçe yazın. ICD başlıkları Türkçe gösterilir.

1. Karşılama ekranında dört Reranker sürümünden birini seçin. **BF16** tam sürümdür. **Q4_K_M** en az disk alanı kaplar.
2. Gerekirse **Konum** ile hedef klasörü değiştirin. **Modeli indir** seçeneği dosyayı indirir, doğrular ve açar. Uygulama uygun boyutta yerel bir dosya bulursa düğmede **Modeli aç** yazar.
3. **Yerelde ara** ile seçtiğiniz sürümü model klasörlerinde ve önbellekte arayıp açabilirsiniz. Modeliniz başka bir klasördeyse **Dosya seç** ile gösterin. İndirmeyi ertelemek için **Sonra indireceğim** seçeneğini kullanın. Daha sonra **Ayarlar → Reranker modelleri** ile aynı seçeneklere ulaşabilirsiniz.
4. Durum satırında **Hazır** göründüğünde **Örnek olgu** düğmesine basın ve **Enter** ile gönderin. **Shift + Enter** yeni satır açar.

**Örnek olgu** 20 kurgusal metinden birini getirir. Göndermeden önce **Başka örnek** ile değiştirebilirsiniz. Her turda aynı örnek yalnızca bir kez görünür. Yeni tur önceki turun son olgusuyla başlamaz. Bir taslağı düzenlediğiniz anda örnek değiştirme düğmesi gizlenir.

Örnekler, beklenen kodun sekiz sürümde de ilk sırada göründüğü olgular arasından özellikle seçildi. Bu gösterimden modelin genel doğruluğu hesaplanamaz. [Örneklerin seçimi ve test kapsamı](docs/Dogrulama.md#örnek-olgular)

Dört Reranker sürümünde de varsayılan sınır, başlangıç belirteci dâhil **2.048 token**. Mevcut modellerinizi yeniden indirmeniz gerekmez. Sınır aşılırsa metin kesilmez. Uygulama metni kısaltmanızı ister.

Daha uzun girdiler için **Ayarlar → Deneysel ayarlar** bölümünden bir Direct GGUF sürümü seçin ve **İndir ve çalıştır** düğmesine basın. İki aile aynı olguda farklı sıralamalar üretebilir. Tek model dosyası yeterlidir. Yeni bir model yüklenirken önceki motor kapanır.

## Model seçimi

[Reranker 1B](https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-Reranker) uygulamaya özgü sıralama motoruyla çalışır. [Direct GGUF](https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-GGUF) bağımsız llama.cpp motoruyla çalışır. Her iki ailede de dosya uzantısı `.gguf` olduğundan seçerken dosya adındaki `Reranker` ibaresine dikkat edin.

| Sürüm | Hugging Face dosyası | Disk | CPU’da ortalama tepe RAM | Girdi sınırı (token) |
|---|---|---:|---:|---:|
| Reranker · BF16 | [TUSGPT-Decide-Reranker-BF16.gguf](https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-Reranker/blob/main/TUSGPT-Decide-Reranker-BF16.gguf) | 4,72 GB | 4,62 GiB | 2.048 |
| Reranker · Q8_0 | [TUSGPT-Decide-Reranker-Q8_0.gguf](https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-Reranker/blob/main/TUSGPT-Decide-Reranker-Q8_0.gguf) | 3,53 GB | 3,78 GiB | 2.048 |
| Reranker · Q6_K | [TUSGPT-Decide-Reranker-Q6_K.gguf](https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-Reranker/blob/main/TUSGPT-Decide-Reranker-Q6_K.gguf) | 3,23 GB | 3,55 GiB | 2.048 |
| Reranker · Q4_K_M | [TUSGPT-Decide-Reranker-Q4_K_M.gguf](https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-Reranker/blob/main/TUSGPT-Decide-Reranker-Q4_K_M.gguf) | 2,94 GB | 3,36 GiB | 2.048 |
| GGUF · FP16 (F16) | [TUSGPT-Decide-F16.gguf](https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-GGUF/blob/main/TUSGPT-Decide-F16.gguf) | 14,71 GB | 19,08 GiB | 8.192 |
| GGUF · Q8_0 | [TUSGPT-Decide-Q8_0.gguf](https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-GGUF/blob/main/TUSGPT-Decide-Q8_0.gguf) | 10,47 GB | 15,13 GiB | 8.192 |
| GGUF · Q6_K | [TUSGPT-Decide-Q6_K.gguf](https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-GGUF/blob/main/TUSGPT-Decide-Q6_K.gguf) | 9,37 GB | 14,11 GiB | 8.192 |
| GGUF · Q4_K_M | [TUSGPT-Decide-Q4_K_M.gguf](https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-GGUF/blob/main/TUSGPT-Decide-Q4_K_M.gguf) | 8,34 GB | 13,15 GiB | 8.192 |

RAM sütunu, Apple Silicon üzerinde macOS’ta işlemci kullanılarak ölçülen üç bağımsız kısa olgunun ortalama tepe bellek değerini gösterir. İşletim sistemi, diğer uygulamalar, ekran kartı ve uzun girdiler için ek bellek gerekebilir. Kuantize Reranker sürümleri bu ölçümlerde daha az bellek kullandı ancak işlemcide daha yavaş çalıştı. [Ölçüm yöntemi ve test kapsamı](docs/Dogrulama.md) · [Sekiz dosyanın teknik bilgileri](docs/Modeller.json)

## Özel depolara erişim

Depolar gizliyken dosyaları yalnızca yetkili Hugging Face hesapları indirebilir. **HF ↗** düğmesi dosya sayfasını tarayıcıda açar. Kopyalama simgesi seçili dosyanın doğrudan indirme adresini panoya alır. Bağlantı tek başına erişim yetkisi sağlamaz.

- **Tarayıcıdan** yetkili hesabınızla dosyayı indirin. Uygulamada **Dosya seç** ile açın veya dosyayı pencereye sürükleyin.
- **Uygulama içinden** indirmek için bilgisayarda Hugging Face komut satırı aracı kuruluysa terminalde `hf auth login` çalıştırın. Depoya okuma izni olan bir erişim anahtarı kullanın. Tarayıcı oturumu uygulamaya aktarılmaz. Anahtarı model adresine veya olgu alanına yazmayın.

**Model yönetimi** ekranı sekiz sürümü birlikte gösterir. **Modeli yükle** ile yerel klasörleri tarayın. Eksik indirmeyi sürdürmek için aynı sürümü ve klasörü yeniden seçin. Sunucu destekliyorsa aktarım kaldığı yerden devam eder. Uygulama dosyanın boyutunu ve SHA-256 özetini kontrol eder. Aynı adlı mevcut bir dosyanın üzerine yazmaz.

## GitHub Packages ile indirme

[Tüm masaüstü paketleri](https://github.com/users/turkerbdonmez/packages/container/package/tusgpt-decide) [ORAS](https://oras.land/docs/installation/) ile de indirilebilir. Her etiket, Releases’teki uygulama arşivini ve o arşive ait `SHA256SUMS` dosyasını içerir. Uygulama masaüstünde çalışır. Docker gerekmez.

Özel pakete erişim için `oras login ghcr.io` komutunu çalıştırın. GitHub kullanıcı adınızı ve parola isteminde [`read:packages` yetkili klasik erişim anahtarınızı](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry#authenticating-to-the-container-registry) girin. Mac için Universal paketini boş bir klasöre indirip doğrulamak üzere şu komutları kullanın.

```sh
oras pull ghcr.io/turkerbdonmez/tusgpt-decide:v1.2.3-macos-universal
shasum -a 256 -c SHA256SUMS
```

[Beş paketin indirme denetimi](https://github.com/turkerbdonmez/TUSGPT-Decide/actions/workflows/packages.yml) arşivlerin içeriğini sürüm özetleriyle karşılaştırır. Dosyayı açmadan önce [sürümdeki SHA-256 değerini](docs/SHA256SUMS) [kendi sisteminizde kontrol edin](docs/paket-kontrolu.txt).

| Sistem | ORAS komutu |
|---|---|
| macOS Universal | `oras pull ghcr.io/turkerbdonmez/tusgpt-decide:v1.2.3-macos-universal` |
| Mac · Apple Silicon | `oras pull ghcr.io/turkerbdonmez/tusgpt-decide:v1.2.3-macos-arm64` |
| Mac · Intel | `oras pull ghcr.io/turkerbdonmez/tusgpt-decide:v1.2.3-macos-x86_64` |
| Windows x64 | `oras pull ghcr.io/turkerbdonmez/tusgpt-decide:v1.2.3-windows-x64` |
| Linux x86_64 | `oras pull ghcr.io/turkerbdonmez/tusgpt-decide:v1.2.3-linux-x86_64` |

## Hesaplama

| Sistem | Otomatik seçim |
|---|---|
| Apple Silicon | Sistem sürümü ve donanım uygunsa Reranker için MLX, Direct için llama.cpp Metal kullanılır. |
| Intel Mac ve Linux | Sekiz sürüm de CPU ile çalışır. |
| Windows x64 | Uyumlu NVIDIA veya AMD kartında Reranker kodlayıcısı için DirectML, Direct için Vulkan denenir. Hesaplama CPU ile paylaşılabilir. |

Durum satırı etkin motoru gösterir. Hızlandırma kullanılamadığında uygulama CPU’ya döner. Hızlandırılmış motor sıralama sırasında durursa bekleyen olgu CPU ile bir kez daha denenir. Windows ve Apple Silicon’da **Model yönetimi → Hesaplama → Yalnızca CPU** seçimi kaydedilir.

## Sonuçlar ve gizlilik

- **Ayarlar** bölümünde 1–10 aday, ICD kodları, yanıt süresi, token sayısı, motorun gözlenen tepe belleği ve satır aralığını seçin. **Uygula** ile açık olguların görünümü de değişir.
- **Filtre yok** kapalıyken model 8.933 tanı ve 1.384 yaralanma kodu arasından seçim yapar. Açtığınızda uygulama 15.799 kayıtta ek arama yapar. Ek adayları türlerine göre etiketler. Kapatınca yeni çıkarım yapmadan özgün sıralamaya dönersiniz.
- Girdi sınırına özel belirteçler dâhildir. Uygulama 50.000 karakteri veya modelin token sınırını aşan metinleri kısaltmadan uyarır.
- Geçmiş açık pencerenin belleğinde kalır. **Oturumu temizle** geçmişi ve taslağı siler. **Kopyala** seçili sonuçları işletim sisteminin panosuna aktarır. Tercihler ve son kullanılan dosya konumları cihazda saklanır.

Modeller yüklendikten sonra sıralama çevrimdışı çalışır. Direct sunucusu yalnızca aynı bilgisayardan geçici bir anahtarla erişilebilen bir bağlantı kullanır. Model indirme ve dış bağlantıları açma işlemleri internet gerektirebilir.

## Kaynak ve bildirimler

Kaynak kodu Python 3.12 ortamında çalıştırmak için `python -m pip install -r requirements.txt` ve ardından `python -IB app.py` komutlarını kullanın. Direct için uyumlu llama.cpp b12359 sunucusunu ve kitaplıklarını `runtime` klasörüne yerleştirin. [macOS derlemesi](packaging/mac/README.md) · [Windows ve Linux derlemesi](packaging/portable/README.md)

TUSGPT-Decide, TÜBİTAK BİLGEM’in [Bilge-embedding-1B](https://huggingface.co/BILGEM-AI/Bilge-embedding-1B) modeli temelinde bağımsız geliştirilmiştir. TÜBİTAK veya TÜBİTAK BİLGEM onayı taşımaz. Modelin lisansı `bilge-community-1.0` olarak tanımlanır. Bilge lisansı model içindir. Uygulama kaynak kodu için ayrı bir lisans belirlenmedi. SKRS başlıkları ve üçüncü taraf bileşenlerin yeniden dağıtım koşulları ayrıca değerlendirilmelidir.

[Topluluk lisansı](notices/LICENSE) · [Telif bildirimi](notices/NOTICE) · [Marka kuralları](notices/TRADEMARK.md) · [Değişiklikler](notices/DEGISIKLIKLER.txt) · [Adlandırma ve atıf](docs/Adlandirma-ve-lisans.md)
