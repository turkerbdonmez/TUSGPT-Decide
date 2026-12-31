"""Build a signed Intel launcher with staged Python packages, without installing anything."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import zipfile
import plistlib
import runpy
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
MAC = HERE.parent
ROOT = MAC.parents[1]
APPNAME = 'TUSGPT-Decide'
QT = ('QtCore','QtGui','QtWidgets','QtSvg','QtDBus')
PLUGINS = ('platforms/libqcocoa.dylib','platforms/libqoffscreen.dylib',
           'imageformats/libqsvg.dylib','imageformats/libqjpeg.dylib','styles/libqmacstyle.dylib')
PACKAGES = set(('anyio certifi charset_normalizer click filelock fsspec gguf h11 httpcore httpx '
                'huggingface_hub idna lightgbm numpy packaging pyside6_essentials pyyaml requests '
                'scipy shiboken6 tokenizers tqdm typing_extensions urllib3 yaml _yaml').split())


def digest(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file,'sha256').hexdigest()


def copy(src, target):
    if src.is_dir():
        shutil.copytree(src,target,ignore=shutil.ignore_patterns('tests','__pycache__','*.pyc','*.pyi','.DS_Store'))
    else:
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,target)


def binaries(folder):
    return [p for p in folder.rglob('*') if p.is_file() and
            (p.suffix in ('.so','.dylib') or (p.name in QT and p.parent.name=='A'))]


def populate(site, libs, omp, wheels):
    pins=json.loads((HERE/'wheels.json').read_text())
    native={name.split('-')[0] for name in pins}
    for package in site.iterdir():
        name=package.name.split('-')[0].removesuffix('.py').lower()
        if name not in PACKAGES or (wheels and name in native):
            continue
        copy(package,libs/package.name)
    if wheels:
        for name,sha in pins.items():
            wheel=wheels/name
            if digest(wheel)!=sha:raise ValueError('Unexpected wheel '+name)
            with zipfile.ZipFile(wheel) as archive:
                for filename in archive.namelist():
                    path=Path(filename)
                    if path.is_absolute() or '..' in path.parts:raise ValueError(filename)
                    if 'tests' not in path.parts:archive.extract(filename,libs)
        # PyYAML also works without the build host's optional C acceleration.
        for f in (libs/'yaml').glob('_yaml*.so'):f.unlink()
    qt=site/'PySide6'
    wanted=[*qt.glob('*.py'), *qt.glob('libpyside6.abi3.*.dylib')]
    for module in QT:
        wanted.append(qt/'Qt/lib'/(module+'.framework'))
        if module!='QtDBus': wanted.append(qt/(module+'.abi3.so'))
    for plugin in PLUGINS:
        wanted.append(qt/'Qt/plugins'/plugin)
    for item in wanted:
        copy(item,libs/'PySide6'/item.relative_to(qt))
    for name in ['numpy','scipy','gguf','lightgbm','tokenizers','shiboken6','certifi','yaml','huggingface_hub']:
        if not (libs/name/'__init__.py').is_file():
            raise ValueError('Missing dependency '+name)
    copy(omp,libs/'lightgbm/lib/libomp.dylib')
    light=libs/'lightgbm/lib/lib_lightgbm.dylib'
    subprocess.run(['/usr/bin/install_name_tool','-change','@rpath/libomp.dylib','@loader_path/libomp.dylib',light],check=True)
    subprocess.run(['/usr/bin/codesign','--force','--sign','-',light],check=True)
    components=binaries(libs)
    names={p.name for p in components}
    for lib in components:
        subprocess.run(['/usr/bin/lipo',lib,'-verify_arch','x86_64'],check=True)
        commands=subprocess.check_output(['/usr/bin/otool','-arch','x86_64','-l',lib],text=True)
        for dep in re.findall(r'cmd LC_(?:LOAD|REEXPORT)_DYLIB\s+cmdsize \d+\s+name (.*?) \(offset',commands):
            if not dep.startswith(('/System/Library/','/usr/lib/')) and Path(dep).name not in names:
                raise ValueError(f'Missing Intel dependency for {lib.name}: {dep}')
    if any(p.is_symlink()for p in libs.rglob('*')):raise ValueError('Unexpected symlink')
    print('Checked',len(binaries(libs)),'Intel components',flush=True)


def embed_python(runtime, contents, exe):
    """Stage the private interpreter and exclusively system-linked extensions."""
    cpython = runtime/'Python-3.12.16'
    extensions = cpython/(cpython/'pybuilddir.txt').read_text().strip()
    stdlib = contents/'Resources/python/lib/python3.12'
    library = contents/'Frameworks/libpython3.12.dylib'
    copy(cpython/library.name, library)
    subprocess.run(['/usr/bin/install_name_tool', '-id', '@executable_path/../Frameworks/'+library.name,
                    library], check=True)
    shutil.copytree(cpython/'Lib', stdlib, ignore=shutil.ignore_patterns(
        '__pycache__', '*.pyc', '*.pyi', 'test', 'tests', 'idlelib', 'tkinter',
        'ensurepip', 'turtledemo', 'venv', '.DS_Store'))
    for so in extensions.glob('*.so'):
        copy(so, stdlib/'lib-dynload'/so.name)
    # sysconfig is queried by package metadata. Do not ship the builder's paths.
    config, = extensions.glob('_sysconfigdata*.py')
    text = config.read_text().replace(str(runtime), '/opt/tusgpt')
    (stdlib/config.name).write_text(text)
    licenses = contents/'Resources/app/notices'
    copy(cpython/'LICENSE', licenses/'CPython-3.12.16.txt')
    copy(runtime/'openssl-3.5.10/LICENSE.txt', licenses/'OpenSSL-3.5.10.txt')
    for binary in [library, *binaries(stdlib)]:
        subprocess.run(['/usr/bin/lipo', binary, '-verify_arch', 'x86_64'], check=True)
        links = subprocess.check_output(['/usr/bin/otool', '-L', binary], text=True)
        for line in links.splitlines()[1:]:
            if not line.strip().startswith(('/usr/lib/', '/System/Library/',
                                            '@executable_path/../Frameworks/'+library.name+' ')):
                raise ValueError(f'Unexpected interpreter dependency in {binary.name}: {line}')
        subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', binary], check=True)
    subprocess.run(['/usr/bin/clang','-arch','x86_64','-mmacosx-version-min=12.0','-fobjc-arc',
                    '-I', cpython, '-I', cpython/'Include', '-framework', 'Foundation',
                    HERE/'launcher.m', library, '-o', exe], check=True)


def assemble(staged, site, omp, wheels, runtime):
    app=staged/(APPNAME+'.app')
    contents=app/'Contents'
    resources=contents/'Resources'
    source=resources/'app'
    exe=contents/'MacOS'/APPNAME
    exe.parent.mkdir(parents=True,exist_ok=True)
    plist=dict(CFBundleName=APPNAME, CFBundleDisplayName=APPNAME, CFBundleVersion='10',
               CFBundleShortVersionString='1.2.2', CFBundleIdentifier='org.tusgpt.decide',
               CFBundlePackageType='APPL',CFBundleExecutable=APPNAME, CFBundleIconFile='DecideAqua',
               CFBundleIconName='DecideAqua',NSHighResolutionCapable=True, LSMinimumSystemVersion='12.0',
               NSDownloadsFolderUsageDescription='İndirdiğiniz model veya sunucu arşivini açmak için erişim gerekir.',
               NSDesktopFolderUsageDescription='Masaüstündeki model dosyalarını bulmak için erişim gerekir.',
               NSRemovableVolumesUsageDescription='Seçtiğiniz diskteki modeli açmak için erişim gerekir.')
    (contents/'Info.plist').write_bytes(plistlib.dumps(plist))
    subprocess.run(['/usr/bin/shasum','-a','256','-c','compiled/SHA256SUMS'],cwd=MAC,check=True)
    for name in ['DecideAqua.icns','Assets.car']:
        copy(MAC/'compiled'/name,resources/name)
    copy(HERE/'start.py',resources/'start.py')
    copy(MAC/'probe.py',source/'probe.py')
    copy(MAC/'llama.json',resources/'llama.json')
    # Distribute the original verified archive for offline operation.
    import os
    pin = json.loads((MAC/'llama.json').read_text())['x86_64']
    archive = Path(os.environ.get('INTEL_LLAMA_ARCHIVE', ROOT/'.work'/pin['filename']))
    if digest(archive) != pin['sha256'] or archive.stat().st_size != pin['size']:
        raise ValueError('Intel runtime checksum mismatch')
    copy(archive, resources/pin['filename'])
    for file in [*ROOT.glob('*.py'),*(ROOT/'engine').glob('*.py')]:
        compile(file.read_bytes(),file.name,'exec')
        copy(file,source/file.relative_to(ROOT))
    copy(ROOT/'assets/scope.npz',source/'assets/scope.npz')
    copy(MAC/'DecideIcon.png',source/'packaging/mac/DecideIcon.png')
    copy(ROOT/'notices',source/'notices')
    copy(ROOT/'packaging/portable/licenses/llama.cpp.txt', source/'notices/llama.cpp.txt')
    copy(ROOT/'packaging/portable/licenses',source/'notices/qt')
    copy(MAC/'licenses/LLVM-OpenMP.txt',source/'notices/LLVM-OpenMP.txt')
    models=runpy.run_path(str(source/'catalog.py'))['MODELS']
    if len(models)!=8 or sum(m.kind=='reranker' for m in models.values())!=4:raise ValueError('Unexpected catalogue')
    embed_python(runtime, contents, exe)
    populate(site,resources/'site',omp,wheels)
    files={str(p.relative_to(resources)):digest(p) for p in sorted(resources.rglob('*')) if p.is_file()}
    (resources/'MANIFEST.json').write_text(json.dumps(files,sort_keys=True,indent=1)+'\n')
    subprocess.run(['/usr/bin/codesign','--force','--sign','-',app],check=True)
    subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',app],check=True)
    with tempfile.TemporaryDirectory() as home:
        result = subprocess.check_output([exe, '--check-host'], text=True, timeout=180, env={
            'PATH':'/usr/bin:/bin','HOME':home,'TMPDIR':home, 'LANG':'en_US.UTF-8',
            'PYTHONHOME':'/invalid', 'PYTHONPATH':'/invalid','QT_QPA_PLATFORM':'offscreen'})
        check = json.loads(result)
        if not check['embedded'] or check['cpu']!='x86_64' or check['limit']!=2048:
            raise ValueError(result)
        print(result,flush=True)
    copy(HERE/'Intel-Mac.txt',staged/'Intel-Mac.txt')
    return app


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site',required=True,type=Path,help='Staged x86_64 Python 3.12 dependencies')
    parser.add_argument('--wheels',type=Path,help='Directory with the four sealed x86_64 PyPI wheels')
    parser.add_argument('--libomp',required=True,type=Path)
    parser.add_argument('--runtime',required=True,type=Path,help='Output directory of runtime.sh')
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    destination=args.output.resolve()
    destination.mkdir(parents=True,exist_ok=True)
    final=destination/'TUSGPT-Decide-macOS-x86_64.zip'
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        staged=Path(tmp)/'TUSGPT-Decide-Intel'
        app=assemble(staged,args.site.resolve(),args.libomp.resolve(),args.wheels,args.runtime.resolve())
        archive=Path(tmp)/final.name
        subprocess.run(['/usr/bin/ditto','-c','-k','--norsrc','--keepParent',staged,archive],check=True)
        archive.replace(final)
    print(final,digest(final))
