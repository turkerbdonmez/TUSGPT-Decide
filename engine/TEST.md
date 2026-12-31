# Reranker motoru · Masaüstü uygulaması

İşlemci ve Metal yolları aynı Reranker ağırlıklarını, Bilge tokenizer'ını, LightGBM modellerini ve dört CE başlığını kullanır. Sonuçta 10 farklı tanı grubu vardır. Arayüz istenen ilk 1–10 satırı sunar. Çıktıda kalibre edilmiş olasılık bulunmaz.

## Çalışma ortamı

- 64 bit Python 3.12 ve üst klasördeki sabit NumPy, SciPy, GGUF, LightGBM ve tokenizers paketleri gerekir. Uygulamayla dağıtımda LightGBM'in yerel kütüphanesi de gereklidir.
- Apple Silicon ve uygun MLX Metal kurulumunda otomatik seçim Metal kullanır. İşlemci seçimi NumPy ve FP32 birikimini kullanır. Windows ve Linux için MLX gerekmez.
- Bu motor `TUSGPT-Decide-Reranker-` önekli BF16, Q8_0, Q6_K ve Q4_K_M dosyalarından birini kullanır. Aynı hassasiyetle adlandırılan bağımsız GGUF sürümleri ayrı bir motorla çalışır. Yüklemeden önce model ailesi, seçilen sürüm, boyut ve SHA-256 değeri [katalog](../catalog.py) ile karşılaştırılır.
- Q4_K_M dosyasında Q4_K ve Q6_K blokları birlikte kullanılır. CPU, sıkıştırılmış ağırlıkları katmanlar işlendikçe çözer. Metal, matrisleri FP16 olarak hazırlar. DirectML, ONNX bloklarına FP32 ağırlıklar verir. Üçü de gömme tablosundan yalnızca istenen satırları açar. Bellek kullanımı arka uca göre değişir.
- Reranker dosyasında Türkçe tanı adlarının yerinde yalnız kodlar bulunur. Uygulamaya dahil edilen `titles_tr.py` görünür 10.317 kodun Türkçe başlığını yalnızca sıralama bittikten sonra ekler. Kaynak dizindeki hiçbir olguya çalışma anında erişilmez. Harici yayın öncesinde SKRS başlıklarının dağıtım hakları ayrıca değerlendirilmelidir.
- Token sayısında başlangıç belirteci dahil edilir. 2.048 üzerindeki girdiler kısaltılmadan reddedilir. Süre, model yüklendikten sonra tek çağrının çalışma süresidir. Bellek, motor işleminin tepe yerleşik belleğidir. Windows için tepe çalışma kümesi kullanılır.

## Tekrar çalıştırma

Uygulamanın Python ortamı açıkken bu dizinden çalıştırın.

```sh
python -IB verify_engine.py "/tam/yol/TUSGPT-Decide-Reranker-BF16.gguf"
```

Apple Silicon üzerinde ilk çalıştırıcının kaynak kodu da eldeyse komutun sonuna `--reference "/tam/yol/Reranker/runner/main.py"` eklenebilir. Bu seçenek, karşılaştırma için güvenilen yerel betiği çalıştırır.

## 31 Aralık 2026 · Dört Reranker sürümü

Uygulama kök dizininden model gerektirmeyen birim testlerini ve isteğe bağlı yerel motor testlerini çalıştırabilirsiniz.

```sh
python -IB tests/test_reranker_quants.py -v
TUSGPT_TEST_RERANKER_DIR="/modeller" python -IB tests/test_reranker_quants.py -v
```

Klasör dört Reranker dosyasını içermelidir. Farklı konumlar için `TUSGPT_TEST_RERANKER`, `TUSGPT_TEST_RERANKER_Q8`, `TUSGPT_TEST_RERANKER_Q6` ve `TUSGPT_TEST_RERANKER_Q4` ayrı ayrı tam dosya yollarını alır.

Dört Reranker sürümünün CPU işçileri 2.048 tokenı kabul etti, 2.049 tokenı reddetti, ardından kısa girdide 10 benzersiz kod ve Türkçe başlık döndürdü. Üç kısa girdi ile dört sürümde yapılan 12 karşılaştırmada sınır değişikliğinden önce ve sonra ilk 10 kod ve başlık aynı sıradaydı. Tekrarlanan sözcüklerle yapılan sınır testinden ayrı olarak 6.406 karakterlik kurgusal bir olgu da sınandı. Bu kontroller uzun metinlerdeki tanısal başarıyı ölçmez.

Windows için ONNX grafiği CPU sağlayıcısıyla sınandı. BF16 ve 2.048 tokenda NumPy ile aynı ilk 10 kodu verdi. Bunlar fiziksel GPU testlerinin yerini tutmaz. Bu oturumda Metal görünmediği için otomatik seçim CPU’ya geçti. Windows ve Linux üzerinde yerel çalışma sınanmadı.

## 30 Aralık 2026 · Mac Studio M4 Max · BF16

İşlev testi, klinik hedefi veya cevap anahtarı olmayan 12 yapay ifadeyle yapıldı. Özgün çalıştırıcıyla masaüstü Metal yolunun ilk 10 kod sırası 12 örneğin 12'sinde aynıydı. Mac üzerindeki NumPy ve Metal yolları arasında ilk sıra 12/12, ilk beş kümesi 11/12, sıralı ilk on 7/12 eşleşti. İşlemci ile Metal hesaplarının hassasiyet farkı nedeniyle yakın adayların sırası değişebilir. Bu sayılar tanı doğruluğunu ölçmez.

Önceki sürümün bu tarihli testinde iki yol da 768 tokenlık girdiyi kabul etti ve 769 tokenı, boş veya geçersiz girdiyi ve yanlış model dosyasını reddetti. Uygulamanın ayrı Python ortamında her iki işçi sürecinde sırasıyla yükleme, token sayımı, sınır aşımı ve sonraki geçerli girdide on Türkçe başlıkla sıralama yanıtı doğrulandı. Windows ve Linux üzerinde yerel çalışma bu test kapsamında sınanmadı.
