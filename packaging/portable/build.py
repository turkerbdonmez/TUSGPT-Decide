"""Build desktop editions without executing code from cross-platform Python wheels.

Set BUILD to a cache on a volume with free space. Requires Python 3.12.
By default reads pinned local archives only. Use --fetch to acquire missing ones.
"""
from __future__ import annotations
from pathlib import Path,PurePosixPath
import argparse,gzip,hashlib,io,json,os,posixpath,shutil,stat,struct,sys,tarfile,runpy,tempfile,urllib.request,zipfile
from dataclasses import dataclass

HERE=Path(__file__).resolve().parent
APP=HERE.parents[1]
CACHE=Path(os.environ.get('BUILD',str(Path.home()/'.cache'/'TUSGPT-Decide-build'))).resolve()
LOCK=json.loads((HERE/'deps.json').read_text())
LLAMA=json.loads((HERE/'llama.json').read_text())
LLAMA_RELEASE='b12359'
LLAMA_COMMIT='b1b770d90d94cad9e9ea5b993bdbc383a522fb28'
MIT='94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d'
CPU_FAMILIES='alderlake cannonlake cascadelake cooperlake haswell icelake ivybridge piledriver sandybridge sapphirerapids skylakex sse42 x64 zen4'.split()
VC_DLLS=('msvcp140.dll','msvcp140_1.dll','msvcp140_2.dll','msvcp140_codecvt_ids.dll','vcruntime140.dll','vcruntime140_1.dll')

SITE={'win':'python/Lib/site-packages/','linux':'python/lib/python3.12/site-packages/'}
LABEL={'win':'Windows-x64','linux':'Linux-x86_64'}
PREFIX='TUSGPT-Decide/'
TIMESTAMP=1704067200
def check(condition,message):
    if not condition: raise ValueError(message)
def digest(data): return hashlib.sha256(data).hexdigest()
def filehash(path):
    with path.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def fetch(entry,folder,online):
    name=entry['filename'];url=entry['url']; h=entry['sha256']
    check(name==Path(name).name and url.startswith(('https://github.com/astral-sh/python-build-standalone/releases/download/','https://files.pythonhosted.org/',f'https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_RELEASE}/')),name)
    file=folder/name
    if not file.is_file() and online:
        folder.mkdir(parents=True,exist_ok=True)
        tmp=file.with_name(file.name+'.part')
        with urllib.request.urlopen(url,timeout=120) as s,tmp.open('wb') as out:
            check(s.url.startswith('https://'),'HTTPS required')
            shutil.copyfileobj(s,out)
        check(filehash(tmp)==h,'Bad download '+name)
        tmp.replace(file)
    check(filehash(file)==h,'Digest mismatch '+name)
    return file

@dataclass(frozen=True)
class Entry:
    data: bytes
    mode: int=0o644
    symlink: str=''

def verify_name(path):
    p=PurePosixPath(path)
    check(str(p)==path and not p.is_absolute() and '..' not in p.parts and '\\' not in path and ':' not in path,path)

