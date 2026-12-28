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
 for width,height in [(1487,1058),(390,844)]:
  ctx=b.new_context(viewport={'width':width,'height':height},color_scheme='dark')
  # Existing user selected dark on a previous release. Preserve unrelated storage.
  ctx.add_init_script("localStorage.setItem('theme','dark');localStorage.setItem('qa-preserve','yes')")
  page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  for path in ['/?activity=sitting','/auth/login','/auth/register']:
   page.goto(url+path,wait_until='networkidle')
   assert page.locator('#themeToggle').count()==0, 'dark-mode control still present'
   assert page.locator('html').get_attribute('data-theme')!='dark'
   assert page.evaluate("getComputedStyle(document.documentElement).colorScheme")=='light'
   assert page.evaluate("localStorage.getItem('theme')") is None
   assert page.evaluate("localStorage.getItem('qa-preserve')")=='yes'
  ctx.add_cookies([{'name':'session','value':cookie,'url':url}])
  page.goto(url+'/wardrobe/',wait_until='networkidle')
  assert not page.locator('#themeToggle').count()
  page.locator('#tab-lower').click();page.wait_for_selector('#panel-lower .pick')
  assert page.evaluate("getComputedStyle(document.body).backgroundColor") in ('rgb(255, 255, 255)','rgb(251, 248, 240)')
  assert not errors,errors
  print(width,'OS dark + stored dark -> light site; auth and wardrobe intact',flush=True)
  page.screenshot(path=str(art/f'light-only-{width}.png'))
  ctx.close()
 b.close()
