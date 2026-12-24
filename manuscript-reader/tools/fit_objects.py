import sys;sys.path.insert(0,'tmp')
import os
from lab import *
from PIL import Image
from reader.objects import colours,MODEL
from reader import ROOT
if '--add' in sys.argv:
    add('data/objects/s3.npy',{0:[1,3,4,5,6,7,8,9,10,11,13,14,16,17,19],1:[2,3,8,9,11,14,18,19],2:[0,1,7,9,13,15,17],3:[1,3,7,8,10,11,12,13,16,17,19],4:[1,2,12,15,18],5:[11,19],6:[0,9],8:[17]},
     {7:[0,5,8,9,19],8:[0,2,4,11,13,18,19],9:[4,5,9,11,19],10:[2,4,5,6,9,15],11:[17]},{0:[0],1:[17],5:[14],6:[3,16],7:[3],11:[11]})
d=np.load('data/objects/cand.npz')
C=np.stack([colours(Image.fromarray(i)) for i in d['im']]);X=np.concatenate([d['X'],C],1)
from reader.catalog import records
ids=np.array(sorted(L));y=np.array([L[i] for i in ids]);P=cv(X[ids],y,d['key'][ids])
mu,sd,m=fit(X[ids],y);MODEL.parent.mkdir(parents=True,exist_ok=True)
np.savez(MODEL,mu=mu,sd=sd,w=m.coef_,b=m.intercept_,cut_stamp=.8,cut_deco=.8)
q=m.predict_proba((X-mu)/sd);z=np.array([i for i in range(len(X)) if i not in L]);
hs=z[q[z,1]>.8];hd=z[q[z,2]>.7];print('unlabelled above cut: stamps',len(hs),'decoration',len(hd))
sheet(d,np.concatenate([hs[:120],np.array([],int),hd[:120]]),'tmp/s4.jpg')