def bundle_llama(plat,online,python):
    """Server, optional Windows GPU plugin, its local dependencies, legal notices and provenance."""
    archive=fetch(LLAMA[plat],CACHE,online)
    license_text=(HERE/'licenses/llama.cpp.txt').read_bytes()
    check(digest(license_text)==MIT,'Wrong llama.cpp license')
    out={'LICENSE':Entry(license_text)}
    if plat=='win':
        names=['llama-server.exe','llama-server-impl.dll','llama-common.dll','llama.dll','mtmd.dll',
               'ggml-base.dll','ggml.dll','libomp.dll','LICENSE-LLVM-OpenMP']
        names+=['ggml-cpu-'+cpu+'.dll'for cpu in CPU_FAMILIES]
        with zipfile.ZipFile(archive)as z:
            for n in names:
                info=z.getinfo(n)
                check(not stat.S_ISLNK(info.external_attr>>16),n)
                out[n]=Entry(z.read(info),0o755 if n.endswith('.exe')else 0o644)
            plugin=z.read('ggml-vulkan.dll')
            check(digest(plugin)=='9cc0d9416bf032caa58af66fc7fe700e35a476b74cab94fcb45e08f4eca8213c','Vulkan plugin mismatch')
            out['vulkan/ggml-vulkan.dll']=Entry(plugin)
        for dll in VC_DLLS:
            out[dll]=python[SITE[plat]+'PySide6/'+dll]
    else:
        names=['llama-server','libllama-server-impl.so']
        names+=['libggml-cpu-'+cpu+'.so'for cpu in CPU_FAMILIES]
        for lib in ('ggml','ggml-base','llama','llama-common','mtmd'):
            names+=['lib'+lib+'.so'+suffix for suffix in ('','.1','.1.0.0')]
        with tarfile.open(archive,mode='r:gz')as z:
            for n in names+['LICENSE']:
                f=z.getmember('llama-'+LLAMA_RELEASE+'/'+n)
                if f.issym():
                    check(f.linkname in names and f.linkname!=n,'Unexpected symlink '+n)
                    out[n]=Entry(b'',0o777,f.linkname)
                else:
                    check(f.isfile(),n)
                    out[n]=Entry(z.extractfile(f).read(),0o755 if n=='llama-server'else 0o644)
        check(out['LICENSE'].data==license_text,'Runtime license mismatch')
    receipt=dict(project='ggml-org/llama.cpp',release=LLAMA_RELEASE,commit=LLAMA_COMMIT,kind='CPU + optional Vulkan x64' if plat=='win' else 'CPU x86_64',archive=LLAMA[plat],
                 files={n:(dict(symlink=e.symlink)if e.symlink else dict(bytes=len(e.data),sha256=digest(e.data))) for n,e in sorted(out.items())})
    if plat=='win':
        receipt['visual_cpp']={'files':list(VC_DLLS),'wheel':next(w for w in LOCK['win']['wheels'] if w['filename'].startswith('pyside6_essentials-'))}
    out['BUILD.json']=Entry((json.dumps(receipt,indent=2)+'\n').encode('utf-8'))
    return {'runtime/'+k:v for k,v in out.items()}

def runtime(plat,online):
    lock=LOCK[plat];site=SITE[plat]; contents={}
    runtime=fetch(lock['runtime'],CACHE,online)
    with tarfile.open(runtime,mode='r:gz')as tf:
        for e in tf:
            if e.isdir():continue
            n=e.name;verify_name(n)
            check(n.startswith('python/') and n not in contents,n)
            if e.issym():
                check(plat=='linux' and posixpath.normpath(posixpath.join(posixpath.dirname(n),e.linkname)).startswith('python/'),n)
                contents[n]=Entry(b'',0o777,e.linkname)
            elif e.isfile():
                contents[n]=Entry(tf.extractfile(e).read(),0o755 if e.mode&0o111 else 0o644)
            else:raise ValueError(n)
    for record in lock['wheels']:
        wheel=fetch(record,CACHE/plat,online)
        with zipfile.ZipFile(wheel)as z:
            for item in z.infolist():
                if item.is_dir():continue
                n=item.filename;verify_name(n)
                if plat=='win' and n=='sympy-1.14.0.data/data/share/man/man1/isympy.1':continue
                check(not n.split('/')[0].endswith('.data') and not stat.S_ISLNK(item.external_attr>>16),n)
                dest=site+n
                check(dest not in contents,dest)
                mode=0o755 if (item.external_attr>>16)&0o111 else 0o644
                contents[dest]=Entry(z.read(item),mode)
    if plat=='win':
        # Add the directory supplied by the pinned Qt wheel to the DLL search
        # path for LightGBM's VCOMP140 and MSVCP140 in the separate CPU worker.
        pth="import os, sys; sys._decide_qtdll = os.add_dll_directory(os.path.join(sys.prefix, 'Lib', 'site-packages', 'PySide6'))\n"
        contents[site+'decide_runtime.pth']=Entry(pth.encode())
    contents.update(bundle_llama(plat,online,contents))
    return contents

