"""Real browser QA for the compact V5 homepage interaction."""
import os,tempfile,threading,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'audit.db')
os.environ['APP_ENV']='development'
from app import create_app
from app.services.weather import DailySummary
import app.routes.main as routes
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
app=create_app()
today=DailySummary(date='2026-12-28',ta_mean=4,ta_max=12,ta_min=-1,weather_code=1,wind_speed=2)
tomorrow=DailySummary(date='2026-12-29',ta_mean=10,ta_max=12,ta_min=7,weather_code=61,wind_speed=2)
yesterday=DailySummary(date='2026-12-27',ta_mean=16,ta_max=19,ta_min=13,weather_code=2,wind_speed=2)
w=today.to_weather('义乌市');w.today_daily=today;w.tomorrow_daily=tomorrow;w.yesterday_daily=yesterday
routes.get_weather_cached=lambda *a,**k:w
app.config.update(TESTING=True,WTF_CSRF_ENABLED=False,SESSION_COOKIE_SECURE=False)
with app.test_client() as t:
 assert t.post('/auth/register',data={'username':'home_demo','password':'testonly123','password2':'testonly123'}).status_code==302
 assert t.post('/wardrobe/apply-template/full',data={}).status_code==302
 cookie=t.get_cookie('session').value
server=make_server('127.0.0.1',0,app);threading.Thread(target=server.serve_forever,daemon=True).start()
url=f'http://127.0.0.1:{server.server_port}'
with sync_playwright() as p:
 exe=os.getenv('CHROMIUM_EXECUTABLE')
 browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
 for name,width,height,guest in [('wide',2048,1124,False),('tablet',1180,820,True),('phone',390,844,False)]:
  ctx=browser.new_context(viewport={'width':width,'height':height},reduced_motion='reduce')
  if not guest:ctx.add_cookies([{'name':'session','value':cookie,'url':url}])
  page=ctx.new_page();page.goto(url+'/?activity=walking',wait_until='networkidle')
  page.wait_for_selector('.travel-diary[data-ready=true]')
  assert page.locator('.travel-options').count()==0,'old duplicate bottom cards remain'
  assert page.locator('.travel-info').count()==0,'old technical bottom block remains'
  assert page.locator('.travel-selector .travel-select-option').count()>=1,'missing suitcase selector'
  assert page.locator('.travel-case .packed').evaluate_all('els=>els.every(el=>{const x=parseFloat(el.style.left),y=parseFloat(el.style.top),w=parseFloat(el.style.width),h=parseFloat(el.style.height);return x>=13&&y>=24&&x+w<=87.01&&y+h<=72.01})')
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  buttons=page.locator('.travel-selector .travel-select-option')
  if buttons.count()>1:
   buttons.nth(1).click()
   assert buttons.nth(1).get_attribute('aria-pressed')=='true'
   assert page.locator('input[name=chose_index]').nth(1).evaluate('e=>e.checked')
   assert page.locator('.travel-checklist li').count()==page.locator('.travel-case .packed').count()
  if page.locator('#travel-principles-button').count():
   page.locator('#travel-principles-button').click()
   assert page.locator('#travel-principles-dialog').evaluate('e=>e.open')
   page.keyboard.press('Escape')
   assert not page.locator('#travel-principles-dialog').evaluate('e=>e.open')
  out=Path(os.getenv('QA_ARTIFACT_DIR',tempfile.mkdtemp(prefix='outfit-v5-qa-')));out.mkdir(parents=True,exist_ok=True)
  page.screenshot(path=str(out/f'homepage-v5-{name}.png'),full_page=True)
  print(name,'PASS',flush=True);ctx.close()
 browser.close()
