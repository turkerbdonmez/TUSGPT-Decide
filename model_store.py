"""Offline discovery and opt-in HTTPS download. No model URL or prompt is saved."""
from __future__ import annotations

import hashlib
import http.client
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import time
from urllib import error, parse, request

from catalog import Model, MODELS

# Compatibility defaults for single-model entry points.
NAME = MODELS["reranker"].name
SHA256 = MODELS["reranker"].sha256
SIZE = MODELS["reranker"].size
DEFAULT_URL = MODELS["reranker"].url
_BLOCK = 2 * 1024 * 1024


class Cancelled(Exception):
    """User cancellation. A partial download can be resumed."""


class StoreError(ValueError):
    """Sanitized error suitable for a local UI."""


class _BadDigest(StoreError):
    pass


def _select(model: Model | None) -> Model:
    if model is None:
        return MODELS["reranker"]
    if not isinstance(model, Model) or MODELS.get(model.key) != model:
        raise StoreError("Bu model desteklenmiyor. Listeden bir model seçin.")
    return model


def default_url(model: Model | None = None) -> str:
    """Optional release repository or direct HTTPS URL template. No network activity."""
    model = _select(model)
    return (os.getenv("TUSGPT_DECIDE_URL") or model.url).strip().replace("{filename}", model.name)


def model_dir() -> Path:
    """Default user-writable model directory. Does not create anything."""
    if val := os.getenv("TUSGPT_DECIDE_MODELS"):
        return Path(val).expanduser().absolute()
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.getenv("LOCALAPPDATA") or home / "AppData/Local")
    elif sys.platform == "darwin":
        base = home / "Library/Application Support"
    else:
        base = Path(os.getenv("XDG_DATA_HOME") or home / ".local/share")
    return base / "TUSGPT-Decide" / "models"


def _dirs(root: Path):
    try:
        with os.scandir(root) as entries:
            for entry in entries:
                if not entry.name.startswith(".") and entry.is_dir(follow_symlinks=False):
                    yield Path(entry.path)
    except OSError:
        return


def _files(root: Path, model: Model, explicit=False):
    yield root / model.name
    try:
        with os.scandir(root) as entries:
            for f in entries:
                name = f.name.lower()
                if name.startswith(".") or name.endswith((".part", ".download", ".crdownload", ".tmp")):
                    continue
                if explicit or name.endswith(".gguf"):
                    yield Path(f.path)
    except OSError:
        return


def _project_folders(root: Path):
    yield root
    yield from _dirs(root)


def _volumes(model: Model):
    """Check only the two named application directories on each mounted volume."""
    if sys.platform == "darwin":
        for volume in _dirs(Path("/Volumes")):
            for location in ("Models", "Release/Models"):
                yield from _files(volume / "TUSGPT-Decide" / location, model)