def app_payload(plat):
    out={}
    files=list(APP.glob('*.py'))+list((APP/'engine').glob('*.py'))
    for folder in ['assets','notices']:
        files.extend((APP/folder).rglob('*'))
    for file in sorted(files):
        if not file.is_file() or file.name.startswith('.') or file.suffix in ('.pyc','.icns','.gguf'):continue
        rel=file.relative_to(APP).as_posix()
        if plat=='linux' and file.suffix=='.ico':continue
        if plat=='win' and rel.startswith('assets/linux/'):continue
        check(file.stat().st_size<(32 if rel=='assets/scope.npz' else 8)*1024**2 and not file.is_symlink(),rel)
        data=file.read_bytes()
        if rel.endswith('.py'):compile(data,rel,'exec')
        out['src/'+rel]=Entry(data)
    for name in ['app.py','catalog.py','controller.py','desktop.py','model_store.py','engine/api.py','assets/icon.png','assets/scope.npz','scope_data.py','scope_rank.py','notices/NOTICE','notices/LICENSE']:
        check('src/'+name in out,'Missing app file '+name)
    for lic in sorted((HERE/'licenses').glob('*.txt')):
        out['licenses/'+lic.name]=Entry(lic.read_bytes())
    out['src/bootstrap.py']=Entry((HERE/'bootstrap.py').read_bytes())
    models=runpy.run_path(str(APP/'catalog.py'))['MODELS']
    names=[m.name for m in models.values()]
    check(len(set(names))==8 and all(Path(n).name==n and n.endswith('.gguf') for n in names),'Unexpected model catalogue')
    readme=(HERE/(plat+'.txt')).read_text(encoding='utf-8')
    check(readme.count('{MODEL_FILES}')==1,'Missing model list placeholder')
    readme=readme.replace('{MODEL_FILES}', '\n'.join(names))
    out['README.txt']=Entry(readme.replace('\n','\r\n' if plat=='win' else '\n').encode('utf-8-sig'))
    out['DEPENDENCIES.json']=Entry((json.dumps(dict(**LOCK[plat],llama=LLAMA[plat]),indent=2)+'\n').encode())
    if plat=='win':
        notices=sorted((HERE/'windows-notices').glob('*.txt'))
        check({'Apache-2.0.txt','Windows-Bilesenleri.txt','DirectML-1.15.4-LICENSE.txt',
               'DirectML-1.15.4-LICENSE-CODE.txt','DirectML-1.15.4-ThirdPartyNotices.txt'}
              <= {item.name for item in notices},'Missing Windows redistribution notices')
        for notice in notices:
            out['licenses/'+notice.name]=Entry(notice.read_bytes())
        exe=Path(os.environ.get('TUSGPT_LAUNCHER',CACHE/'TUSGPT-Decide.exe'))
        check(exe.is_file(),'Build Windows entrypoint with compile.sh')
        launcher=exe.read_bytes()
        check('1.2.2'.encode('utf-16le') in launcher,'Outdated Windows launcher. Run compile.sh')
        ico=out['src/assets/icon.ico'].data
        count=struct.unpack_from('<H',ico,4)[0]
        check(count>=7,'Expected multiple icon sizes')
        for k in range(count):
            size,offset=struct.unpack_from('<II',ico,6+k*16+8)
            check(size and offset+size<=len(ico) and ico[offset:offset+size] in launcher,'Windows icon mismatch. Run compile.sh')
        out['TUSGPT-Decide.exe']=Entry(launcher,0o755)
    else:
        out['TUSGPT-Decide']=Entry((HERE/'launcher.sh').read_bytes(),0o755)
        out['menuye-ekle.sh']=Entry((HERE/'menu.sh').read_bytes(),0o755)
        for n in (16,22,24,32,48,64,96,128,256):
            image=out[f'src/assets/linux/hicolor/{n}x{n}/apps/tusgpt-decide.png'].data
            check(image.startswith(b'\x89PNG\r\n\x1a\n') and struct.unpack_from('>II',image,16)==(n,n),'Linux icon size')
    return out

def pe(data,gui=False):
    base=struct.unpack_from('<I',data,0x3c)[0]
    check(data[:2]==b'MZ' and data[base:base+6]==b'PE\x00\x00\x64\x86','Unexpected Windows machine')
    if gui:check(struct.unpack_from('<H',data,base+24+68)[0]==2,'Expected GUI subsystem')

def elf(data):
    check(data[:6]==b'\x7fELF\x02\x01' and data[18:20]==b'\x3e\x00','Unexpected Linux machine')

