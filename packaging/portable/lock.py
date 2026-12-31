"""Create an immutable PyPI/CPython manifest from the chosen version's wheels."""
import hashlib,json,os,sys,urllib.request,zipfile,re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from email.parser import BytesParser
from email.policy import default

P=Path(__file__).resolve().parent
B=Path(os.environ['BUILD'])
TAG='20261215'
def api(url):
    with urllib.request.urlopen(url, timeout=50) as stream:
        return json.load(stream)
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def wheel(path):
    with zipfile.ZipFile(path) as z:
        info,=[n for n in z.namelist() if n.endswith('.dist-info/METADATA')]
        header=BytesParser(policy=default).parsebytes(z.read(info))
    project,version=header['Name'],header['Version']
    entries=api(f'https://pypi.org/pypi/{project}/{version}/json')['urls']
    item,=[a for a in entries if a['filename']==path.name]
    assert item['url'].startswith('https://files.pythonhosted.org/') and not item['yanked']
    digest=sha(path)
    assert digest==item['digests']['sha256']
    return dict(filename=path.name,sha256=digest,url=item['url'])
def main():
    r=api(f'https://api.github.com/repos/astral-sh/python-build-standalone/releases/tags/{TAG}')
    records={}
    for system,triple in [('win','pc-windows-msvc'),('linux','unknown-linux-gnu')]:
        cpython=f'cpython-3.12.16+{TAG}-x86_64-{triple}-install_only_stripped.tar.gz'
        row,=[x for x in r['assets'] if x['name']==cpython]
        pin=sha(B/cpython)
        assert 'sha256:'+pin==row['digest']
        wheels=sorted((B/system).glob('*.whl'))
        assert len(wheels)>15,system
        with ThreadPoolExecutor(6) as pool:
            records[system]={'runtime':dict(filename=cpython,sha256=pin,url=row['browser_download_url']),'wheels':list(pool.map(wheel,wheels))}
        print(system,len(wheels),flush=True)
    (P/'deps.json').write_text(json.dumps(records,indent=2)+'\n')
if __name__=='__main__': main()
