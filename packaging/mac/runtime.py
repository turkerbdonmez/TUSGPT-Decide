"""Stage one verified llama.cpp archive in the target-specific macOS build directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tarfile
import urllib.request

HERE = Path(__file__).resolve().parent
CACHE = HERE.parents[1] / '.work'
RELEASES = json.loads((HERE / 'llama.json').read_text())


def verify(blob, record):
    with blob.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    if blob.stat().st_size != record['size'] or digest != record['sha256']:
        raise SystemExit(f"Invalid archive for this target: {blob}")


def stage(arch, work, fetch=False):
    entry = RELEASES[arch]
    blob = CACHE / entry['filename']
    if os.environ.get('MAC_RUNTIME_ARCHIVE'):
        blob = Path(os.environ['MAC_RUNTIME_ARCHIVE']).expanduser()
    elif arch == 'arm64' and not blob.exists() and (CACHE/'runtime.tar.gz').is_file():
        blob = CACHE / 'runtime.tar.gz'
    work.mkdir(parents=True, exist_ok=True)
    if not blob.exists():
        if not fetch:
            raise SystemExit(f"Provide {blob} or set MAC_RUNTIME_ARCHIVE. To fetch the pinned archive explicitly use --fetch.")
        if not entry['url'].startswith('https://github.com/ggml-org/llama.cpp/releases/download/b12359/'):
            raise SystemExit('Unexpected release source')
        with urllib.request.urlopen(entry['url'], timeout=120) as resp:
            if not resp.url.startswith('https://'):
                raise SystemExit('HTTPS required')
            data = resp.read(entry['size'] + 1)
        if len(data) != entry['size'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise SystemExit('Unexpected runtime')
        blob.parent.mkdir(parents=True, exist_ok=True)
        with blob.open('xb') as f:
            f.write(data)
    verify(blob, entry)
    with tarfile.open(blob, 'r:gz') as archive:
        archive.extractall(work, filter='data')
    root = work/'llama-b12359'
    files = [root/'llama-server', root/'libllama-server-impl.dylib', root/'libllama.1.dylib']
    for file in files:
        subprocess.run(['/usr/bin/lipo', str(file), '-verify_arch', arch], check=True)
    print(f'{arch} llama.cpp b12359 verified')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    arch = os.environ.get('MAC_ARCH', platform.machine())
    if arch not in RELEASES:
        raise SystemExit('Expected MAC_ARCH=arm64 or x86_64')
    stage(arch, Path(os.environ.get('MAC_BUILD_DIR', CACHE/('mac-'+arch))), args.fetch)
