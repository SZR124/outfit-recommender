"""Reproduce the user-reported winter stack and clipping of the rightmost hanger."""
import os,sys,tempfile,threading
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
art=Path(os.environ['QA_ARTIFACT_DIR']);art.mkdir(parents=True,exist_ok=True)
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'qa.db')
os.environ['APP_ENV']='development'
from app import create_app
from app.db import session_scope
from app.models import GarmentCategory,User,WardrobeItem
from app.services.weather import DailySummary
import app.routes.main as routes
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
app=create_app();app.config.update(TESTING=True,WTF_CSRF_ENABLED=False,SESSION_COOKIE_SECURE=False)
today=DailySummary(date='2026-12-28',ta_mean=4,ta_max=11,ta_min=-2,weather_code=1,wind_speed=2)
w=today.to_weather('义乌市');w.today_daily=today;w.tomorrow_daily=today;w.yesterday_daily=today
routes.get_weather_cached=lambda *a,**k:w
with app.test_client() as t:
 assert t.post('/auth/register',data={'username':'focus_qa','password':'testonly123','password2':'testonly123'}).status_code==302
 cookie=t.get_cookie('session').value
with session_scope() as s:
 u=s.query(User).filter_by(username='focus_qa').one()
 s.query(WardrobeItem).filter_by(user_id=u.id).delete()
 for cat in s.query(GarmentCategory).all():
  s.add(WardrobeItem(user_id=u.id,category_id=cat.id,active=True))
