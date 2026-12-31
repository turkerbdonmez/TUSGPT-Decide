from pathlib import Path
from PyInstaller.utils.hooks import collect_dynamic_libs,collect_data_files,copy_metadata
import os,platform,sys
import subprocess
D=Path(SPECPATH).parents[1]
title='TUSGPT-Decide'
subprocess.run(['/bin/sh', str(D/'packaging/mac/icons.sh')], cwd=D, check=True)
arch=os.environ.get('MAC_ARCH',platform.machine())
if arch not in ('arm64','x86_64') or platform.machine()!=arch:
    raise SystemExit('Use a Python interpreter matching MAC_ARCH.')
metal=arch=='arm64'
work=Path(os.environ.get('MAC_BUILD_DIR',D/'.work'/('mac-'+arch)))
icons=Path(os.environ.get('MAC_ICON_OUTPUT',D/'.work/mac-assets'))
datas=[(str(D/'assets/scope.npz'),'assets'),(str(D/'packaging/mac/DecideIcon.png'),'packaging/mac'),(str(D/'notices'),'notices')]
datas.append((str(icons/'Assets.car'),'.'))
datas.append((str(D/'packaging/portable/licenses'),'notices/qt'))
datas.append((str(work/'licenses'),'notices/runtime'))
binaries=collect_dynamic_libs('lightgbm')
hidden=['api','gguf_engine','catalog','probe','scipy.special','scipy.sparse','titles_tr','certifi','PySide6.QtSvg']
for lib in ('lightgbm','gguf','tokenizers','huggingface_hub'):
    datas+=copy_metadata(lib)
if metal:
    datas+=collect_data_files('mlx',includes=['lib/*.metallib'])+copy_metadata('mlx')
    binaries+=collect_dynamic_libs('mlx')
    hidden+=['mlx.core','mlx._reprlib_fix']
binaries.append((os.environ['MAC_LIBOMP'],'.'))
runtime=work/'llama-b12359'
# Include the exact dynamic dependencies of each server build, plus any CPU plug-ins.
pending=['llama-server',*[p.name for p in runtime.glob('libggml-cpu-*.dylib')]]
collected=set()
while pending:
    name=pending.pop()
    if name in collected:continue
    collected.add(name)
    lib=runtime/name
    subprocess.run(['/usr/bin/lipo',str(lib),'-verify_arch',arch],check=True)
    binaries.append((str(lib),'runtime'))
    for line in subprocess.check_output(['/usr/bin/otool','-L',str(lib)],text=True).splitlines()[1:]:
        dep=Path(line.strip().split(' (compatibility')[0]).name
        if (runtime/dep).is_file():pending.append(dep)
a=Analysis([str(D/'app.py')],pathex=[str(D/'packaging/mac'),str(D),str(D/'engine')],binaries=binaries,datas=datas,
           hiddenimports=hidden,
           excludes=([] if metal else ['mlx','mlx_metal','hf_xet'])+['onnx','onnxruntime','directml','torch','transformers','tensorflow','matplotlib','pandas','sklearn','IPython','PyQt6','tkinter','pytest','notebook','pydoc_data'])
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name=title,console=False,strip=False,upx=False,
        disable_windowed_traceback=False,target_arch=arch,argv_emulation=False)
coll=COLLECT(exe,a.binaries,a.datas,name=title,strip=False,upx=False)
app=BUNDLE(coll,name=title+'.app',icon=str(icons/'DecideAqua.icns'),bundle_identifier='org.tusgpt.decide',
           info_plist={'CFBundleName':title,'CFBundleDisplayName':title,'CFBundleShortVersionString':'1.2.2',
           'CFBundleIconName':'DecideAqua','CFBundleIconFile':'DecideAqua',
           'CFBundleVersion':'10','NSHighResolutionCapable':True,'LSMinimumSystemVersion':'12.3',
           'NSDesktopFolderUsageDescription':'Masaüstünden seçtiğiniz model dosyasını açmak için erişim gerekir.',
           'NSDownloadsFolderUsageDescription':'Daha önce indirdiğiniz TUSGPT-Decide model dosyasını bulmak için erişim gerekir.',
           'NSRemovableVolumesUsageDescription':'Seçtiğiniz diskteki TUSGPT-Decide modelini yüklemek veya indirmek için erişim gerekir.'})
