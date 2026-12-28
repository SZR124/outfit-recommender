"""Audit native dimensions and alpha isolation of all 22 garment assets."""
import json,re
from pathlib import Path
from PIL import Image
import numpy as np
from scipy.ndimage import label

ROOT=Path(__file__).resolve().parents[1]
source=(ROOT/'frontend/src/packing.mjs').read_text()
sizes=json.loads(re.search(r'export const VOLUME_ART=(\{.*?\});',source)[1])
expected={
 '短袖T恤','长袖T恤','薄毛衣','卫衣','衬衫','厚毛衣','抓绒衣','保暖内衣',
 '牛仔裤','薄长裤','加绒裤','运动裤','短裤','无袖背心','薄夹克','针织开衫',
 '牛仔外套','冲锋衣','大衣','风衣','棉服/薄羽绒服','厚羽绒服',
}
assert set(sizes)==expected
for name,size in sizes.items():
 p=ROOT/'app/static/img/travel/volume'/(name.replace('/','-')+'.webp')
 with Image.open(p) as im:
  assert im.size==tuple(size) and im.mode=='RGBA',name
  arr=np.array(im.getchannel('A'));assert (arr==0).sum()>.15*arr.size,name
  assert max(arr[0,0],arr[0,-1],arr[-1,0],arr[-1,-1])<=8,name
  labs,n=label(arr>=128);counts=np.bincount(labs.ravel());counts[0]=0
  assert counts.max()/counts.sum()>.99,name
 print(name,'PASS',tuple(size))
print('22/22 category artwork isolation and dimensions PASS')
