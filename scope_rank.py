"""Optional catalog retrieval for the desktop app. Never rewrites the native model result."""
from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache
from math import log
import re
import time
import unicodedata

import numpy as np
import scope_data

TASKS = {"category":"Kategori", "secondary":"İkincil kod", "external_cause":"Dış neden",
         "coding":"Kodlama", "encounter":"Başvuru", "symptom":"Belirti"}
_CODE = re.compile(r"(?<![\w/])[A-Z]{1,2}\d{2,4}(?:[./][A-Z0-9]+)?(?:-[A-Z]\d{2,4})?(?![\w/]|\.\d)", re.I)
_MORPH = re.compile(r"M\d{4}/\d")
_WORDS = re.compile("[a-z0-9]+")
_EMPTY = set("bst nos diger tanimlanmamis tanimsiz olmayan ilgili olan veya olarak dahil baska bagli icin ile ve bir siniflanmis siniflanmamis yerde".split())
_NEG = ("yok","degil","saptanma","izlenme","gorulme","disland","bulunma","negatif")


def _words(s):
    s = unicodedata.normalize("NFKD",s.casefold().replace("ı","i")).encode("ascii","ignore").decode()
    return _WORDS.findall(s)


def _terms(s):
    return frozenset(w for w in _words(s) if len(w)>2 and w not in _EMPTY and not w.isdecimal())


def _forms(words):
    # Preserve long, distinct medical stems. Only remove likely inflectional
    # endings, never compare medical terms by a short common prefix.
    forms=set(words)
    for w in words:
        if len(w)<5:
            continue
        for ending in ("lar","ler","larin","lerin","lari","leri","dan","den","da","de",
                       "nin","nun","in","un","si","su","i","u","a","e","yi","yu","li","lu"):
            if len(w)-len(ending)>=4 and w.endswith(ending):
                forms.add(w[:-len(ending)])
        if len(w)>=9 and w.endswith("atif"):
            forms.add(w[:-4]+"e")
    return forms


@lru_cache(maxsize=1)
def _index():
    labels, _ = scope_data.load()
    assert len(labels)==15799 and len({r["code"] for r in labels})==len(labels)
    terms = [_terms(r["title"]) for r in labels]
    df = Counter(t for ts in terms for t in ts)
    importance = {t:log((len(labels)+1)/(freq+1)) for t,freq in df.items()}
    norms = [sum(importance[t] for t in sorted(ts)) for ts in terms]
    by_word = defaultdict(list)
    for i,ts in enumerate(terms):
        for word in ts:
            by_word[word].append(i)
    return labels, terms, importance, norms, by_word


def _affirmed(text):
    # Conservative cue suppression for local matching. This is not a clinical negation classifier.
    result=set()
    kept=[]
    for phrase in re.split(r"[,;.!?\n]",text):
        words=_words(phrase)
        negative=[i for i,w in enumerate(words) if w.startswith(_NEG)]
        if negative:
            end=max(0,negative[0]-4)
            result.update(_terms(" ".join(words[:end])))
        else:
            result.update(_terms(phrase))
            kept.append(phrase)
    return _forms(result)," ".join(kept)


def rerank(text, native):
    """Stable merge of the native top ten and additional catalog candidates."""
    start=time.perf_counter()
    labels,terms,importance,norms,by_word=_index()
    entered={m.group().upper() for m in _CODE.finditer(text)}
    words,query=_affirmed(text)
    hits=defaultdict(float)
    for w in sorted(words & by_word.keys()):
        for i in by_word[w]:
            hits[i]+=importance[w]
    raw=scope_data.lex_scores(query)
    if raw.shape!=(len(labels),) or not np.isfinite(raw).all():
        raise ValueError("Kod dizini geçersiz.")
    lexical=raw/max(.25,float(raw.max()))
    retrieval={code:6/(6+j) for j,code in enumerate(native.get("atlas",()))}
    # Native rows always keep their relative order. Additional rows compete on
    # the same list. No quotas per task, no disease-specific boosts or rules.
    pool=[(1/(1+.21*j),j,row) for j,row in enumerate(native["rows"])]
    for i,lab in enumerate(labels):
        if lab["visible"]:
            continue
        code=lab["code"]
        kind=lab["task"]
        matched=hits.get(i,0)
        coverage=matched/max(norms[i],1e-6)
        literal=code in entered
        feature=float(lexical[i])
        if retrieval:
            feature=.53*feature+.47*retrieval.get(code,0)
        morphology=bool(_MORPH.fullmatch(code))
        # A morphology descriptor needs textual support. Broad catalog headings
        # and weak word collisions alone must not manufacture histologic detail.
        if morphology and not literal and coverage<.99999:
            continue
        exact=matched>0 and coverage>=.99999
        if kind in ("encounter","secondary") and not literal and coverage<.48:
            continue
        if not (literal or exact or (feature>=.38 and coverage>=.28) or (feature>=.70 and raw[i]>=.25) or retrieval.get(code,0)>=.75):
            continue
        title=coverage*min(1.,matched/6.)
        score=.79*feature+.51*title
        if exact:
            score=max(score,.42+.49*min(1.,matched/12.)+.14*feature)
        if literal:
            score=1.8
        if not score>0:
            continue
        row={"code":code,"title":lab["title"],"source":"catalog",
             "kind":"Morfoloji" if morphology else TASKS[kind]}
        pool.append((score,i+10,row))
    pool.sort(key=lambda item:(-item[0],item[1]))
    rows=[r for _,_,r in pool[:10]]
    if len(rows)!=10 or len({r["code"] for r in rows})!=10:
        raise ValueError("Geçersiz kod sıralaması.")
    return dict(native,rows=rows,unfiltered=True,scope_ms=(time.perf_counter()-start)*1000)
