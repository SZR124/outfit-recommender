import os,tempfile,threading,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
output=Path(os.getenv('QA_ARTIFACT_DIR',tempfile.mkdtemp(prefix='outfit-auth-qa-')));output.mkdir(parents=True,exist_ok=True)
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'audit.db');os.environ['APP_ENV']='development'
from app import create_app
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
from app.services.weather import DailySummary
import app.routes.main as routes
fixture=DailySummary(date='2026-12-28',ta_mean=12,ta_max=15,ta_min=8,weather_code=1,wind_speed=2)
weather_fixture=fixture.to_weather('测试');weather_fixture.today_daily=fixture
routes.get_weather_cached=lambda *a,**kw:weather_fixture
app=create_app();app.config.update(TESTING=True,WTF_CSRF_ENABLED=False,SESSION_COOKIE_SECURE=False)
server=make_server('127.0.0.1',0,app);threading.Thread(target=server.serve_forever,daemon=True).start()
url=f'http://127.0.0.1:{server.server_port}'
with sync_playwright() as p:
 exe=os.getenv('CHROMIUM_EXECUTABLE')
 b=p.chromium.launch(**({'executable_path':exe} if exe else {}))
 for label,w,h in [('desktop',1440,900),('mobile',390,844)]:
  ctx=b.new_context(viewport={'width':w,'height':h});page=ctx.new_page()
  page.goto(url+'/auth/login');assert page.locator('.comic-passport').count()==1
  assert page.locator('.comic-passport-art').evaluate("e=>e.complete&&e.naturalWidth>0")
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  page.screenshot(path=str(output/f'auth-v5-login-{label}.png'),full_page=True)
  page.goto(url+'/auth/register');assert page.locator('.comic-passport').count()==1
  page.screenshot(path=str(output/f'auth-v5-register-{label}.png'),full_page=True)
  page.fill('#username','v5-'+label);page.fill('#password','password123');page.fill('#password2','password123')
  page.locator('button[type=submit]').click();page.wait_for_url('**/wardrobe/')
  assert '/wardrobe/' in page.url
  page.goto(url+'/auth/logout');page.goto(url+'/auth/login');page.fill('#username','v5-'+label);page.fill('#password','incorrect')
  page.locator('button[type=submit]').click()
  page.wait_for_selector('[data-flash]')
  assert '用户名或密码错误' in page.locator('[data-flash]').last.inner_text()
  assert page.locator('#username').input_value()=='v5-'+label
  assert page.locator('#password').input_value()==''
  page.fill('#password','password123');page.locator('button[type=submit]').click()
  page.wait_for_url(url+'/')
  assert page.locator('.user-tag').inner_text()=='v5-'+label
  ctx.close();print(label,'PASS',flush=True)
 b.close()
