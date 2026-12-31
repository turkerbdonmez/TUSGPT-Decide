"""Make a Universal 2 launcher over two already signed native macOS bundles."""
import argparse
import plistlib
import shutil
import subprocess
import tempfile
from pathlib import Path

here=Path(__file__).resolve().parent
name="TUSGPT-Decide"

def run(*args):
    subprocess.run(args,check=True)

def build(sources, dest):
    dest.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        app=Path(tmp)/(name+".app")
        contents=app/"Contents"
        for folder in ('MacOS','Resources','Helpers'):
            (contents/folder).mkdir(parents=True,exist_ok=True)
        binaries=[]
        floors={}
        info=None
        for arch,path in sources.items():
            run("codesign","--verify","--deep","--strict",path)
            run("lipo",path/"Contents/MacOS"/name,"-verify_arch",arch)
            current=plistlib.loads((path/"Contents/Info.plist").read_bytes())
            if info is None:
                info=current
            for field in ('CFBundleIdentifier','CFBundleShortVersionString','CFBundleVersion'):
                if info[field] != current[field]: raise ValueError(field)
            floors[arch]=current['LSMinimumSystemVersion']
            run("ditto","--norsrc",path,contents/"Helpers"/(name+"-"+arch+".app"))
            binary=Path(tmp)/arch
            run("clang","-arch",arch,"-mmacosx-version-min="+floors[arch],
                "-fobjc-arc","-Os","-framework","Foundation",here/"universal.m","-o",binary)
            binaries.append(binary)
        entry=contents/"MacOS"/name
        run("lipo","-create",*binaries,"-output",entry)
        for arch in sources: run("lipo",entry,"-verify_arch",arch)
        for file in ("Assets.car","DecideAqua.icns"):
            shutil.copyfile(here/"compiled"/file,contents/"Resources"/file)
        info["LSMinimumSystemVersion"]=min(floors.values(), key=lambda s:tuple(map(int,s.split("."))))
        info["LSMinimumSystemVersionByArchitecture"]=floors
        info["LSRequiresNativeExecution"]=True
        info["CFBundleExecutable"]=name
        info["CFBundleDisplayName"]=name
        info["CFBundlePackageType"]="APPL"
        (contents/"Info.plist").write_bytes(plistlib.dumps(info))
        run("codesign","--force","--sign","-",app)
        run("codesign","--verify","--deep","--strict","--all-architectures",app)
        target=dest/(name+"-macOS-Universal.zip")
        run("ditto","-c","-k","--norsrc","--keepParent",app,Path(tmp)/target.name)
        (Path(tmp)/target.name).replace(target)
        print("Universal launcher",floors,target)
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for arg in ("arm64","x86_64","output"):
        parser.add_argument("--"+arg,type=Path,required=True)
    args=parser.parse_args()
    build({"arm64":args.arm64.resolve(),"x86_64":args.x86_64.resolve()},args.output.resolve())
