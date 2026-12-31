# TUSGPT-Decide masaüstü uygulaması · taşınabilir paketler

Windows x64 paketinin giriş noktası `TUSGPT-Decide.exe`, Linux x86_64 paketinin giriş noktası `./TUSGPT-Decide`. Her iki paket de kendi Python 3.12.16 yorumlayıcısını, PySide6 arayüzünü, dört Reranker modeli için NumPy motorunu ve dört Direct modeli için llama.cpp CPU sunucusunu içerir. Model ağırlıkları ayrıca edinilir. Windows başlatıcısı imzasızdır. Linux için masaüstü kütüphaneleri, libgomp ve Reranker çalıştırmak için en az glibc 2.28 gerekir. Direct GGUF motoru glibc 2.34 veya üstü, GLIBCXX_3.4.30 destekli libstdc++ ve OpenSSL 3 kullanır. Hedef sistem kurulum notları `win.txt` ve `linux.txt` dosyalarındadır.

## Uygulama dosyaları değiştiğinde

Proje kökünde, çalışma önbelleğine erişebilen kullanıcı hesabından çalıştırın. `BUILD` dizinine derlenmiş başlatıcı, iki CPython arşivi ve doğrulanmış wheel dosyaları yerleştirilmiş olmalıdır.

```sh
export BUILD=/path/to/cache
python3.12 -IBu packaging/portable/build.py
```

`--target win` veya `--target linux` tek bir arşivi üretir. Araç yalnızca yeni arşivdeki tüm dosyaları kaynaklarıyla karşılaştırdıktan sonra `dist` altındaki aynı adlı paketi değiştirir. Tam SHA-256 özetleri standart çıktıya yazılır. Başlatıcı, ikon veya Windows sürüm kaynağı değişirse önce `compile.sh` yeniden çalıştırılmalıdır.

## Temiz bir POSIX derleme ortamında

Uygulama dizininde yazılabilir bir önbellek konumu belirleyin. Windows GUI başlatıcısını derlemek için Zig 0.14.1 ve llvm-rc kullanıldı. İkincisi bulunamazsa betik Zig'in kaynak derleyicisini dener. Bu Mac'te Homebrew LLVM araçları kullanıldı.

```sh
export BUILD=/path/to/cache
export PATH="/opt/homebrew/opt/llvm/bin:$PATH"
python3.12 -m pip install --only-binary=:all: --target "$BUILD/tools" ziglang==0.14.1 pefile==2024.8.26 pyelftools==0.33
sh packaging/portable/compile.sh
python3.12 -IBu packaging/portable/build.py --fetch
PYTHONPATH="$BUILD/tools" python3.12 -Bu packaging/portable/validate.py
```

`--fetch` yalnız eksik dosyaları `deps.json` içinde sabitlenen HTTPS adreslerinden alır. Çalışma zamanları Astral python-build-standalone sürüm 20261215 kaynaklıdır. Wheel dosyaları PyPI kaynaklıdır. Her dosyanın SHA-256 özeti doğrulanır. `lock.py` yalnızca sürümler bilinçli olarak değiştirildiğinde, `$BUILD/win` ve `$BUILD/linux` altındaki seçilmiş bağımlılıkları resmî dağıtım kayıtlarıyla karşılaştırarak kilidi yenilemek içindir. Normal derlemede çalıştırmayın.

## Simge ve sürüm bilgisi

1.2.2 sürümünde Qt pencereleri, Windows başlatıcısı ve Linux menüsü aynı turkuaz simgeyi kullanır. Çalıştırma paketlerindeki model listesi derleme sırasında `catalog.py` içinden alınır. Model dosyaları pakete eklenmez.

Windows için 16–256 piksel arasında on boyut `assets/icon.ico` dosyasındadır. Linux için dokuz PNG boyutu `assets/linux/hicolor` altında bulunur. `menuye-ekle.sh` bu simgeleri geçerli kullanıcının XDG simge dizinine kurar. Uygulamayı taşırsanız kısayolu yenilemek için betiği yeniden çalıştırın.

Kaynak paket simgelerle birlikte gelir. Simge değiştiğinde macOS üzerinde ImageMagick ve `iconutil` kullanarak aşağıdaki adımları uygulayın. İlk komut için [macOS derleme](../mac/README.md) belgesindeki simge adımının tamamlanmış olması gerekir. Yalnızca Windows ve Linux boyutlarını yeniden oluşturmak için ilk komutu yol belirtmeden çalıştırabilirsiniz.

```sh
sh tools/portable-icons.sh .work/mac-arm64/icons/DecideAqua.icns
sh packaging/portable/compile.sh
python3.12 -IBu packaging/portable/build.py --output .work/portable
```

Salt okunur bir bağımlılık önbelleği kullanıyorsanız `compile.sh` için ayrı ve yazılabilir bir `BUILD` dizini ile Zig’in tam yolunu `ZIG` değişkeninde belirtin. Paketleme aşamasında `BUILD` değişkenini bağımlılık önbelleğine, `TUSGPT_LAUNCHER` değişkenini yeni başlatıcının tam yoluna ayarlayın. Derleyici, Windows sürüm bilgisini ve gömülü simgelerin kaynakla eşleştiğini denetler.

## Windows ekran kartı desteği