def _paths(preferred, model):
    home = Path.home()
    for hint in (preferred, os.getenv("TUSGPT_DECIDE_MODEL")):
        if not hint:
            continue
        try:
            path = Path(hint).expanduser().absolute()
            if path.is_dir():
                yield from _files(path, model, True)
            else:
                yield path
        except (OSError, ValueError, RuntimeError):
            continue
    yield from _files(model_dir(), model)
    app = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    roots = [app]
    if base := os.getenv("TUSGPT_APP_ROOT"):
        roots.append(Path(base).expanduser().absolute())
    if app.name == "src":
        roots.append(app.parent)
    if sys.platform == "darwin" and app.name == "MacOS" and app.parent.name == "Contents":
        outer = app.parents[2]
        if outer.name == "Helpers" and outer.parent.name == "Contents" and outer.parent.parent.suffix == ".app":
            outer = outer.parent.parent.parent
        roots.append(outer)
    for root in roots:
        for d in (root, root / "models", root / "Models"):
            yield from _files(d, model)
        for d in _dirs(root / "models"):
            yield from _files(d, model)
    for folder in _project_folders(home / "TUSGPT-Decide" / "models"):
        yield from _files(folder, model)
    yield from _volumes(model)
    # Do not walk the home directory or unrelated projects.
    downloads = home / "Downloads"
    for file in _files(downloads, model):
        if file.name.lower().startswith(("tusgpt", "direct")):
            yield file
    for sub in _dirs(downloads):
        if sub.name.lower().startswith("tusgpt-decide"):
            yield from _files(sub, model)
    for base in (home / ".lmstudio/models", home / ".cache/lm-studio/models"):
        yield from _files(base, model)
        for owner in _dirs(base):
            yield from _files(owner, model)
            for repo in _dirs(owner):
                yield from _files(repo, model)
    default = Path(os.getenv("HF_HOME") or Path(os.getenv("XDG_CACHE_HOME") or home / ".cache") / "huggingface")
    hubs = [default / "hub", home / ".cache/huggingface/hub"]
    hubs += [Path(os.environ[k]) for k in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE") if os.getenv(k)]
    for cache in dict.fromkeys(hubs):
        for repo in _dirs(cache.expanduser()):
            if not repo.name.startswith("models--"):
                continue
            for _, digest in model.identities:
                yield repo / "blobs" / digest
            if "decide" in repo.name.lower() or "tusgpt" in repo.name.lower():
                for commit in _dirs(repo / "snapshots"):
                    yield from _files(commit, model)
    for base in (home / ".ollama/models", Path(os.getenv("OLLAMA_MODELS") or home / ".ollama/models")):
        for _, digest in model.identities:
            yield base / "blobs" / ("sha256-" + digest)


def discover(preferred: str = "", model: Model | None = None) -> list[Path]:
    """Return possible files in priority order. Verify integrity before use."""
    return list(candidates(preferred, model))


def candidates(preferred: str = "", model: Model | None = None):
    """Stop at the first verified model to avoid visiting unrelated locations."""
    model = _select(model)
    sizes = {n for n, _ in model.identities}
    seen = set()
    for path in _paths(preferred, model):
        try:
            info = path.stat()
            if not stat.S_ISREG(info.st_mode) or info.st_size not in sizes:
                continue
            key = (info.st_dev, info.st_ino) if info.st_ino else str(path.resolve())
            if key not in seen:
                seen.add(key)
                yield path.absolute()
        except (OSError, ValueError, RuntimeError):
            continue


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled("İşlem iptal edildi.")


def _reporter(progress, phase, total):
    tick = 0.0

    def update(n):
        nonlocal tick
        now = time.monotonic()
        if progress and (n in (0, total) or not tick or now - tick > .10):
            progress(n, total, phase)
            tick = now
    return update


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def detect(path, progress=None, cancel=None) -> tuple[Path, Model]:
    """Identify an explicitly selected file in a single size-filtered hash pass."""
    return _identify(path, MODELS.values(), progress, cancel)


def verify(path, progress=None, cancel=None, model: Model | None = None) -> Path:
    """Restrict verification to the selected edition and its approved identities."""
    return _identify(path, (_select(model),), progress, cancel)[0]


def _identify(path, allowed, progress, cancel) -> tuple[Path, Model]:
    _check(cancel)
    try:
        path = Path(path).expanduser().absolute()
        before = path.stat()
        size = before.st_size
        valid = {h: m for m in allowed for n, h in m.identities if n == size}
        if not stat.S_ISREG(before.st_mode) or not valid:
            raise StoreError("Dosya boyutu desteklenen modelle uyuşmuyor. İndirme eksik olabilir.")
        update = _reporter(progress, "Doğrulanıyor", size)
        digest = hashlib.sha256()
        update(0)
        with path.open("rb") as f:
            start = _stamp(os.fstat(f.fileno()))
            count = 0
            while True:
                _check(cancel)
                block = f.read(_BLOCK)
                if not block:
                    break
                digest.update(block)
                count += len(block)
                update(count)
            _check(cancel)
            if not (_stamp(before) == start == _stamp(os.fstat(f.fileno())) == _stamp(path.stat())):
                raise StoreError("Model kontrol sırasında değişti. Yeniden deneyin.")
        model = valid.get(digest.hexdigest())
        if count != size or model is None:
            raise _BadDigest("SHA-256 doğrulaması başarısız. Desteklenen bir TUSGPT-Decide dosyası seçin.")
        return path, model
    except StoreError:
        raise
    except (OSError, ValueError, RuntimeError):
        raise StoreError("Model okunamadı. Dosya konumunu ve okuma iznini kontrol edin.") from None


def _url(value, model=None, redirect=False):
    model = _select(model)
    value = value.strip().replace("{filename}", model.name) if not redirect else value
    if re.fullmatch(r"[a-zA-Z0-9][\w.-]*/[a-zA-Z0-9][\w.-]*", value):
        value = "https://huggingface.co/" + value
    try:
        parts = parse.urlsplit(value)
        if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                or parts.password is not None or "\\" in value or any(c.isspace() for c in value)
                or (parts.port is not None and parts.port == 0)):
            raise ValueError
        value.encode("ascii")
    except (ValueError, UnicodeError):
        raise StoreError("HTTPS indirme bağlantısı veya Hugging Face kullanıcı/depo adını girin.") from None
    path = parts.path
    if redirect:
        return parts._replace(fragment="").geturl()
    if parts.hostname in ("huggingface.co", "www.huggingface.co", "hf.co"):
        path = path.rstrip("/")
        if re.fullmatch(r"/[\w.-]+/[\w.-]+", path):
            path += "/resolve/main/" + model.name
        elif re.fullmatch(r"/[^/]+/[^/]+/tree/[^/]+(?:/.*)?", path):
            path = path.replace("/tree/", "/resolve/", 1) + "/" + model.name
        elif re.fullmatch(r"/[^/]+/[^/]+/(resolve|blob)/[^/]+", path):
            path += "/" + model.name
        path = re.sub(r"^(/[^/]+/[^/]+)/blob/", r"\1/resolve/", path)
    elif path.endswith("/"):
        path += model.name
    return parts._replace(path=path, fragment="").geturl()


