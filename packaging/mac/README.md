# TUSGPT-Decide 1.2.3 · macOS

İki mimari ayrı paketlenir. Apple Silicon sürümü MLX ve Metal kullanabilir. Metal erişilemezse işlemciye döner. Intel sürümü NumPy ile çalışır ve MLX içermez. Dört Reranker modeli uygulama içindeki sıralayıcıyı, dört Direct modeli de yerel llama.cpp sunucusunu kullanır. Ağırlıklar paketten ayrı tutulur.

| Hedef | Python 3.12 ortamı | Varsayılan çalışma klasörü |
| --- | --- | --- |
| Apple Silicon, arm64 | .venv | .work/mac-arm64 |
| Intel, x86_64 | .venv-intel | .work/mac-x86_64 |

Reranker için Apple Silicon hedefi macOS 12.3, Intel hedefi macOS 12.0. Direct sunucusu iki mimaride de macOS 13.3 gerektirir. MLX için macOS 14.0 ve Apple Silicon gerekir. Qt arayüzü [Qt 6.9](https://doc.qt.io/archives/qt-6.9/supported-platforms.html) kullanır.

Apple Silicon derlemesinde [bağımlılık sürümlerini](requirements.lock) kurun. NumPy, SciPy, MLX ve MLX Metal için [arm-wheels.json](arm-wheels.json) içindeki dört wheel dosyasını ve SHA-256 özetini kullanın. Aynı sürümün derleme makinesi için seçilen farklı bir wheel dosyası asgari macOS sürümünü yükseltebilir. MAC_PYTHON ile eşleşen ortamın yorumlayıcısını, MAC_LIBOMP ile düşük sürüm hedefli arm64 LLVM OpenMP dosyasını seçin. Bu dağıtım [CPython 3.12.16 arm64](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) ve macOS 11.0 hedefli libomp kullandı. Intel için aşağıdaki gömülü Python yöntemini kullanın.

Komutlar uygulama kaynak dizininden çalıştırılır. [llama.json](llama.json) her hedefe karşılık gelen b12359 arşivini, boyutunu, adresini ve SHA-256 özetini içerir. Arşivi `.work` altına listedeki adla yerleştirin veya `MAC_RUNTIME_ARCHIVE` ile yolunu belirtin. Apple Silicon için daha eski `.work/runtime.tar.gz` önbelleği de desteklenir. Derleme varsayılan olarak çevrimdışıdır. Eksik arşivi belirtilen kaynaktan almak için derleme komutuna `--fetch` eklenebilir.

```sh
MAC_ARCH=arm64 sh packaging/mac/build.sh
```

Her komut kendi çalışma klasöründe `bundle/TUSGPT-Decide.app` ve mimariye özgü ZIP üretir. `MAC_BUILD_DIR` ile ayrı bir klasör seçebilirsiniz. Kurulu uygulama ve dağıtım klasörü değiştirilmez. Betik yerel imzayı, mimariyi ve uygulama sürümünü kontrol eder, ardından ZIP için SHA-256 özetini yazdırır. Yerel imza Apple Developer ID veya noter onayı sağlamaz. Yayından önce gerçek hedef cihazlarda açılışı ve modelleri kontrol edin.

## Simge

Kaynak çizim `DecideIcon.png` dosyasıdır. Derleme, çizim ve iki derlenmiş simge dosyasının SHA-256 değerleri uyuyorsa `compiled` altındaki mevcut kataloğu kullanır. Yeni çizim için Xcode 26 veya üstüyle simgeyi üretin ve görünümünü doğrulayın.

```sh
MAC_REBUILD_ICONS=1 MAC_ICON_OUTPUT="$PWD/.work/mac-arm64/icons" sh packaging/mac/icons.sh
sh tools/portable-icons.sh .work/mac-arm64/icons/DecideAqua.icns
```

Yeni simgeyi kaynak paketine almak için iki çıktıyı `packaging/mac/compiled` altına kopyalayın. Ardından aşağıdaki manifesti yenileyin ve [Windows başlatıcısını](../portable/README.md) tekrar derleyin.

```sh
cd packaging/mac
shasum -a 256 DecideIcon.png compiled/Assets.car compiled/DecideAqua.icns > compiled/SHA256SUMS
```

## Intel Mac için gömülü Python

`TUSGPT-Decide-macOS-x86_64.zip` macOS 12 ve üstü içindir. Başlatıcı, uygulamanın Frameworks klasöründeki CPython 3.12.16 kitaplığına bağlanır. Grafik arayüz ve model işlemi aynı uygulama dosyasını kullanır. Sistem Python’ı, kullanıcı paketleri ve Python ortam değişkenleri arama yoluna eklenmez.

Xcode komut satırı araçlarını ve Apple Silicon üzerinde Rosetta’yı hazırlayın. [Python 3.12.16](https://www.python.org/ftp/python/3.12.16/Python-3.12.16.tar.xz) ve [OpenSSL 3.5.10](https://deb.debian.org/debian/pool/main/o/openssl/openssl_3.5.10.orig.tar.gz) arşivlerini `SOURCE_DIR` klasörüne koyun. `XZ_INCLUDE` değişkeni liblzma başlık dizinini gösterir. SDK başlıkları sağlıyorsa bu ayara gerek yoktur. Çalışma yolunda boşluk kullanmayın. Betik kaynak özetlerini doğrular ve yalnızca çalışma klasöründe derleme yapar.

`.venv` içinde universal2 Qt ve [requirements.lock](requirements.lock) bağımlılıkları bulunmalıdır. [wheels.json](intel/wheels.json) listesindeki dört Intel dosyasını PyPI’dan alıp `WHEEL_DIR` klasörüne koyun. `MAC_LIBOMP` Intel mimarisini destekleyen LLVM OpenMP kitaplığını göstermelidir.

```sh
export INTEL_LLAMA_ARCHIVE="$SOURCE_DIR/llama-b12359-bin-macos-x64.tar.gz"
sh packaging/mac/intel/runtime.sh "$SOURCE_DIR" .work/intel-runtime
.venv/bin/python -IB packaging/mac/intel/build.py \
  --site .venv/lib/python3.12/site-packages --wheels "$WHEEL_DIR" \
  --runtime .work/intel-runtime --libomp "$MAC_LIBOMP" --output .work/intel-dist
```

Paketleyici bağımlılıkların ve yerel imzanın kontrolünden sonra geçici bir kullanıcı dizininde gömülü yorumlayıcıyı sınar. Çıkan arşivi farklı bir konuma açıp uygulamanın `Contents/MacOS/TUSGPT-Decide` dosyasını `--check-host` ve yerel model varsa `--self-test reranker` ile çalıştırın.

Intel uygulaması doğrulanmış llama.cpp arşivini içerir. [Intel kullanım notları](intel/Intel-Mac.txt)

## Universal

Tek uygulama içindeki başlatıcı, işletim sisteminin seçtiği mimariyle eşleşen gömülü uygulamaya geçer. ARM ve Intel paketlerinin sürüm numaraları ve kimlikleri aynı olmalıdır. Aşağıdaki komutları iki uygulamanın yerel imzaları doğrulandıktan sonra çalıştırın.

```sh
ditto -x -k .work/intel-dist/TUSGPT-Decide-macOS-x86_64.zip .work/intel-unpacked
.venv/bin/python -IB packaging/mac/universal.py \
  --arm64 .work/mac-arm64/bundle/TUSGPT-Decide.app \
  --x86_64 .work/intel-unpacked/TUSGPT-Decide-Intel/TUSGPT-Decide.app \
  --output dist
```

Arşivi boş bir klasöre çıkarın. Yerel imzayı ve iki mimariyi doğrulayın. Rosetta kurulu Apple Silicon üzerinde her iki başlatıcıyı yerel bir Reranker ile sınayabilirsiniz.

```sh
codesign --verify --deep --strict --all-architectures TUSGPT-Decide.app
arch -arm64 TUSGPT-Decide.app/Contents/MacOS/TUSGPT-Decide --self-test reranker
arch -x86_64 TUSGPT-Decide.app/Contents/MacOS/TUSGPT-Decide --self-test reranker
```
