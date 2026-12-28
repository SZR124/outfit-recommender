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
  pick=rail.locator('li').last.locator('.pick')
  if touch:pick.tap()
  else:pick.hover()
  page.wait_for_timeout(500)
  edges=rail.evaluate("""el=>{let r=el.getBoundingClientRect(),i=el.querySelector('.is-forward .turn-stage').getBoundingClientRect();return [r.left,r.right,i.left,i.right]}""")
  print(width,'scrollport and forward image',edges,flush=True)
  assert rail.evaluate("""el=>{let r=el.getBoundingClientRect();return Array.from(el.querySelectorAll('li')).filter(x=>{let q=x.getBoundingClientRect();return (q.left+q.right)/2<r.left||(q.left+q.right)/2>r.right}).every(x=>getComputedStyle(x.querySelector('.turn-stage')).visibility==='hidden')}"""), 'offscreen neighboring sprites must not protrude'
  assert edges[2]>=edges[0]-0.5 and edges[3]<=edges[1]+0.5, 'front garment cropped by rail'
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  page.screenshot(path=str(art/f'edge-{width}.png'),full_page=True)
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
  page.screenshot(path=str(art/f'edge-left-{width}.png'),full_page=True)
  page.locator('#tab-lower').click()
  page.wait_for_selector('#panel-lower .pick')
  page.screenshot(path=str(art/f'shelf-{width}.png'),full_page=True)
  assert not errors,errors
  ctx.close()
 b.close()
