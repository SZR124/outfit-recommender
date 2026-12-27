import os,sys,tempfile,threading,csv
from pathlib import Path
root=Path(__file__).parent.resolve()
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'test.db')
os.environ['APP_ENV']='development'
from app import create_app
from app.services.weather import DailySummary
import app.routes.main as routes
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
app=create_app()
# Check exact complete catalogue coverage; no standard garment is allowed
# to fall back to the previous photographic asset set.
with (root/'data/garment_categories.csv').open(encoding='utf-8') as f:
 category_names=[row['name'] for row in csv.DictReader(f)]
assert len(category_names)==26
for cat in category_names:
 for kind in ['garments','folded']:
  assert (root/'app/static/img/travel'/kind/(cat.replace('/','-')+'.webp')).is_file(),(cat,kind)
print('All 26 garment categories have both upright and packed illustrations PASS',flush=True)
today=DailySummary(date='2026-12-28',ta_mean=18,ta_max=21,ta_min=15,weather_code=2,wind_speed=2)
rain=DailySummary(date='2026-12-29',ta_mean=10,ta_max=12,ta_min=7,weather_code=61,wind_speed=2)
yesterday=DailySummary(date='2026-12-27',ta_mean=16,ta_max=19,ta_min=13,weather_code=1,wind_speed=2)
weather=today.to_weather('杭州');weather.today_daily=today;weather.tomorrow_daily=rain;weather.yesterday_daily=yesterday
routes.get_weather_cached=lambda *a,**k:weather
app.config.update(TESTING=True,WTF_CSRF_ENABLED=False,SESSION_COOKIE_SECURE=False)
with app.test_client() as test:
 assert test.post('/auth/register',data={'username':'preview_user','password':'testonly123','password2':'testonly123'}).status_code==302
 assert test.post('/wardrobe/apply-template/full',data={}).status_code==302
 cookie=test.get_cookie('session')
