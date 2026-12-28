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
 for width,height,mobile in [(1024,768,False),(1487,1058,False),(2048,1152,False),(390,844,True)]:
  ctx=b.new_context(viewport={'width':width,'height':height},has_touch=mobile,is_mobile=mobile)
  page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto(url+'/?activity=sitting',wait_until='networkidle')
  page.wait_for_selector('.travel-diary[data-ready=true]')
  page.wait_for_function("Array.from(document.querySelectorAll('.packed')).every(i=>i.complete&&i.naturalWidth>0)")
  bnd=page.locator('.travel-diary').bounding_box()
  print(width,'scene',bnd,'left/right',bnd['x'],width-bnd['x']-bnd['width'],flush=True)
  if not mobile:
   assert bnd['width']<=min(width*.925,1561),'desktop composition fills too much of the viewport'
   assert bnd['width']>=min(width*.90,1550),'desktop became excessively small'
   assert abs(bnd['x']-(width-bnd['x']-bnd['width']))<1
  else:
   assert bnd['width']>=width*.97,'mobile should not shrink the entire content'
  n=page.locator('.packed').count()
  assert n==5 and page.locator('.editorial-callout').count()==n and page.locator('.editorial-leader').count()==n
  assert page.locator('.travel-checklist').is_visible()
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  assert not errors,errors
  page.screenshot(path=str(art/f'home-breathing-{width}.png'))
  ctx.close()
 b.close()
