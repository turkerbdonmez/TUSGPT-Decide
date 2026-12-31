"""Fictional Turkish cases for the desktop demo. Only the text goes to inference."""
import random

EXAMPLES = (
    "45 yaşında erkek hasta, altı ay önce sağ diz altı amputasyonu geçirmiş. Özellikle geceleri sağ ayağında ve ayak parmaklarında yanma, batma ve elektrik çarpması gibi ağrılar tarifliyor. Ağrıyı güdüğünde değil, artık mevcut olmayan ayağında hissettiğini söylüyor. Muayenede güdükte kızarıklık, ödem veya hassasiyet yok.",
    "43 yaşındaki terzi, geceleri sağ elinin baş, işaret ve orta parmaklarındaki uyuşmayla uyanıyor. Elini sallayınca rahatlıyor. Serçe parmağında yakınması yok. Sinir iletim çalışmasında median sinirin el bileği düzeyinde yavaşladığı görülüyor.",
    "29 yaşındaki kadın son bir yılda altı kez benzer yakınmalar yaşamış. Önce görüş alanında yavaşça genişleyen parlak zikzaklar beliriyor. Yaklaşık 20 dakika içinde bunlar kaybolurken tek taraflı, zonklayıcı baş ağrısı başlıyor. Bulantı ve ışıktan rahatsızlık eşlik ediyor. Ataklar 8–12 saat sürüyor.",
    "Eşi, 52 yaşındaki erkeğin geceleri gürültülü horladığını ve solunumunun sık sık durup ardından derin bir nefesle yeniden başladığını anlatıyor. Sabahları dinlenmemiş kalkıyor, toplantılarda uyukluyor. Uyku kaydında hava akımı kesildiğinde göğüs ve karın hareketlerinin sürdüğü görülüyor.",
    "57 yaşındaki kadın yatakta sağa dönerken veya üst rafa uzanırken odanın döndüğünü hissediyor. Yakınması 20 saniye içinde geçiyor. İşitme kaybı ve kulak çınlaması yok. Sağ Dix-Hallpike manevrasından birkaç saniye sonra kısa süreli yukarı vuran rotatuvar nistagmus izleniyor.",
    "İki yaşındaki çocuk, iki günlük burun akıntısından sonra gece havlar tarzda öksürükle uyanmış. Sesi kısık. Ağladığında nefes alırken tiz bir ses duyuluyor, sakinleştiğinde kayboluyor. Ateşi 37,8 °C. Salya akması ve yutma güçlüğü yok.",
    "39 yaşındaki kadın bir yıldır hem su hem katı gıdaları yutarken göğsünde takılma hissediyor. Geceleri ağzına sindirilmemiş yiyecek geliyor. Endoskopide kitle yok. Manometride yemek borusunda peristaltizm izlenmiyor ve alt özofagus sfinkteri yutkunmayla yeterince gevşemiyor.",
    "Sekiz yaşındaki çocukta aylardır karında şişkinlik, kötü kokulu hacimli dışkı ve büyümede yavaşlama var. Total IgA normal, doku transglutaminaz IgA düzeyi belirgin yüksek. Çocuk olağan beslenmesine devam ederken alınan duodenum biyopsisinde villuslarda düzleşme ve kript hiperplazisi görülüyor.",
    "Beş haftalık erkek bebek, beslenme sonrası giderek şiddetlenen fışkırır tarzda safrasız kusma nedeniyle getiriliyor. Kustuktan hemen sonra yeniden emmek istiyor. Kilo alımı durmuş. Ultrasonografide mide çıkışındaki kas tabakası 5 mm kalınlıkta, kanal uzunluğu 19 mm ve duodenuma geçiş belirgin azalmış.",
    "Altı aydır kilo kaybeden 34 yaşındaki kadın, ayağa kalkınca başının döndüğünü ve çok tuzlu yiyecekler istediğini söylüyor. Avuç içi çizgileri ve ağız mukozası koyulaşmış. Sodyum düşük, potasyum yüksek. Sabah kortizolü çok düşükken ACTH düzeyi belirgin yüksek.",
    "Yedi yaşındaki çocukta ateş ve boğaz ağrısından bir gün sonra gövdeden başlayan, dokununca zımpara hissi veren kırmızı döküntü ortaya çıkıyor. Dili çilek görünümünde, ağız çevresi soluk. Boğazda A grubu streptokok antijeni pozitif.",
    "37 yaşındaki kampçı, bacağından kene çıkardıktan on gün sonra aynı yerde beliren kızarıklıkla başvuruyor. Leke beş günde 14 cm çapa ulaşmış. Kenarları daha kırmızı, ortası soluk. Kaşıntısı yok. Hafif ateş ve kas ağrısı eşlik ediyor.",
    "64 yaşındaki kadının sağ göğsünde iki gündür yanma ve dokunmakla ağrı var. Sabah aynı bölgede sırttan öne uzanan bir şerit boyunca kümeler hâlinde içi su dolu kabarcıklar çıkmış. Döküntü orta hattı geçmiyor. Başka bir yakınması yok.",
    "26 yaşındaki öğrenci üç haftadır geceleri uykudan uyandıran kaşıntıdan yakınıyor. Ev arkadaşlarında da aynı sorun başlamış. Parmak aralarında ve el bileklerinin iç yüzlerinde ince, kıvrımlı tünellerle küçük kırmızı kabarıklıklar görülüyor.",
    "63 yaşındaki erkek halsizlik, dilde yanma ve ayaklarında uyuşma nedeniyle başvuruyor. Hemoglobin 8,8 g/dL, MCV 117 fL. Yaymada hipersegmente nötrofiller var. B12 düzeyi düşük, folat normal. İntrinsik faktöre karşı antikor pozitif.",
    "65 yaşındaki kadın karanlık bir salonda aniden gelişen şiddetli sağ göz ağrısı, bulanık görme ve bulantıyla başvuruyor. Işıkların çevresinde renkli halkalar görüyor. Sağ göz kızarık, kornea ödemli, pupilla orta genişlikte ve ışığa yanıtsız. Göz içi basıncı 52 mmHg, ön kamara her iki gözde sığ.",
    "35 yaşındaki erkeğin dirsek ve dizlerinin dış yüzlerinde yıllardır tekrarlayan, sınırları belirgin kırmızı plaklar var. Üzerlerinde kalın, gümüş renkli pullar görülüyor. Saçlı deride de benzer alanlar ve tırnaklarda iğne ucu büyüklüğünde çukurcuklar saptanıyor.",
    "Bebeğini kaldırırken sağ el bileğinin başparmak tarafında ağrı hisseden 32 yaşındaki kadında radius stiloidi üzerinde hassasiyet var. Başparmak avuç içine alınıp el bileği serçe parmak yönünde büküldüğünde aynı ağrı belirginleşiyor. Uyuşma yok.",
    "28 yaşındaki kadın iki gündür sık ve az miktarda idrara çıkıyor. İdrar yaparken yanma, kasık kemiğinin üzerinde baskı hissi var. Ateş, yan ağrısı ve vajinal akıntı yok. İdrarda nitrit ve lökosit esteraz pozitif, kültürde Escherichia coli ürüyor.",
    "15 yaşındaki erkek aniden başlayan sol testis ağrısı ve kusmayla başvuruyor. Sol testis yukarıda ve yatay konumda. Solda kremaster refleksi alınamıyor. Renkli Doppler incelemesinde sol testiste kan akımı izlenmiyor.",
)


def next_example(prefs):
    """Remember only numeric positions, even when the app is restarted."""
    key = "examples/remaining_v1"
    try:
        last, *remaining = map(int, prefs.value(key, "", type=str).split(","))
        ids = {last, *remaining}
        if len(ids) != len(remaining) + 1 or min(ids) < 0 or max(ids) >= len(EXAMPLES):
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        last, remaining = None, []
    if not remaining:
        remaining = list(range(len(EXAMPLES)))
        random.shuffle(remaining)
        if remaining[-1] == last:
            remaining[0], remaining[-1] = remaining[-1], remaining[0]
    index = remaining.pop()
    prefs.setValue(key, ",".join(map(str, [index, *remaining])))
    return EXAMPLES[index]