server=make_server('127.0.0.1',0,app);threading.Thread(target=server.serve_forever,daemon=True).start()
url=f'http://127.0.0.1:{server.server_port}'
with sync_playwright() as p:
 browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_EXECUTABLE') or None,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
 for name,w,h in [('desktop',1440,900),('reference',1672,941),('wide',2048,1124),('mobile',390,844),('compact',320,720)]:
  day_fixture=DailySummary(date='2026-12-28',ta_mean=4,ta_max=12,ta_min=-1,weather_code=1,wind_speed=2) if name in ('wide','compact') else today
  weather=day_fixture.to_weather('义乌市' if name in ('wide','compact') else ('呼和浩特市' if name=='mobile' else '杭州'));weather.today_daily=day_fixture;weather.tomorrow_daily=rain;weather.yesterday_daily=yesterday
  ctx=browser.new_context(viewport={'width':w,'height':h})
  ctx.add_cookies([{'name':'session','value':cookie.value,'url':url}])
  page=ctx.new_page();errors=[];failed=[];font_status=[]
  page.on('pageerror',lambda e:errors.append(str(e)));page.on('requestfailed',lambda r:failed.append(r.url));page.on('response',lambda r:font_status.append(r.status) if '/static/fonts/LeeeafHei-Regular.ttf' in r.url else None)
  page.goto(url+'/?activity=walking',wait_until='networkidle');page.wait_for_selector('.travel-diary[data-ready=true]',timeout=2000)
  assert page.locator('.travel-temp').inner_text().replace('\n','').replace(' ','')==('4°' if name in ('wide','compact') else '18°')
  assert page.locator('.travel-temp').evaluate("el=>getComputedStyle(el).whiteSpace==='nowrap'&&el.querySelector('sup').getBoundingClientRect().top<el.getBoundingClientRect().bottom")
  rect=page.locator('.travel-ticket').bounding_box()
  assert rect['x']>=0 and rect['x']+rect['width']<=w+1,rect
  assert page.locator('.travel-case .packed').evaluate_all("els=>els.every(i=>!i.src||i.src.includes('/static/img/travel/'))")
  assert page.locator('.travel-checklist img').count()==0
  assert page.locator('.travel-option-card[aria-pressed=true] img').count()==0
  assert page.locator('.travel-option-card[aria-pressed=false] img').count()<=4
  assert page.locator('.travel-notebook[data-side=front] .travel-note-front').count()==1
  assert page.locator('.travel-tag').evaluate("el=>getComputedStyle(el).writingMode")=='vertical-rl'
  if name=='wide':assert page.locator('.travel-tag').get_attribute('title')=='义乌市'
  if name=='mobile':assert page.locator('.travel-tag').get_attribute('title')=='呼和浩特市'
  b=page.locator('.travel-case').bounding_box();t=page.locator('.travel-tag').bounding_box()
  assert t['x']>=b['x'] and t['x']+t['width']<=b['x']+b['width'] and t['y']>=b['y'] and t['y']+t['height']<=b['y']+b['height']+1,(b,t)
  if (root/'app/static/fonts/LeeeafHei-Regular.ttf').is_file():
   page.wait_for_selector('body.travel-ink-font')
   assert page.evaluate("document.fonts.check('24px LeeeafHei','穿搭日刊')")
   assert page.locator('.travel-intro .travel-lettering').evaluate('e=>getComputedStyle(e).fontFamily').startswith('LeeeafHei')
   assert 200 in font_status,font_status
   assert page.locator('.travel-intro .travel-lettering').is_visible()
   assert page.locator('.travel-intro h2 img').is_hidden()
  assert page.locator('.travel-weather img.weather-icon').count()==1
  assert page.locator('.travel-weather img.weather-icon').evaluate('img=>img.complete&&img.naturalWidth>0')
  assert 'weather-partly.webp' in page.locator('.travel-weather img.weather-icon').get_attribute('src')
  assert page.locator('.travel-case .packed').count()>0
  assert page.locator('.travel-case .packed').evaluate_all('els=>els.every(i=>i.complete&&i.naturalWidth>0)')
  assert page.locator('.travel-case .packed').evaluate_all("els=>els.some(i=>i.src.includes('/folded/'))")
  assert page.locator('.travel-comfort .comfort-dot').count()==5
  assert page.locator('.travel-activities a').evaluate_all('(els)=>els.map(a=>a.dataset.value)')==['walking','cycling','sitting','standing']
  if name=='reference':
   assert page.locator('.travel-ticket').bounding_box()['height']<300
   assert page.locator('.travel-notebook').bounding_box()['x']>1200
  assert page.locator('.travel-options button').count()>=2
  assert page.evaluate('document.documentElement.scrollWidth===innerWidth'),page.evaluate('''({width:innerWidth,scroll:document.documentElement.scrollWidth,off:[...document.querySelectorAll('*')].map(e=>({name:e.className?.baseVal||e.className,rect:e.getBoundingClientRect().toJSON()})).filter(x=>x.rect.right>innerWidth+1||x.rect.left< -1).slice(0,30)})''')
  page.reload(wait_until='networkidle');page.wait_for_selector('.travel-diary[data-ready=true]');
  if (root/'app/static/fonts/LeeeafHei-Regular.ttf').is_file():page.wait_for_selector('body.travel-ink-font')
  page.evaluate('window.scrollTo(0,0)');page.wait_for_timeout(180);page.screenshot(path=str(root/f'travel-{name}.png'),full_page=True,animations='disabled');page.screenshot(path=str(root/f'travel-{name}-viewport.png'),animations='disabled')
  original=page.locator('.travel-checklist').inner_text()
  page.locator('.travel-options button').nth(1).click()
  assert page.locator('input[name=chose_index]:checked').get_attribute('value')=='1'
  assert page.locator('.travel-checklist').inner_text()!=original
  page.locator('#locToggle').click();assert page.locator('#locPanel').is_visible();page.keyboard.press('Escape');assert not page.locator('#locPanel').is_visible()
  assert not page.locator('.travel-stamp').count()
  panel_before=page.locator('.travel-notebook').bounding_box()
  page.locator('.travel-feedback').click();page.wait_for_selector('.travel-notebook[data-side=back] .travel-note-back')
  assert page.locator('.response[open]').is_visible()
  assert page.locator('.travel-note-front').get_attribute('inert') is not None
  panel_after=page.locator('.travel-notebook').bounding_box()
  assert abs(panel_after['height']-panel_before['height'])<2
  page.locator('.travel-feedback-back').click();page.wait_for_selector('.travel-notebook[data-side=front] .travel-note-front')
  page.locator('.travel-feedback').click();page.wait_for_selector('.travel-notebook[data-side=back] .travel-note-back')
  page.screenshot(path=str(root/f'travel-{name}-feedback.png'),animations='disabled')

  page.locator('label[for=woreYes]').click();assert page.locator('#woreYes').is_checked()
  if name=='desktop':
   page.route('**/recommend/feedback',lambda route:route.fulfill(status=500,body='temporary testing failure'))
   page.locator('.response button[type=submit]').click();page.wait_for_selector('.travel-feedback-error')
   assert page.locator('.travel-notebook[data-side=back]').count()==1
   assert not page.locator('.travel-stamp').count()
   assert page.locator('#woreYes').is_checked()
   page.unroute('**/recommend/feedback')
   previous_url=page.url
   page.locator('.response button[type=submit]').click();page.wait_for_selector('.travel-stamp')
   assert page.locator('.travel-notebook[data-side=front]').count()==1
   assert page.url==previous_url
   assert '反馈已记录' in page.locator('.travel-stamp').inner_text()
   page.screenshot(path=str(root/'travel-stamp-confirmed.png'),animations='disabled')
   from app.db import session_scope
   from app.models import Feedback
   with session_scope() as db:
    f=db.query(Feedback).order_by(Feedback.id.desc()).first();assert f and f.chosen_index==1 and f.wore_recommended is True
   print('Actual feedback POST+database record chosen_index=1 PASS',flush=True)
  page.locator('#themeToggle').click();assert page.locator('html').get_attribute('data-theme')=='dark'
  if name=='desktop':page.screenshot(path=str(root/'travel-desktop-dark.png'),animations='disabled')
  page.locator('.travel-days a[data-value=tomorrow]').click();page.wait_for_load_state('networkidle');page.wait_for_selector('.travel-diary[data-ready=true]')
  assert page.locator('.travel-temp').inner_text().replace('\n','').replace(' ','')=='10°'
  assert 'weather-rain.webp' in page.locator('.travel-weather img.weather-icon').get_attribute('src')
  if name=='desktop':page.screenshot(path=str(root/'travel-desktop-rain.png'),animations='disabled')
  page.locator('.travel-activities a[data-value=sitting]').click();page.wait_for_load_state('networkidle');page.wait_for_selector('.travel-diary[data-ready=true]')
  assert page.locator('.travel-activities a[data-value=sitting]').get_attribute('aria-current')=='true'
  page.locator('a[href="/wardrobe/"]:visible').first.click();page.wait_for_load_state('networkidle');assert page.locator('.sect-label').inner_text()=='我的衣柜'
  assert not errors and not failed,(errors,failed)
  ctx.close();print(name,'PASS',flush=True)
 reduced=browser.new_context(viewport={'width':390,'height':844},reduced_motion='reduce')
 reduced.add_cookies([{'name':'session','value':cookie.value,'url':url}]);rpage=reduced.new_page();rpage.goto(url+'/?activity=walking',wait_until='networkidle');rpage.wait_for_selector('.travel-diary')
 assert rpage.locator('.travel-case .packed').first.evaluate("e=>getComputedStyle(e).animationName")=='none'
 rpage.locator('.travel-feedback').click();rpage.wait_for_selector('.travel-notebook[data-side=back] .travel-note-back')
 assert rpage.locator('.travel-note-back').evaluate("e=>getComputedStyle(e).transitionDuration")=='0s'
 rpage.locator('.travel-feedback-back').click();rpage.wait_for_selector('.travel-notebook[data-side=front] .travel-note-front')
 reduced.close();print('Reduced-motion same-page feedback flip PASS',flush=True)
 guest=browser.new_page();guest.goto(url,wait_until='networkidle');guest.wait_for_selector('.travel-diary[data-ready=true]')
 assert guest.locator('.travel-guest').is_visible();assert not guest.locator('.travel-feedback').count()
 fallback=browser.new_page();fallback.route('**/static/fonts/LeeeafHei-Regular.ttf',lambda route:route.fulfill(status=404,body='font intentionally unavailable'))
 fallback.goto(url,wait_until='networkidle');fallback.wait_for_selector('.travel-diary[data-ready=true]');assert not fallback.locator('body.travel-ink-font').count()
 assert fallback.locator('.travel-intro h2 img').is_visible()
 assert fallback.locator('.travel-intro .travel-lettering').inner_text()=='出发日记：'
 print('Hosted LeeeafHei actual response 200 + computed family + visible semantic titles; intentional unavailable font fallback PASS',flush=True)
 browser.close()
server.shutdown()
