import numpy as np,sys
from PIL import Image,ImageDraw
def sheet(d,ids,out):
    W=Image.new('RGB',(20*98+30,(len(ids)+19)//20*98+16),'white');dr=ImageDraw.Draw(W)
    for c in range(20): dr.text((30+c*98+40,1),str(c),fill=(255,0,0),font_size=14)
    for i,j in enumerate(ids):
        if i%20==0: dr.text((2,16+i//20*98+40),str(i//20),fill=(255,0,0),font_size=16)
        W.paste(Image.fromarray(d['im'][j]),(30+i%20*98,16+i//20*98))
    W.save(out)
