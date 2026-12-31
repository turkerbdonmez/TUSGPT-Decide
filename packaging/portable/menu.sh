#!/bin/sh
# Optional per-user launcher. Run only after moving the included folder into place.
set -eu
D=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd -P)
exec "$D/python/bin/python3.12" -I -B -X utf8 - "$D" <<'PY'
import os,sys,tempfile
from pathlib import Path
root=Path(sys.argv[1]).resolve()
if any(c in str(root) for c in '\n\r\t'):
    raise SystemExit("Bu klasör adı masaüstü kısayolu için uygun değil.")
apps=Path(os.environ.get('XDG_DATA_HOME') or Path.home()/'.local/share')/'applications'
if not apps.is_absolute():
    raise SystemExit("XDG_DATA_HOME mutlak yol olmalıdır.")
apps.mkdir(parents=True,exist_ok=True)
dest=apps/'tusgpt-decide.desktop'
if dest.is_symlink() or (dest.exists() and 'X-TUSGPT-Decide=true' not in dest.read_text().splitlines()):
    raise SystemExit('Bu isimde farklı bir kısayol zaten var.')
exe=root/'TUSGPT-Decide'
if not exe.is_file():
    raise SystemExit("Uygulama bulunamadı.")
def install(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data)
    os.replace(f.name,path)
icons=[]
for n in (16,22,24,32,48,64,96,128,256):
    rel=Path('hicolor')/f'{n}x{n}'/'apps'/'tusgpt-decide.png'
    src=root/'src/assets/linux'/rel
    target=apps.parent/'icons'/rel
    if not src.is_file() or target.is_symlink() or (target.exists() and not dest.is_file() and target.read_bytes()!=src.read_bytes()):
        raise SystemExit(f"Menü simgesi yüklenemedi: {target}")
    icons.append((target,src.read_bytes()))
for path,data in icons:
    install(path,data)
cmd=''.join(('\\'+c if c in '\\"$`' else c) for c in str(exe)).replace('%','%%').replace('\\','\\\\')
install(dest,f'''[Desktop Entry]
Type=Application
Name=TUSGPT-Decide
Exec="{cmd}"
Icon=tusgpt-decide
Categories=Science;MedicalSoftware;
Terminal=false
StartupWMClass=TUSGPT-Decide
X-TUSGPT-Decide=true
'''.encode('utf-8'))
print(dest)
PY
