import random,json,sys
from PIL import Image,ImageDraw
from concurrent.futures import ProcessPoolExecutor
from reader.catalog import records
from reader.core import open_page
from reader.objects import candidates,describe
def one(a):
    k,p=a
    try: s,_,bs=candidates(open_page(p))
    except Exception as e: return []
    return [(k,p,b,s.crop((b[0]-6,b[1]-6,b[2]+6,b[3]+6)).resize((96,96)),describe(s,b)) for b in bs]
if __name__=='__main__':
    import numpy as np
    rs=[r for r in records() if r['files']];random.Random(11).shuffle(rs)
    with ProcessPoolExecutor(3) as ex: C=[c for r in ex.map(one,[(r['id'],r['files'][0]) for r in rs[:500]],chunksize=4) for c in r]
    print(len(C),'candidates from 500 pages')
    from reader import ROOT
    d=ROOT/'data/objects';d.mkdir(exist_ok=True)
    np.savez(d/'cand.npz',X=np.stack([c[4] for c in C]),key=np.array([c[0] for c in C]),path=np.array([c[1] for c in C]),box=np.array([c[2] for c in C]),im=np.stack([np.asarray(c[3]) for c in C]))
