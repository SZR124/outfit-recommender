from PIL import Image,ImageDraw,ImageFilter
from pathlib import Path
import sys
src=Path(sys.argv[1])
dst=Path(__file__).resolve().parents[1]/'app/static/img/travel/ink-proof'
dst.mkdir(exist_ok=True,parents=True)
# Mask coordinates trace visible original silhouettes; RGB stays original. Slight feather widens edge to preserve nib.
def garment(file,name,poly):
 im=Image.open(src/file).convert('RGBA'); m=Image.new('L',im.size);ImageDraw.Draw(m).polygon(poly,fill=255); m=m.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(2));im.putalpha(m);box=m.getbbox(); im=im.crop(box);im.save(dst/name,lossless=True);print(name,im.size)
garment('exec-42704251-395e-487e-807c-41e6f29fd7a9.png','sweater.webp',[(165,311),(190,250),(310,165),(398,118),(515,130),(650,95),(748,71),(825,101),(951,128),(1027,160),(1080,228),(1151,349),(1238,470),(1290,544),(1369,639),(1374,698),(1332,755),(1270,793),(1170,824),(900,900),(740,939),(523,946),(463,928),(405,881),(320,772),(227,643),(180,533),(165,447)])
garment('exec-7c622f42-a487-4520-8601-9d95027a9c8c.png','shirt.webp',[(154,320),(192,260),(334,173),(341,118),(390,73),(545,62),(704,51),(774,50),(836,90),(868,109),(980,136),(1039,184),(1091,260),(1165,355),(1238,453),(1340,589),(1371,654),(1381,712),(1340,768),(1250,806),(1100,855),(900,911),(650,945),(510,946),(458,930),(399,865),(308,751),(217,616),(167,495),(152,412)])
im=Image.open(src/'exec-3c530323-6f4d-47d1-b935-d144ebf0064e.png').convert('RGBA')
# Include original grounding shadow with wide soft fade to surrounding cream; exact art within mask.
m=Image.new('L',im.size);ImageDraw.Draw(m).polygon([(195,165),(214,101),(251,75),(334,62),(351,40),(411,39),(438,52),(859,43),(861,18),(908,17),(923,37),(961,48),(1000,70),(1043,403),(1057,430),(1149,485),(1277,581),(1319,632),(1337,750),(1370,812),(1330,854),(1125,913),(823,981),(490,1010),(349,986),(269,893),(225,802),(262,740),(278,610),(285,549),(250,523),(226,440)],fill=255);m=m.filter(ImageFilter.MaxFilter(17)).filter(ImageFilter.GaussianBlur(6));im.putalpha(m)
scale=.80; im=im.resize((round(1536*scale),round(1024*scale)),Image.Resampling.LANCZOS)
scene=Image.new('RGBA',(1448,1086));scene.alpha_composite(im,(27,185));scene.save(dst/'case.webp',lossless=True)
# Preserve near wall and lip, by clipping from exact same PNG. No drawn replacement.
rim=Image.new('L',(1536,1024));ImageDraw.Draw(rim).polygon([(289,592),(316,626),(375,698),(436,765),(485,791),(536,798),(793,748),(1055,682),(1235,637),(1280,611),(1300,621),(1305,739),(1294,796),(1268,827),(1115,878),(760,949),(497,981),(433,969),(386,937),(342,877),(297,789),(287,710)],fill=255)
rim=rim.filter(ImageFilter.GaussianBlur(1.0));source=Image.open(src/'exec-3c530323-6f4d-47d1-b935-d144ebf0064e.png').convert('RGBA');source.putalpha(rim);source=source.resize((1229,819),Image.Resampling.LANCZOS);scene=Image.new('RGBA',(1448,1086));scene.alpha_composite(source,(27,185));scene.save(dst/'rim.webp',lossless=True)
