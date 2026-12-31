"""Interface text only. Never translate a case, an ICD title or a model file name."""
import re

_language = "tr"


def set_language(code):
    """Select the display language for the GUI process. Default to Turkish."""
    global _language
    _language = "en" if code == "en" else "tr"


def tr(turkish, english):
    return english if _language == "en" else turkish


_EN = {
    # Controller and model selection
    "Model bekleniyor": "Waiting for a model",
    "Model aranıyor": "Looking for a model",
    "Dosya doğrulanıyor": "Verifying file",
    "İndirme hazırlanıyor": "Preparing download",
    "İndiriliyor": "Downloading",
    "Doğrulanıyor": "Verifying",
    "İşlem durduruldu": "Stopped",
    "İşlem iptal edildi.": "Cancelled.",
    "Model bellekten çıkarıldı": "Model unloaded",
    "Tanılar sıralanıyor": "Ranking diagnoses",
    "Tanılar CPU ile sıralanıyor…": "Ranking diagnoses on the CPU…",
    "GPU durdu. Sıralama CPU ile yeniden başlatılıyor…": "The GPU stopped. Retrying on the CPU…",
    "Sıralama yarıda kaldı. Olgu metni korundu.": "Ranking was interrupted. Your case text is still available.",
    "Direct GGUF için macOS 13.3 veya üzeri gerekiyor. Bir Reranker modeli seçin.":
        "Direct GGUF requires macOS 13.3 or later. Choose a Reranker model.",
    "Bulunan dosya bu modelle eşleşmiyor. Doğru dosyayı seçin.":
        "The file found does not match this model. Choose the correct file.",
    "Model açılamadı. Dosyayı ve boş belleği kontrol edin.":
        "Could not load the model. Check the file and available memory.",
    "Yerel motor durdu. Modeli yeniden yükleyin.": "The local engine stopped. Reload the model.",
    # File verification and downloads
    "Bu model desteklenmiyor. Listeden bir model seçin.": "Unsupported model. Choose a model from the list.",
    "Dosya boyutu desteklenen modelle uyuşmuyor. İndirme eksik olabilir.":
        "The file size does not match a supported model. The download may be incomplete.",
    "Model kontrol sırasında değişti. Yeniden deneyin.": "The model file changed during verification. Try again.",
    "SHA-256 doğrulaması başarısız. Desteklenen bir TUSGPT-Decide dosyası seçin.":
        "SHA-256 verification failed. Choose a supported TUSGPT-Decide file.",
    "Model okunamadı. Dosya konumunu ve okuma iznini kontrol edin.":
        "Could not read the model. Check the file location and read permissions.",
    "HTTPS indirme bağlantısı veya Hugging Face kullanıcı/depo adını girin.":
        "Enter an HTTPS download URL or a Hugging Face username/repository name.",
    "Güvenli olmayan yönlendirme reddedildi.": "Blocked an insecure redirect.",
    "İndirme alanı kullanımda. Diğer indirme bitince tekrar deneyin.":
        "Another download is using this location. Try again when it finishes.",
    "Geçici dosya güvenli değil. Farklı bir klasör seçin.": "Unsafe temporary file. Choose a different folder.",
    "Geçici dosya kullanılamıyor. Farklı bir klasör seçin.": "Cannot use the temporary file. Choose a different folder.",
    "Sunucu hatalı bir dosya aralığı döndürdü. Bağlantıyı kontrol edin.":
        "The server returned an invalid file range. Check the download link.",
    "İndirme sunucusu beklenmeyen bir yanıt döndürdü.": "Unexpected response from the download server.",
    "Bağlantı seçilen model dosyasına ait değil.": "The link does not match the selected model file.",
    "İndirme yarım kaldı. Aynı bağlantıyla devam edebilirsiniz.":
        "Download interrupted. Use the same link to resume.",
    "Sunucunun gönderdiği dosya beklenenden büyük.": "The server sent a larger file than expected.",
    "Bu klasörde indirme yapılamıyor. Farklı bir klasör seçin.":
        "Cannot download to this folder. Choose another folder.",
    "Geçici dosya beklenenden büyük. Farklı bir klasör seçin.":
        "The temporary file is larger than expected. Choose a different folder.",
    "Model için yeterli boş alan yok. Başka bir klasör seçin.":
        "Not enough free space for the model. Choose a different folder.",
    "Geçici dosya değişti. Yeniden deneyin.": "The temporary file changed. Try again.",
    "Hugging Face dosyası erişime kapalı veya henüz hazır değil. "
    "Yetkili hesapla hf auth login yapın ya da indirilen dosyayı seçin.":
        "The Hugging Face file is private or unavailable. Run hf auth login with an authorized account "
        "or select a downloaded file.",
    "Bağlantı kurulamadı veya kesildi. İndirmeyi tekrar deneyin.":
        "The connection failed or was interrupted. Retry the download.",
    "Hedefte aynı adlı dosya var. Üzerine yazılmadı.":
        "A file with that name already exists in the destination. It was left unchanged.",
    "İndirme tamamlanamadı. Bağlantıyı, klasörü ve yazma iznini kontrol edin.":
        "Download failed. Check the link, folder and write permissions.",
    # Messages returned by the worker
    "1 ile 50.000 karakter arasında bir olgu girin.": "Enter a case between 1 and 50,000 characters long.",
    "Geçerli bir sıralama alınamadı. Metni kontrol edin veya modeli yeniden yükleyin.":
        "Could not get a valid ranking. Check the text or reload the model.",
    "CPU seçimi doğrulanamadı.": "Could not verify the CPU setting.",
    "Geçerli bir olgu metni girin.": "Enter a valid case description.",
    "Metin modelin sınırını aşıyor. Kısaltıp tekrar gönderin.": "The case exceeds the model limit. Shorten it and try again.",
    # Optional catalog expansion
    "Kategori": "Category",
    "İkincil kod": "Secondary code",
    "Dış neden": "External cause",
    "Kodlama": "Coding",
    "Başvuru": "Encounter",
    "Belirti": "Symptom",
    "Morfoloji": "Morphology",
    "Yerel kod dizini doğrulanamadı. Uygulamayı yeniden kurun.":
        "Could not verify the local code index. Reinstall the app.",
    "Yerel kod dizini eksik.": "The local code index is missing.",
    "Kod dizini geçersiz.": "Invalid code index.",
    "Geçersiz kod sıralaması.": "Invalid code ranking.",
}