srv=make_server('127.0.0.1',0,app);threading.Thread(target=srv.serve_forever,daemon=True).start()
url=f'http://127.0.0.1:{srv.server_port}'
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],args=['--no-sandbox','--disable-dev-shm-usage'])
 for width,height,touch in [(1487,1058,False),(390,844,True)]:
  ctx=b.new_context(viewport={'width':width,'height':height},has_touch=touch,is_mobile=touch)
  page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto(url+'/?activity=sitting',wait_until='networkidle')
  page.wait_for_selector('.travel-diary[data-ready=true]')
  chosen=False
  for i in range(page.locator('.travel-select-option').count()):
   page.locator('.travel-select-option').nth(i).click()
   page.wait_for_function("Array.from(document.querySelectorAll('.packed')).every(i=>i.complete&&i.naturalWidth>0)")
   n=page.locator('.packed').count()
   assert page.locator('.editorial-callout').count()==n, f'{width}: missing callouts'
   assert page.locator('.editorial-leader').count()==n, f'{width}: missing leaders'
   if page.locator('.editorial-callout.is-under').count():
    chosen=True
    print(width, 'winter stack',n,'items; labels',page.locator('.editorial-callout').all_inner_texts(),flush=True)
    page.screenshot(path=str(art/f'winter-{width}.png'),full_page=True)
    break
  assert chosen,'Need a real stacked winter recommendation'
  ctx.add_cookies([{'name':'session','value':cookie,'url':url}])
  page.goto(url+'/wardrobe/',wait_until='networkidle')
  page.reload(wait_until='networkidle');page.wait_for_selector('#panel-hanging .pick')
  rail=page.locator('#panel-hanging .list')
  rail.evaluate('el=>el.scrollLeft=el.scrollWidth')
  page.wait_for_timeout(300)
  def rail_positions():
   return rail.evaluate("""el=>{const b=el.getBoundingClientRect(),mid=r=>(r.left+r.right)/2;return [...el.querySelectorAll('li:not([hidden])')].filter(li=>{const x=mid(li.getBoundingClientRect());return x>=b.left&&x<=b.right}).map(li=>({key:li.dataset.key,x:mid(li.querySelector('.turn-stage').getBoundingClientRect()),w:li.querySelector('.turn-stage').getBoundingClientRect().width,front:li.classList.contains('is-forward')}))}""")
  initial=rail_positions();print('initial',len(initial),rail.evaluate('e=>[e.scrollLeft,e.scrollWidth,e.clientWidth]'),flush=True)
  pick=rail.locator('li').last.locator('.pick')
  if touch:pick.tap()
  else:pick.hover()
  page.wait_for_timeout(500)
  edges=rail.evaluate("""el=>{let r=el.getBoundingClientRect(),i=el.querySelector('.is-forward .turn-stage').getBoundingClientRect();return [r.left,r.right,i.left,i.right]}""")
  print(width,'scrollport and forward image',edges,flush=True)
  final=rail_positions();print('final',len(final),rail.evaluate('e=>[e.scrollLeft,e.scrollWidth,e.clientWidth]'),flush=True)
  assert len(final)==len(initial)>=3
  assert final[-1]['front']
  assert all(final[i]['x']<final[i+1]['x'] for i in range(len(final)-1)), 'garment order changed'
  before_span=initial[-2]['x']-initial[0]['x']
  after_span=final[-2]['x']-final[0]['x']
  print(width,'neighbor side span',before_span,'->',after_span,flush=True)
  assert after_span<before_span-(12 if width>760 else 4), 'other hangers must mutually compress to make room'
  assert final[-1]['x']-final[-2]['x']>final[-1]['w']*.45, 'a neighboring garment is still covered by the open front'
  assert sum(abs(a['x']-b['x'])>1 for a,b in zip(initial[:-1],final[:-1]))>=2, 'only the direct neighbor moved'
  captions=page.locator('#wardrobeCaptionStrip button').evaluate_all('els=>els.map(b=>({key:b.dataset.key,x:(b.getBoundingClientRect().left+b.getBoundingClientRect().right)/2}))')
  assert [c['key'] for c in captions]==[v['key'] for v in final]
  assert all(abs(a['x']-b['x'])<1 for a,b in zip(captions,final)), (captions,final)

  assert rail.evaluate("""el=>{let r=el.getBoundingClientRect();return Array.from(el.querySelectorAll('li')).filter(x=>{let q=x.getBoundingClientRect();return (q.left+q.right)/2<r.left||(q.left+q.right)/2>r.right}).every(x=>getComputedStyle(x.querySelector('.turn-stage')).visibility==='hidden')}"""), 'offscreen neighboring sprites must not protrude'
  assert edges[2]>=edges[0]-0.5 and edges[3]<=edges[1]+0.5, 'front garment cropped by rail'
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  page.screenshot(path=str(art/f'edge-{width}.png'))
  page.mouse.move(5,5)
  rail.evaluate('el=>el.scrollLeft=0')
  page.wait_for_timeout(300)
  first=rail.locator('li').first.locator('.pick')
  if touch:first.tap()
  else:first.hover()
  page.wait_for_timeout(500)
  first_edges=rail.evaluate("""el=>{let r=el.getBoundingClientRect(),i=el.querySelector('.is-forward .turn-stage').getBoundingClientRect();return [r.left,r.right,i.left,i.right]}""")
  print(width,'leftmost forward image',first_edges,flush=True)
  assert first_edges[2]>=first_edges[0]-0.5 and first_edges[3]<=first_edges[1]+0.5
  page.screenshot(path=str(art/f'edge-left-{width}.png'))
  if not touch:
   # Start a fresh resting rack, hover its middle hanger, capture the actual
   # rendered motion and assert both sets of neighbors make space.
   page.mouse.move(5,5);page.wait_for_timeout(400)
   before_middle=rail_positions();mid=len(before_middle)//2
   key=before_middle[mid]['key']
   stage=rail.locator(f'li[data-key="{key}"] .turn-stage')
   r=stage.bounding_box()
   from PIL import Image
   from io import BytesIO
   import time
   box=page.locator('#layerStage').bounding_box()
   crop={'x':max(0,int(box['x'])),'y':max(0,int(box['y'])),'width':int(box['width']),'height':int(box['height']+56)}
   frames=[];times=[]
   def capture():
    t=time.monotonic();im=Image.open(BytesIO(page.screenshot(clip=crop))).convert('RGB');im.thumbnail((960,720));frames.append(im);times.append(t)
   capture();page.mouse.move(before_middle[mid]['x'],r['y']+r['height']*.5)
   for _ in range(7):capture();page.wait_for_timeout(45)
   page.wait_for_timeout(350);capture()
   middle=rail_positions();assert middle[mid]['front']
   print('center opening gaps',middle[mid]['x']-middle[mid-1]['x'],middle[mid+1]['x']-middle[mid]['x'],flush=True)
   assert middle[mid]['x']-middle[mid-1]['x']>=middle[mid]['w']*.45
   assert middle[mid+1]['x']-middle[mid]['x']>=middle[mid]['w']*.45
   assert all(middle[i]['x']<middle[i+1]['x'] for i in range(len(middle)-1))
   page.screenshot(path=str(art/'squeeze-center.png'))
   page.wait_for_timeout(600);capture();page.mouse.move(5,5)
   for _ in range(7):capture();page.wait_for_timeout(45)
   page.wait_for_timeout(300);capture()
   d=[max(30,int((b-a)*1000)) for a,b in zip(times,times[1:])]+[750]
   frames[0].save(art/'squeeze-browser.gif',save_all=True,append_images=frames[1:],duration=d,loop=0,disposal=2,optimize=True)
   assert page.locator('.is-forward').count()==0

  page.locator('#tab-lower').click()
  page.wait_for_selector('#panel-lower .pick')
  page.screenshot(path=str(art/f'shelf-{width}.png'),full_page=True)
  assert not errors,errors
  ctx.close()
 b.close()
