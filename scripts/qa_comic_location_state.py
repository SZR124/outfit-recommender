import os,tempfile,threading,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
output=Path(os.getenv('QA_ARTIFACT_DIR',tempfile.mkdtemp(prefix='outfit-v5-qa-')));output.mkdir(parents=True,exist_ok=True)
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'audit.db');os.environ['APP_ENV']='development'
from app import create_app
from app.services.weather import DailySummary
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
import app.routes.main as routes
app=create_app();app.config.update(TESTING=True,WTF_CSRF_ENABLED=False,SESSION_COOKIE_SECURE=False)
d=DailySummary(date='2026-12-28',ta_mean=12,ta_max=16,ta_min=8,weather_code=1,wind_speed=2)
def weather(lat,lon,city_name=None):
 w=d.to_weather(city_name or '金华');w.today_daily=d;return w
routes.get_weather_cached=weather
server=make_server('127.0.0.1',0,app);threading.Thread(target=server.serve_forever,daemon=True).start()
url=f'http://127.0.0.1:{server.server_port}'
with sync_playwright() as p:
 exe=os.getenv('CHROMIUM_EXECUTABLE')
 b=p.chromium.launch(**({'executable_path':exe} if exe else {}))
 for label,w,h in [('desktop',1440,900),('mobile',390,844)]:
  ctx=b.new_context(viewport={'width':w,'height':h},reduced_motion='reduce');page=ctx.new_page();page.set_default_timeout(12000)
  page.goto(url);page.wait_for_selector('.travel-diary[data-ready=true]');page.click('#locToggle')
  page.wait_for_selector('#locPanel:not([hidden])')
  assert page.locator('#locPanel img').evaluate("e=>e.complete&&e.naturalWidth>0&&e.currentSrc.includes('icon-map')")
  page.fill('#locInput','杭州');page.wait_for_selector('#locResults .loc-item')
  page.screenshot(path=str(output/f'city-v5-{label}.png'),full_page=True)
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  page.locator('#locResults .loc-item').first.click()
  page.wait_for_function("document.querySelector('.loc-name').textContent.includes('杭州')")
  page.goto(url+'/not-a-real-page');assert page.locator('.comic-state').count()==1
  assert page.locator('.comic-state-art').evaluate('e=>e.complete&&e.naturalWidth>0')
  page.screenshot(path=str(output/f'error-v5-{label}.png'),full_page=True)
  ctx.close();print(label,'PASS',flush=True)
 b.close()
