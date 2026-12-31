"""Surface-form novelty, fitted on the two training sources without using answer codes."""
import re,unicodedata,numpy as np
WORDS=re.compile(r'[^\W_]+|[^\w\s]',re.UNICODE)
def shape(t):
 w=WORDS.findall(t);n=max(1,len(w))
 letters=[v for v in w if v.isalpha()]
 l=max(len(letters),1)
 spans=re.split(r'[.!?\n]+',t);s=[len(i)for i in spans if i.strip()]or[0]
 stop=sum(v in ('.','!','?')for v in w)
 punctuation=''.join(v for v in w if not v.isalnum())
 out=[np.log1p(n),len(t)/n,l/n,len(punctuation)/n,
      np.mean(s),np.std(s),max(s),len(s)/n,len(set(w))/n,len(set(punctuation)),
      sum(v.isnumeric()for v in w)/n,sum(v.isupper()for v in letters)/l,
      sum(v.istitle()for v in letters)/l,sum(len(v)==1 for v in letters)/l,
      sum(len(v)>9 for v in letters)/l,sum(v[-1:]in 'dıdiuü'for v in letters)/l,
      len(set(t)),sum(c in 'çığşüöİÇĞŞÜÖ' for c in t)/n,
      len(re.findall(r'\s{2,}',t))/n,len(re.findall(r'\b\d+[.,]\d+',t))/n]
 for subset in ('\n','?',':',',',';','-','/','–—','()','[]{}','%','+','"“”','!','.',"'’"):
  out.append(sum(t.count(ch) for ch in subset)/n)
 for end in ('yor','dir','di','da','de','miş','dı','ar','er','ma','ki','lık','lik','lar','ler','sin','im','um','ş','n','e','a','r','m','t','z','k'):
  out.append(sum(v.endswith(end)for v in letters)/l)
 return out
def dist(a,g):
 x=(a-g['mu'])/g['scale']
 return np.sum((x@g['chol'])**2,axis=1)
def outlier(v,tx,geo,style):
 z=(v-geo['mean'])@geo['whitening']
 md=(z*z).sum(1)
 surf=dist(np.asarray([shape(t) for t in tx],dtype='f'),style)
 return md>geo['threshold'][0],surf>style['cutoff'][0]
