"""Small, transparent BM25 implementation; sections are citation units."""
from collections import Counter
from dataclasses import dataclass, asdict
from pathlib import Path
import math, re

ROOT=Path(__file__).resolve().parents[1]/'policies'
STOP=set('a an the and or to for of is are can i my what how do does on in if with me it this that be you your would'.split())
def tokens(text): return [w for w in re.findall(r'[a-z0-9]+',text.lower()) if w not in STOP]

@dataclass(frozen=True)
class Section:
    id: str
    document: str
    title: str
    text: str
    def citation(self): return f'[{self.document} §{self.id}]'
    def data(self): return asdict(self)

class Retriever:
    def __init__(self):
        self.sections={}
        for path in sorted(ROOT.glob('*.md')):
            lines=path.read_text(encoding='utf-8').splitlines(); doc=lines[0][2:]
            for part in '\n'.join(lines[1:]).split('## ')[1:]:
                heading,body=part.split('\n',1); ident,title=heading.split(' | ',1)
                self.sections[ident]=Section(ident,doc,title,body.strip())
        self.words={k:tokens(v.document+' '+v.title+' '+v.text) for k,v in self.sections.items()}
        self.avg=sum(map(len,self.words.values()))/len(self.words)
        self.df=Counter(w for words in self.words.values() for w in set(words))
    def search(self, query, limit=8):
        n=len(self.words); scores=[]
        for ident,words in self.words.items():
            counts=Counter(words); score=0.0
            for word in set(tokens(query)):
                f=counts[word]; df=self.df[word]
                if f: score+=math.log(1+(n-df+.5)/(df+.5))*f*2.5/(f+1.5*(.25+.75*len(words)/self.avg))
            if score>0: scores.append((ident,score))
        return [{**self.sections[i].data(),'score':round(s,4)} for i,s in sorted(scores,key=lambda v:(-v[1],v[0]))[:limit]]
    def evidence(self,ids): return [self.sections[i].data() for i in dict.fromkeys(ids)]
    def cited_text(self,ids): return '\n\n'.join(f'{self.sections[i].title} — {self.sections[i].text} {self.sections[i].citation()}' for i in dict.fromkeys(ids))
