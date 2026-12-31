"""Collect available runtime license files from the pinned build environment."""
from importlib import metadata
from pathlib import Path
import os,shutil
here=Path(__file__).resolve().parent
licenses=Path(os.environ['MAC_BUILD_DIR'])/'licenses' if 'MAC_BUILD_DIR' in os.environ else here/'licenses'
licenses.mkdir(exist_ok=True)
if licenses != here/'licenses':
    shutil.copytree(here/'licenses/Homebrew', licenses/'Homebrew', dirs_exist_ok=True)
    shutil.copyfile(here/'licenses/LLVM-OpenMP.txt',licenses/'LLVM-OpenMP.txt')
for d in metadata.distributions():
    name=d.metadata['Name']
    for f in d.files or []:
        n=f.name.lower()
        if not n.startswith(('copyright','licence','license','notice','copying')) or '..' in f.parts or f.suffix in ['.pyc','.py']:
            continue
        source=Path(d.locate_file(f))
        if not source.is_file() or source.stat().st_size>2**21:continue
        dest=licenses/name/f
        dest.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(source,dest)
import sys
p=Path(sys.base_prefix)/'lib/python3.12/LICENSE.txt'
if p.exists():shutil.copyfile(p,licenses/'Python-LICENSE.txt')
elif licenses != here/'licenses':shutil.copyfile(here/'licenses/Python-LICENSE.txt',licenses/'Python-LICENSE.txt')