def inspect(plat,files):
    site=SITE[plat]
    server='runtime/llama-server'+('.exe' if plat=='win' else '')
    check(files[server].mode==0o755 and files[server].data,'Missing CPU server')
    metadata=json.loads(files['runtime/BUILD.json'].data)
    check(metadata['archive']==LLAMA[plat] and metadata['commit']==LLAMA_COMMIT and metadata['release']==LLAMA_RELEASE,'llama.cpp provenance')
    for name,info in metadata['files'].items():
        f=files['runtime/'+name]
        if 'symlink' in info:check(info['symlink']==f.symlink,name)
        else:
            check(digest(f.data)==info['sha256'] and len(f.data)==info['bytes'],name)
            if name.startswith('LICENSE'):continue
            if plat=='win':pe(f.data)
            else:elf(f.data)
    check('src/bootstrap.py' in files and site+'certifi/cacert.pem' in files,'Missing GUI loader')
    if plat=='win':
        check(len(set(f.lower()for f in files))==len(files),'Case-fold collision')
        pe(files['TUSGPT-Decide.exe'].data,True)
        pe(files['python/pythonw.exe'].data,True)
        pe(files['python/python.exe'].data)
        for lib in ('DirectML.dll','onnxruntime.dll','onnxruntime_pybind11_state.pyd','onnxruntime_providers_shared.dll'):
            pe(files[site+'onnxruntime/capi/'+lib].data)
        pe(files['runtime/vulkan/ggml-vulkan.dll'].data)
        for leaf in ['PySide6/QtWidgets.pyd','PySide6/vcomp140.dll','PySide6/msvcp140.dll','PySide6/plugins/platforms/qwindows.dll','lightgbm/bin/lib_lightgbm.dll','tokenizers/tokenizers.pyd','shiboken6/Shiboken.pyd']:
            pe(files[site+leaf].data)
    else:
        for leaf in ['PySide6/QtWidgets.abi3.so','PySide6/Qt/plugins/platforms/libqxcb.so','lightgbm/lib/lib_lightgbm.so','tokenizers/tokenizers.abi3.so','shiboken6/Shiboken.abi3.so']:
            elf(files[site+leaf].data)
        elf(files['python/bin/python3.12'].data)
        check(all(files[p].mode==0o755 for p in ('python/bin/python3.12','TUSGPT-Decide')),'Not executable')
    for n,e in files.items():
        verify_name(n)
        check(not n.lower().endswith('.gguf') and '._' not in n.split('/'),n)
        if e.symlink:
            target=posixpath.normpath(posixpath.join(posixpath.dirname(n),e.symlink))
            check(target in files,'Broken symlink '+n+' -> '+target)

def emit_zip(files,path):
    with zipfile.ZipFile(path,'w')as z:
        for n,e in sorted(files.items()):
            item=zipfile.ZipInfo(PREFIX+n,(2024,1,1,0,0,0))
            item.create_system=3; item.external_attr=(0o100000|e.mode)<<16
            z.writestr(item,e.data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=4)
    with zipfile.ZipFile(path)as z:
        check(len(z.infolist())==len(files),'Bad ZIP member count')
        for item in z.infolist():
            check(item.filename.startswith(PREFIX) and z.read(item)==files[item.filename[len(PREFIX):]].data,item.filename)

def emit_tar(files,path):
    with path.open('wb') as raw, gzip.GzipFile(filename='',fileobj=raw,mode='wb',compresslevel=3,mtime=TIMESTAMP) as compressed, tarfile.open(fileobj=compressed,mode='w|',format=tarfile.PAX_FORMAT)as t:
        for n,e in sorted(files.items()):
            item=tarfile.TarInfo(PREFIX+n)
            item.mode=e.mode;item.size=len(e.data);item.mtime=TIMESTAMP
            if e.symlink:
                item.type=tarfile.SYMTYPE;item.linkname=e.symlink
            t.addfile(item,io.BytesIO(e.data))
    with tarfile.open(path,'r:gz')as t:
        seen=set()
        for item in t:
            check(item.name.startswith(PREFIX),item.name)
            n=item.name[len(PREFIX):];e=files[n]
            check(item.mode==e.mode and item.linkname==e.symlink,n)
            check(item.issym()if e.symlink else t.extractfile(item).read()==e.data,n)
            seen.add(n)
        check(seen==set(files),'Bad tar member count')
def build(plat,online,directory):
    dest=directory/('TUSGPT-Decide-'+LABEL[plat]+('.zip' if plat=='win' else '.tar.gz'))
    dest.parent.mkdir(exist_ok=True,parents=True)
    files=runtime(plat,online)
    files.update(app_payload(plat));inspect(plat,files)
    records=''.join(f'{digest(e.data)}  {n}\n'for n,e in sorted(files.items())if not e.symlink)
    files['SHA256SUMS']=Entry(records.encode('utf-8'))
    print('Archiving',plat,len(files),'files',flush=True)
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.portable-')as folder:
        scratch=Path(folder)/dest.name
        (emit_zip if plat=='win'else emit_tar)(files,scratch)
        scratch.replace(dest)
    print(dest.name,dest.stat().st_size,filehash(dest),flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--fetch',action='store_true',help='download missing runtimes and wheels from pinned URLs')
    ap.add_argument('--target',default='both',choices=['win','linux','both'])
    ap.add_argument('--output',type=Path,default=APP/'dist',help='output directory')
    args=ap.parse_args()
    for plat in (['win','linux'] if args.target=='both' else [args.target]):build(plat,args.fetch,args.output.resolve())