Windows’ta otomatik hesaplama varsayılandır. Model yönetimi içindeki Hesaplama menüsünden yalnızca işlemciyi kullanmayı seçebilirsiniz. Reranker, DXGI sıra numarasını [DirectML sağlayıcısına](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html) iletir. Uygun NVIDIA ve AMD kartları, ayrılmış belleği en fazla olan karttan başlayarak denenir. Kartın en az 6 GiB ayrılmış belleği olması uygulamadaki bir ön eleme ölçütüdür. Bu değer kullanılabilir bellek garantisi vermez. [DirectX 12 ve sürücü gereksinimleri](https://learn.microsoft.com/en-us/windows/ai/directml/dml) geçerlidir.

Kodlayıcının 16 bloğunun her biri için bellekte bir ONNX oturumu kurulur. Doğrulanmış ağırlıklar FP32 biçiminde hesaplamaya girer. Son normalizasyon, havuzlama, sözcük özellikleri ve sıralama CPU’da kalır. Her yüklemede sabit deneme belirteçleriyle ara durumların ve özet vektörün CPU’ya göre bağıl L2 farkı en çok 0,005 olabilir. Hata halinde GPU bağlantısı devreye alınmaz. ORT telemetrisi ve profilleme kapatılır. Dağıtım bildirimleri [Windows bileşenleri](windows-notices/Windows-Bilesenleri.txt) dosyasındadır.

Direct sürümlerinde aynı Windows sunucusu kullanılır. Vulkan eklentisi ayrı dizinde tutulur. Otomatik seçimde `GGML_BACKEND_PATH` aracılığıyla sürücü sorgulanır. `--list-devices` çıktısında uygun kart varsa bildirilen boş bellekten 2 GiB düşülüp modelin dosya boyutuna göre 1–21 katman seçilir. Girdi tek parça işlenir. Kısmi yükleme hız artışı garantisi vermez. Başlatma veya çıkarım hatasında işlemci yolu denenir. Çalışan alt süreç kapanırsa motor CPU ile yeniden açılır ve bekleyen istek işlemcide bir kez yeniden denenir.

## GGUF motoru

Sunucu, Windows Vulkan eklentisi ve işlemci kitaplıkları [ggml-org/llama.cpp b12359](https://github.com/ggml-org/llama.cpp/releases/tag/b12359) dağıtımından alınır. `llama.json` içindeki iki arşiv özeti GitHub sürüm kayıtlarıyla eşleşir. Derleme, Windows için `runtime/llama-server.exe` ve Linux için `runtime/llama-server` ile yanlarına sunucu bağımlılıklarını yerleştirir. İşlemciye uygun arka uç çalışma anında belirlenir. Windows arşivinde LLVM OpenMP bildirimi ve PySide6 wheel dağıtımından sağlanan Visual C++ çalışma zamanı da bulunur.

`runtime/BUILD.json` derlemenin tam kaynak kimliğini, arşiv adresini, özetleri ve Linux bağlantılarının hedeflerini içerir. `--output /path/to/review` deneme paketlerini dağıtım dizini dışında üretir.

## Doğrulama kapsamı

`build.py` kaynak sözdizimini, Windows PE makine türünü ve GUI alt sistemini, Linux ELF türünü, symlink hedeflerini ve pakete alınan dosyaların içeriklerini denetler. `validate.py` hedef Windows/Linux ortam işaretleriyle Python bağımlılıklarını ve başlıca yerel dinamik kütüphanelerin başvurularını inceler. Windows üzerinde LightGBM için gereken VCOMP140 ve MSVCP140, PySide6 wheel içindeki DLL'lerden sağlanır. Bu nedenle Windows paketinin site-packages dizininde `decide_runtime.pth` bulunur.

Platforma özgü çalıştırma testi ayrıca yapılmalıdır. Yayın adayı için her iki gerçek hedefte şu adımlar önerilir.

1. Paketi boşluk ve Türkçe karakter içeren bir klasöre çıkarın. Arayüzün ağ bağlantısı olmadan açıldığını doğrulayın.
2. Dört Reranker ve dört Direct sürümünü sırayla seçin. Uygulamanın dosyaları otomatik algılamasını ve desteklenen girdi sınırını açıkça göstermesini denetleyin. Reranker için başlangıç belirteci dahil 2.048 tokenlık bir olgunun işlenebildiğini, 2.049 tokenlık bir olguda ise metin kesilmeden uyarı verildiğini kontrol edin.
3. Kişisel veri içermeyen kısa bir girdide 1, 5 ve 10 öneriyi, ICD görünürlüğünü ve süreyi kontrol edin. Düğmelerin ve kapatma işleminin çalıştığını doğrulayın.
4. Windows’ta hem NVIDIA hem AMD üzerinde GPU tercihini açın. Aynı girdilerle CPU ve hızlandırılmış motorun ilk 10 sırasını, soğuk açılış süresini, ısınma sonrası gecikmesini ve tepe RAM/VRAM değerlerini karşılaştırın. GPU kapalıyken ve sürücü uygun değilken CPU yolunu kontrol edin. Özellikle 512 token üzerindeki girdileri sınayın.
5. Yanlış bir GGUF dosyasıyla reddi ve doğru dosyayla tekrar yüklemeyi deneyin. Yayımlanmış yetkili model kaynağı varsa indirme, iptal, sürdürme ve SHA-256 kontrolünü sınayın.
6. Model değişiminde önceki motorun, program kapanınca da tüm alt süreçlerin kapandığını doğrulayın.
