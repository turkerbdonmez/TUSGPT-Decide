"""Developer-side inspection; doesn't execute the packaged target code."""
from pathlib import Path
from io import BytesIO
from email.parser import BytesParser
from collections import defaultdict
from pip._vendor.packaging.requirements import Requirement
from pip._vendor.packaging.utils import canonicalize_name
from elftools.elf.elffile import ELFFile
import pefile,sys
import build

def deps(files,plat):
    win=plat=='win'
    env=dict(os_name='nt' if win else 'posix',platform_system='Windows' if win else 'Linux',
             sys_platform='win32' if win else 'linux',platform_machine='AMD64' if win else 'x86_64',extra='')
    packages={}
    for n,e in files.items():
        if n.endswith('.dist-info/METADATA'):
            hdr=BytesParser().parsebytes(e.data)
            packages[canonicalize_name(hdr['Name'])]=hdr
    for pkg in packages.values():
        for dep in map(Requirement,pkg.get_all('Requires-Dist',[])):
            if dep.marker and not dep.marker.evaluate(env):continue
            if packages[canonicalize_name(dep.name)]['Version'] not in dep.specifier:
                raise ValueError((plat,pkg['Name'],dep))
    print(plat,len(packages),'packages with satisfied dependencies')

def libraries(files,plat):
    names=defaultdict(list)
    fn=(lambda s:Path(s).name.lower()) if plat=='win' else (lambda s:Path(s).name)
    for key in files:names[fn(key)].append(key)
    roots=('pythonw.exe','python.exe','qwindows.dll','QtWidgets.pyd','QtGui.pyd','QtCore.pyd','QtSvg.pyd','_ctypes.pyd','_ssl.pyd','tokenizers.pyd','lib_lightgbm.dll','DirectML.dll','onnxruntime.dll','onnxruntime_pybind11_state.pyd','onnxruntime_providers_shared.dll') if plat=='win' else (
        'python3.12','libqxcb.so','libqwayland-generic.so','QtWidgets.abi3.so','QtGui.abi3.so','QtCore.abi3.so','QtSvg.abi3.so','lib_lightgbm.so','tokenizers.abi3.so')
    queue=[n for n in files if Path(n).name in roots or n.endswith(('.pyd','.so')) and any(x in n for x in ('numpy/','scipy/','/lib-dynload/_ssl.','/lib-dynload/_ctypes.'))]
    seen=set(); external=set();glibc={}
    while queue:
        k=queue.pop()
        if k in seen:continue
        seen.add(k)
        x=files[k]
        if x.symlink:
            queue.append(build.posixpath.normpath(build.posixpath.join(build.posixpath.dirname(k),x.symlink)))
            continue
        if plat=='win':
            build.pe(x.data)
            pe=pefile.PE(data=x.data,fast_load=True)
            pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
            reqs=[d.dll.decode('ascii')for d in getattr(pe,'DIRECTORY_ENTRY_IMPORT',())]
        else:
            build.elf(x.data)
            elf=ELFFile(BytesIO(x.data))
            reqs=[d.needed for d in elf.get_section_by_name('.dynamic').iter_tags('DT_NEEDED')]
            v=elf.get_section_by_name('.gnu.version_r')
            if v:
                for ver,aux in v.iter_versions():
                    for a in aux:
                        if a.name.startswith('GLIBC_') and a.name[6:7].isdigit():
                            key=tuple(int(i)for i in a.name[6:].split('.'))
                            glibc[key]=k
        for req in reqs:
            n=fn(req)
            if n in names:queue.extend(names[n])
            elif not n.startswith('api-ms-'):external.add(n)
    print(plat,'native files',len(seen),'OS libraries',sorted(external))
    if glibc:print('highest glibc',max(glibc),glibc[max(glibc)])
def server_libraries(files,platform):
    """Inspect only the libraries visible inside the isolated server directory."""
    win=platform=='win'
    local={Path(n).name.lower():e for n,e in files.items()if n.startswith('runtime/') and not Path(n).name.startswith(('LICENSE','BUILD'))}
    external=set()
    if win:
        bins={}
        for name,item in local.items():
            pe=pefile.PE(data=item.data,fast_load=True)
            pe.parse_data_directories(directories=[0,1])
            bins[name]=pe
        for name,pe in bins.items():
            for record in getattr(pe,'DIRECTORY_ENTRY_IMPORT',()):
                lib=record.dll.decode('ascii').lower()
                if lib not in bins:
                    if not lib.startswith('api-ms-'):external.add(lib)
                    continue
                symbols={s.name for s in bins[lib].DIRECTORY_ENTRY_EXPORT.symbols}
                missing={s.name for s in record.imports if s.name}-symbols
                build.check(not missing,(name,lib,missing))
        build.check(not any(x.startswith(('msvcp','vcruntime','ggml','llama','mtmd','libomp'))for x in external),external)
    else:
        import re
        versions={}
        for name,item in local.items():
            if item.symlink:
                build.check(item.symlink.lower() in local,item.symlink)
                continue
            exe=ELFFile(BytesIO(item.data))
            for req in exe.get_section_by_name('.dynamic').iter_tags('DT_NEEDED'):
                if req.needed.lower() not in local:external.add(req.needed)
            version_table=exe.get_section_by_name('.gnu.version_r')
            for _,versions_list in version_table.iter_versions():
                for node in versions_list:
                    key=re.fullmatch('([A-Z0-9_]+)_([.0-9]+)',node.name)
                    if key:versions[key[1]]=max(tuple(int(i)for i in key[2].split('.')),versions.get(key[1],()))
        build.check(not any(n.startswith(('libggml','libllama','libmtmd'))for n in external),external)
        print('ELF requirement versions',versions)
    print(platform,'server runtime members',len(local),'OS libraries',sorted(external))
if __name__=='__main__':
    for plat in ('win','linux'):
        files=build.runtime(plat,False)
        deps(files,plat);libraries(files,plat);server_libraries(files,plat)