class _HTTPSOnly(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if parse.urlsplit(newurl).scheme != "https":
            raise StoreError("Güvenli olmayan yönlendirme reddedildi.")
        return super().redirect_request(req, fp, code, msg, headers, _url(newurl, redirect=True))


def _hf_read_token():
    """Read the user's HF login only after a private catalog download requires it."""
    if os.getenv("HF_HUB_DISABLE_IMPLICIT_TOKEN", "").upper() in {"1", "TRUE", "YES", "ON"}:
        return ""
    value = os.getenv("HF_TOKEN") or os.getenv("HUGGING_FACE_HUB_TOKEN")
    if not value:
        try:
            cache = Path(os.getenv("XDG_CACHE_HOME") or Path.home()/".cache")
            folder = Path(os.getenv("HF_HOME") or cache/"huggingface")
            token_file = Path(os.getenv("HF_TOKEN_PATH") or folder/"token").expanduser()
            if not token_file.is_file() or token_file.stat().st_size > 1024:
                return ""
            value = token_file.read_text(encoding="ascii")
        except (OSError, UnicodeError, ValueError, RuntimeError):
            return ""
    value = value.strip()
    return value if re.fullmatch(r"hf_[a-zA-Z0-9._~+/-]{12,4090}={0,2}", value) else ""


def _open(url, offset):
    headers = {"User-Agent": "TUSGPT-Decide/1", "Accept-Encoding": "identity"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    opener = request.build_opener(_HTTPSOnly())
    req = request.Request(url, headers=headers)
    try:
        return opener.open(req, timeout=30)
    except error.HTTPError as exc:
        # A token is never sent to a custom endpoint, a redirect target, or a public download.
        if (exc.code not in (401, 403, 404) or exc.geturl() != url
                or not any(m.url == url for m in MODELS.values())):
            raise
        token = _hf_read_token()
        if not token:
            raise
        exc.close()
    retry = request.Request(url, headers=headers)
    retry.add_unredirected_header("Authorization", "Bearer " + token)
    return opener.open(retry, timeout=30)


def _publish(part, destination):
    """Atomic and exclusive publication, including on removable filesystems."""
    if os.name == "nt":
        os.rename(part, destination)  # Windows rename fails when destination exists.
        return
    try:
        os.link(part, destination)
    except FileExistsError:
        raise
    except OSError:
        # FAT/exFAT lacks hard links. Use exclusive native rename where available.
        import ctypes
        lib = ctypes.CDLL(None, use_errno=True)
        src, dst = os.fsencode(part), os.fsencode(destination)
        if sys.platform == "darwin" and hasattr(lib, "renamex_np"):
            rc = lib.renamex_np(src, dst, 4)  # RENAME_EXCL
        elif sys.platform.startswith("linux") and hasattr(lib, "renameat2"):
            rc = lib.renameat2(-100, src, -100, dst, 1)  # AT_FDCWD, RENAME_NOREPLACE
        else:
            raise
        if rc != 0:
            raise OSError(ctypes.get_errno(), "rename")
    else:
        part.unlink()


def _lock(stream):
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise StoreError("İndirme alanı kullanımda. Diğer indirme bitince tekrar deneyin.") from None


def _managed(path):
    """Managed file only, no symlinks, no shared hardlinks, no truncation."""
    if os.path.lexists(path):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise StoreError("Geçici dosya güvenli değil. Farklı bir klasör seçin.")
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) |
                 getattr(os, "O_BINARY", 0), 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or _stamp(info) != _stamp(path.lstat()):
            raise StoreError("Geçici dosya kullanılamıyor. Farklı bir klasör seçin.")
        return os.fdopen(fd, "r+b")
    except BaseException:
        os.close(fd)
        raise


def _stream(url, stream, offset, progress, cancel, model):
    update = _reporter(progress, "İndiriliyor", model.size)
    update(offset)
    _check(cancel)
    with _open(url, offset) as reply:
        if reply.status == 206:
            expected = f"bytes {offset}-{model.size - 1}/{model.size}"
            if reply.headers.get("Content-Range") != expected:
                raise StoreError("Sunucu hatalı bir dosya aralığı döndürdü. Bağlantıyı kontrol edin.")
        elif reply.status == 200:
            offset = 0
        else:
            raise StoreError("İndirme sunucusu beklenmeyen bir yanıt döndürdü.")
        length = reply.headers.get("Content-Length")
        if ((length is not None and length != str(model.size - offset))
                or reply.headers.get("Content-Encoding", "identity").lower() != "identity"):
            raise StoreError("Bağlantı seçilen model dosyasına ait değil.")
        # A server can ignore Range. Keep the original partial until we have a valid full reply.
        stream.seek(offset)
        done = offset
        while done < model.size:
            _check(cancel)
            block = reply.read(min(_BLOCK, model.size - done))
            if not block:
                raise StoreError("İndirme yarım kaldı. Aynı bağlantıyla devam edebilirsiniz.")
            _check(cancel)
            if not done:
                stream.truncate(0)
            stream.write(block)
            done += len(block)
            update(done)
        if reply.read(1):
            raise StoreError("Sunucunun gönderdiği dosya beklenenden büyük.")
        stream.flush()
        os.fsync(stream.fileno())


def has_partial(folder, model):
    work = Path(folder) / (".tusgpt-decide-" + model.sha256[:16])
    return not work.is_symlink() and (work / "weights.part").is_file()


def download(url: str, directory: Path | None = None, progress=None, cancel=None,
             model: Model | None = None) -> Path:
    """Resume only into an app-owned partial. Publish after full SHA-256 verification."""
    _check(cancel)
    model = _select(model)
    try:
        directory = (Path(directory).expanduser() if directory else model_dir()).absolute()
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / model.name
        if os.path.lexists(target):
            return verify(target, progress, cancel, model)
        url = _url(url.strip() or default_url(model), model)
        work = directory / (".tusgpt-decide-" + model.sha256[:16])
        work.mkdir(mode=0o700, exist_ok=True)
        if work.is_symlink() or (hasattr(work, "is_junction") and work.is_junction()) or not work.is_dir():
            raise StoreError("Bu klasörde indirme yapılamıyor. Farklı bir klasör seçin.")
        part = work / "weights.part"
        with _managed(work / "download.lock") as guard:
            _lock(guard)
            if os.path.lexists(target):
                return verify(target, progress, cancel, model)
            with _managed(part) as stream:
                offset = stream.seek(0, os.SEEK_END)
                if offset > model.size:
                    raise StoreError("Geçici dosya beklenenden büyük. Farklı bir klasör seçin.")
                if offset < model.size:
                    if shutil.disk_usage(directory).free < model.size - offset + 8 * 1024 ** 2:
                        raise StoreError("Model için yeterli boş alan yok. Başka bir klasör seçin.")
                    _stream(url, stream, offset, progress, cancel, model)
            stamp = _stamp(part.lstat())
            try:
                verify(part, progress, cancel, model)
            except _BadDigest:
                if stamp == _stamp(part.lstat()):
                    part.unlink()  # Only discard a failed private download, never a user's GGUF.
                raise
            _check(cancel)
            if stamp != _stamp(part.lstat()):
                raise StoreError("Geçici dosya değişti. Yeniden deneyin.")
            _publish(part, target)
            return target
    except (StoreError, Cancelled):
        raise
    except error.HTTPError as exc:
        exc.close()
        if exc.code in (401, 403, 404) and url == model.url:
            raise StoreError("Hugging Face dosyası erişime kapalı veya henüz hazır değil. "
                             "Yetkili hesapla hf auth login yapın ya da indirilen dosyayı seçin.") from None
        raise StoreError(f"Sunucu HTTP {exc.code} döndürdü. Bağlantıyı ve erişimi kontrol edin.") from None
    except (error.URLError, http.client.HTTPException, TimeoutError, ConnectionError):
        raise StoreError("Bağlantı kurulamadı veya kesildi. İndirmeyi tekrar deneyin.") from None
    except FileExistsError:
        raise StoreError("Hedefte aynı adlı dosya var. Üzerine yazılmadı.") from None
    except (OSError, ValueError, RuntimeError):
        raise StoreError("İndirme tamamlanamadı. Bağlantıyı, klasörü ve yazma iznini kontrol edin.") from None


def backend_name(name):
    return {"mlx":"Metal", "vulkan":"Vulkan + CPU", "directml":"DirectML + CPU"}.get(name,"CPU")
