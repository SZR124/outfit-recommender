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
  ctx=b.new_context(viewport={'width':width,'height':height},has_touch=width<500,is_mobile=width<500)
  ctx.add_cookies([{'name':'session','value':cookie,'url':url}])
  page=ctx.new_page();requests=[]
  page.on('request',lambda req:requests.append(req.url))
  page.goto(url+'/wardrobe/',wait_until='networkidle')
  page.reload(wait_until='networkidle')
  page.wait_for_selector('#panel-hanging .pick')
  bg=page.locator('#layerStage').evaluate("el=>getComputedStyle(el,'::before').backgroundImage")
  print(width,'hanging bg',bg,flush=True)
  assert 'cabinet.webp?v='+app.config['ASSET_V'] in bg,'cabinet background must bypass old browser cache'
  assert any('wardrobe/cabinet.webp?v='+app.config['ASSET_V'] in x for x in requests)
  all_imgs=page.locator('#panel-hanging .turn-stage img').evaluate_all('els=>els.map(e=>e.src)')
  assert all('?v='+app.config['ASSET_V'] in x for x in all_imgs),'hanging angle assets must be versioned'
  page.locator('#tab-lower').click();page.wait_for_selector('#panel-lower .pick')
  page.wait_for_timeout(500)
  bg=page.locator('#layerStage').evaluate("el=>getComputedStyle(el,'::before').backgroundImage")
  print(width,'lower bg',bg,flush=True)
  assert 'lower-cabinet.webp?v='+app.config['ASSET_V'] in bg
  assert any('wardrobe/lower-cabinet.webp?v='+app.config['ASSET_V'] in x for x in requests)
  page.screenshot(path=str(art/f'cache-fixed-{width}.png'))
  ctx.close()
 b.close()
