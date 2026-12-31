"""Turkish signed lexical evidence for TUSGPT-Decide. Inference uses aggregated hash buckets only."""
import re, zlib, math
import numpy as np
from scipy.sparse import csr_matrix
SIZE=1<<20
MAP=str.maketrans('ıİşŞğĞüÜöÖçÇâÂîÎûÛ','iIsSgGuUoOcCaAiIuU')
CLAUSE=re.compile(r'[.;,!\n\r|]+|(?<=\?)\s+(?![eh](?:vet|ayir)\b)|\b(?:ancak|ama|fakat|lakin|buna karsin|bununla birlikte|oysa)\b')
TOKEN=re.compile('[a-z][a-z0-9]*')
NEG=re.compile(r'^(?:yok|olmadan|olmadi|olmam|olmayan|negatif|redded|reddet|saptanma|saptanmi|gozlenme|gozlenmi|gorulme|gorulmu|bulunma|bulunmu|yoklu|izlenme|izlenmi|gelisme|rastlanma|dusunulme|esliketme|yasanma|dislan|tarifleme|tanimlama|etmiyo|etmedi|inkar|hayir$|yadsiy|gecirmem|almadi|degil|mevcutdegil)')
FAM=re.compile(r'^(?:aile|soygecm|anne|baba|kardesin|akraba|dedesin|kuzenin|teyzesin|ablasin|abisin)')
HIST=re.compile(r'^(?:ozgecm|gecmis|eskiden|gecirdigi|gecirmis|onceden|cocuklug|evvel|amnezinde|anamnezind|oykusunde|oykusundeki)')
STOP=set("""ve bir veya ile veveya ya da bu su icin onun her gibi ama kadar son ilk var yok hasta hastasi hastanin hastada yasi yilda yil yasinda yasindaki erkek kadin bayan kisi birkac kez beri dir gun gundur saat saattir ay hafta sonra once sag sol olgu daha birlikte mevcut olarak birden fark ayrica olan olarak gayet cok az birisi belirtiyor bildirdi dedi fizik klinik muayene muayenede basvurdu geldi alindi tarif sorulan sizde neden mi mii mu ne nasil hangi misiniz musunuz ediyor ediliyor edilmis oldu halen hic evet hayir yeni saptandi izlendi negatif pozitif disinda olmasi sonucu yonunden acisindan tarafindan tedavi inceleme laboratuvar yapilan sikayeti sikayetleri bulunan vermis takip eslik oykusu oykusunde aile ailede ozgecmis ile bu hasta gunluk da de duzeyde durumda bulgu bulgusu bulgulari bulgularla oldugu olmasina karsin""".split())
SHORT={'bp','tb','hb','dm','ph','mr','bt','ii','ig','ld','rh','ck','cr','mg','ca','fe','t3','t4','lp','rf','ra','af','hcv','ekg','us','sa','hp','rv','lv','pt','pe','mi'}
def features(text):
    result={}
    def add(tag,key,val):
        h=zlib.crc32((tag+key).encode('ascii'))
        raw=h & (2*SIZE-1)
        if raw not in result or abs(result[raw])<abs(val):result[raw]=val
    for clause in CLAUSE.split(text.translate(MAP).lower()):
        words=TOKEN.findall(clause)
        if not words:continue
        neg=set(); fam=set(); hist=set()
        for i,w in enumerate(words):
            if NEG.match(w):
                neg.update(range(max(0,i-5),i))
                if i==0:neg.update(range(1,min(len(words),4)))
            elif FAM.match(w):fam.update(range(max(0,i-1),min(len(words),i+7)))
            elif HIST.match(w):hist.update(range(max(0,i-2),min(len(words),i+7)))
        before=None
        for i,w in enumerate(words):
            if w in STOP or (len(w)<3 and w not in SHORT) or NEG.match(w):continue
            role='-' if i in neg else 'f' if i in fam else 'h' if i in hist else '+'
            scale={'-':-.55,'f':.27,'h':.50,'+':1.}[role]
            key=w[:6]
            add('t',key,scale)
            if len(w)>=9:add('l',w[:10],scale*.55)
            if role!='+':add(role,key,.72 if role=='-' else .65)
            if before and i-before[0]<=3 and role==before[2]:
                add('b',before[1]+'_'+key,scale*1.18)
            before=i,key,role
    return result

class Lexical:
    def __init__(self,arrays):
        self.vis=np.asarray(arrays['vis'],dtype='i4')
        self.idf=np.asarray(arrays['idf'],dtype='f4')
        self.bank=csr_matrix((np.asarray(arrays['data'],dtype='f4'),np.asarray(arrays['indices'],dtype='i4'),np.asarray(arrays['ptr'],dtype='i4')),shape=(SIZE,len(self.vis)))
        if len(self.vis)!=10317 or len(self.idf)!=SIZE:raise ValueError('Lexical mismatch')
        self.bank.check_format(full_check=True)
    def score(self,texts):
        if isinstance(texts,str):raise TypeError('Provide a list of texts')
        data=[];indices=[];ptr=[0]
        for text in texts:
            for raw,v in features(text).items():
                j=raw&(SIZE-1)
                if self.idf[j]>0:
                    data.append(v*float(self.idf[j])*(-1 if raw&SIZE else 1))
                    indices.append(j)
            ptr.append(len(data))
        x=csr_matrix((np.asarray(data,dtype='f4'),np.asarray(indices,dtype='i4'),np.asarray(ptr,dtype='i4')),shape=(len(ptr)-1,SIZE))
        y=(x@self.bank).toarray()
        return y/np.maximum(np.sqrt(np.asarray(x.multiply(x).sum(axis=1))),1.e-8)
