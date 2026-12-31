"""Turkish subwords and significant adjacent terms; hashed vocabulary at rest."""
import hashlib, re, unicodedata
from array import array
from pathlib import Path
import numpy as np
from scipy.sparse import csr_matrix
LOW=str.maketrans('IİÇçĞğÖöŞşÜüıâîûÂÎÛ','iiccggoossuuiaiuaiu')
WORDS=re.compile('[a-z]{2,}')
SKIP=frozenset('ve veya ve de da ile bir bu su gibi icin olarak olan oldugu hasta hastada hastanin hastaya tarafindan daha cok son gibi ise ancak kadar gibi icinde ek ilgili basvurdu muayene muayenede yasinda erkek kadin ani sonra gun olarak saptandi edildi yapilan edildi belirtti'.split())-{'ani','erkek','kadin'}
def keys(text):
    ts=[t for t in WORDS.findall(unicodedata.normalize('NFKC',text).translate(LOW).lower()) if t not in SKIP]
    a=[x[:5] for x in ts]
    yield from ('w'+x[:7] for x in ts)
    yield from ('p'+x+' '+y for x,y in zip(a,a[1:]))
    yield from ('c'+x[:4] for x in ts if len(x)>=4)
def ident(k):return hashlib.blake2b(k.encode(),digest_size=16).digest()
def encode(texts,lookup,train=False,guard=lambda:None):
    idx=array('i');ptr=array('i',[0])
    for i,t in enumerate(texts):
        if i%1024==0:guard()
        if train: idx.extend(sorted({lookup.setdefault(k,len(lookup)) for k in keys(t)}))
        else: idx.extend(sorted(j for j in {lookup.get(ident(k),-1) for k in keys(t)} if j>=0))
        ptr.append(len(idx))
    return csr_matrix((np.ones(len(idx),'f'),np.frombuffer(idx,'i4'),np.frombuffer(ptr,'i4')),shape=(len(ptr)-1,len(lookup)))
