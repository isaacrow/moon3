import json,os,sys
import numpy as np
sys.path.insert(0,'tmp')
from sheet import sheet
F='data/objects/labels.json'
L={int(k):v for k,v in json.load(open(F)).items()} if os.path.exists(F) else {}
def add(npy,stamps,deco,skip=()):
    ids=np.load(npy);f=lambda d:{r*20+c for r,cs in d.items() for c in cs}
    s,e,k=f(stamps),f(deco),f(dict(skip))
    for i,j in enumerate(ids):
        if i not in k: L[int(j)]=1 if i in s else 2 if i in e else 0
    json.dump(L,open(F,'w'))
def fit(X,y,C=.01):
    from sklearn.linear_model import LogisticRegression
    mu,sd=X.mean(0),X.std(0)+1e-3
    m=LogisticRegression(C=C,max_iter=3000,class_weight='balanced').fit((X-mu)/sd,y);return mu,sd,m
def cv(X,y,g):
    from sklearn.model_selection import GroupKFold
    P=np.zeros((len(y),3))
    for tr,te in GroupKFold(5).split(X,y,g):
        mu,sd,m=fit(X[tr],y[tr]);q=m.predict_proba((X[te]-mu)/sd)
        for a,c in enumerate(m.classes_):P[te,c]=q[:,a]
    for c,n in((1,'stamp'),(2,'decoration')):
        o=np.argsort(-P[:,c]);
        for t in(.5,.8,.9):
            z=P[:,c]>=t;print(n,'cut',t,'precision %.2f recall %.2f'%((y[z]==c).mean() if z.any() else 0,(z&(y==c)).sum()/max(1,(y==c).sum())),'n',(y==c).sum())
    return P