def localize(text):
    """Translate known GUI status strings, including worker messages with variable values."""
    if _language != "en" or not text:
        return text
    if text in _EN:
        return _EN[text]
    # Preserve the exception class supplied by Controller.ended.
    base, _, detail = text.rpartition(" (")
    if base in _EN and detail.endswith(")") and detail[:-1].isidentifier():
        return _EN[base] + " (" + detail
    if match := re.fullmatch(r"(Doğrulanıyor|İndiriliyor) +(\d+,\d+ / \d+,\d+ GB)", text):
        return _EN[match[1]] + "  " + match[2].replace(",", ".")
    if re.fullmatch(r"\d+(?:,\d+)? (?:GB|GiB)", text):
        return text.replace(",", ".")
    if match := re.fullmatch(r"(\d{1,9}|\d{1,3}(?:\.\d{3}){1,2}) token", text):
        count = int(match[1].replace(".", ""))
        return f"{count:,} token" + ("" if count == 1 else "s")
    if match := re.fullmatch(r"((?:Reranker|GGUF) · [A-Za-z0-9_]+) (.+)", text):
        label, message = match.groups()
        if message == "yükleniyor…":
            return f"Loading {label}…"
        if message == "bulunamadı.":
            return f"{label} not found."
        if message == "bulunamadı. Dosyayı seçin veya indirin.":
            return f"{label} not found. Select a file or download it."
    if match := re.fullmatch(r"Sunucu HTTP (\d+) döndürdü\. Bağlantıyı ve erişimi kontrol edin\.", text):
        return f"The server returned HTTP {match[1]}. Check the link and access permissions."
    if match := re.fullmatch(r"Bu olgu (\d{1,9}) token içeriyor\. Sınır (\d{1,9}) token\.", text):
        return f"This case contains {int(match[1]):,} tokens. The limit is {int(match[2]):,} tokens."
    return text
