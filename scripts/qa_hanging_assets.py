"""Ensure the actual integrated hook/garment artwork has isolated alpha."""
from pathlib import Path
from PIL import Image
import numpy as np
from scipy.ndimage import label
root=Path(__file__).resolve().parents[1]/'app/static/img/travel/hanging'
expected={
'薄夹克','牛仔外套','风衣','冲锋衣','大衣','棉服-薄羽绒服','厚羽绒服',
'薄毛衣','针织开衫','卫衣','抓绒衣','厚毛衣',
'无袖背心','短袖T恤','长袖T恤','衬衫','保暖内衣'
}
shoes={'运动鞋','凉鞋','靴子','雪地靴'}
expected.update({'牛仔裤','加绒裤','薄长裤','运动裤','短裤'})
assert set(p.stem for p in root.glob('*.webp'))==expected|shoes
for name in sorted(expected):
 with Image.open(root/(name+'.webp')) as im:
  assert im.mode=='RGBA',name
  a=np.array(im.getchannel('A'))
  assert (a==0).sum()>.15*a.size,name
  assert max(a[0,0],a[0,-1],a[-1,0],a[-1,-1])<=10,name
  labs,n=label(a>110);cts=np.bincount(labs.ravel());cts[0]=0
  main=cts.argmax();core=labs==main
  assert cts[main]/cts.sum()>.99,name
  # The top of the connected garment is the actual narrow metal hook,
  # no disconnected generic hanger or background rect.
  top=np.where(core.any(axis=1))[0][0]
  hook=core[top:top+max(3,int(a.shape[0]*.07))]
  assert hook.any() and hook.any(axis=0).sum()<a.shape[1]*.25,name
  print(name,im.size,'PASS')
print('22/22 actual integrated hanger assets isolated, hooks connected')
