"""Real browser QA for the compact V5 homepage interaction."""
import os,tempfile,threading,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
output=Path(os.getenv('QA_ARTIFACT_DIR',tempfile.mkdtemp(prefix='outfit-v5-qa-')));output.mkdir(parents=True,exist_ok=True)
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
 for name,width,height,guest in [('reference',1487,1058,False),('wide',2048,1124,False),('tablet',1180,820,True),('phone',390,844,False),('compact',320,720,False)]:
  ctx=browser.new_context(viewport={'width':width,'height':height},reduced_motion='reduce')
  if not guest:ctx.add_cookies([{'name':'session','value':cookie,'url':url}])
  page=ctx.new_page();page.set_default_timeout(45000)
  errors=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  page.on('console',lambda m:errors.append(m.text) if m.type=='error' else None)
  page.goto(url+'/?activity=walking',wait_until='networkidle')
  page.wait_for_selector('.travel-diary[data-ready=true]')
  page.reload(wait_until='networkidle')
  assert page.locator('#locToggle').inner_text().strip().startswith('义乌市')
  assert page.locator('.travel-options').count()==0,'old duplicate bottom cards remain'
  assert page.locator('.travel-info').count()==0,'old technical bottom block remains'
  assert page.locator('.travel-selector .travel-select-option').count()>=1,'missing editorial selector'
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  assert page.locator('.editorial-case-picture').evaluate("el=>el.complete&&el.naturalWidth===1448&&el.naturalHeight===1086")
  assert page.locator('.brand span img').get_attribute('alt')=='穿搭日刊'
  assert page.locator('.brand span').evaluate('el=>getComputedStyle(el).color')!='rgba(0, 0, 0, 0)'
  assert page.locator('.editorial-title img').evaluate('el=>el.complete&&el.naturalWidth>0')
  # Verify the physical footprint against the measured opening and the
  # rendered volume against its authentic asset ratio; raised silhouettes
  # may extend up into the lid, but their bases remain in the lining.
  def assert_packing():
   packed=page.locator('.travel-case .packed')
   assert packed.evaluate_all("""els=>els.every(el=>{
      const art=el.closest('.editorial-artboard'), r=art.getBoundingClientRect();
      const sx=1448/r.width, sy=1086/r.height, c=getComputedStyle(el);
      const m=new DOMMatrixReadOnly(c.transform), x=parseFloat(c.left),y=parseFloat(c.top),
        w=parseFloat(c.width),h=parseFloat(c.height);
      const points=JSON.parse(el.dataset.footprint).map(p=>[p.x,p.y]);
      const validProjection=Math.abs(m.a-1)<.001&&Math.abs(m.d-1)<.001&&Math.abs(m.b)<.001&&m.c>=0&&m.c<.6;
      const actualRatio=(w*sx)/(h*sy), nativeRatio=el.naturalWidth/el.naturalHeight;
      const poly=[[311,613],[843,513],[1064,628],[468,779]];
      const inside=([px,py])=>poly.every(([ax,ay],i)=>{const [bx,by]=poly[(i+1)%4];return (bx-ax)*(py-ay)-(by-ay)*(px-ax)>=-2000});
      const shoe=el.classList.contains('shoes');
      const baselineOk=shoe||(y+h)*sy<=Math.max(...points.map(p=>p[1]))+19;
      const nativeAsset=shoe||el.currentSrc.includes("/volume/");
      return nativeAsset&&el.complete&&el.naturalWidth>0&&validProjection&&Math.abs(actualRatio-nativeRatio)<.06&&baselineOk&&points.every(p=>p[0]>=-1&&p[0]<=1449&&p[1]>=-1&&p[1]<=1087&&inside(p)!==shoe);
     })"""),'a floor footprint crosses the opening, volume distorts or baseline floats'
  assert_packing()
  assert page.locator('.travel-checklist img').count()==0,'duplicate category thumbnails returned'
  if width<1050:
   assert page.locator('.travel-note-front').evaluate("el=>{const last=el.querySelector('.travel-checklist li:last-child'), comfort=el.querySelector('.comfort');return !last||!comfort||comfort.getBoundingClientRect().top>=last.getBoundingClientRect().bottom+8}"), 'note checklist overlaps comfort'


  buttons=page.locator('.travel-selector .travel-select-option')
  for i in range(buttons.count()):
   buttons.nth(i).click();page.wait_for_function('Array.from(document.querySelectorAll(".packed")).every(i=>i.complete&&i.naturalWidth>0)');assert_packing()
   if name=='reference':page.locator('.editorial-artboard').screenshot(path=str(output/f'packing-candidate-{i+1}.png'))
  if buttons.count()>1:
   buttons.nth(1).click();assert_packing()
   assert buttons.nth(1).get_attribute('aria-pressed')=='true'
   assert page.locator('input[name=chose_index]').nth(1).evaluate('e=>e.checked')
   assert all(x in page.locator('.travel-checklist').inner_text() for x in page.locator('#outfitRest .look').nth(1).locator('.pieces b').all_text_contents())
  if page.locator('#travel-principles-button').count():
   page.locator('#travel-principles-button').click()
   assert page.locator('#travel-principles-dialog').evaluate('e=>e.open')
   page.keyboard.press('Escape')
   assert not page.locator('#travel-principles-dialog').evaluate('e=>e.open')
  page.evaluate("document.activeElement.blur();window.scrollTo(0,0)")
  page.wait_for_function("window.scrollY===0")
  assert not errors,errors
  if width<540:
    page.screenshot(path=str(output/f'viewport-{name}.png'))
    page.evaluate("window.scrollTo(0,document.body.scrollHeight)")
  page.screenshot(path=str(output/f'homepage-v5-{name}.png'),full_page=True)
  if not guest and page.locator('.travel-feedback').count():
    page.locator('.travel-feedback').click();page.wait_for_selector('.travel-notebook[data-side=back]')
    assert page.locator('.response[open]').is_visible()
    page.locator('.travel-feedback-back').click()
    page.wait_for_selector('.travel-notebook[data-side=front]')
    page.locator('.travel-feedback').click();page.wait_for_selector('.travel-notebook[data-side=back]')
    page.locator('label[for=woreYes]').click()
    if name=='reference':page.evaluate('window.scrollTo(0,0)')
    page.screenshot(path=str(output/f'feedback-v5-{name}.png'),full_page=True)
    if name=='wide':
      page.route('**/recommend/feedback',lambda route:route.fulfill(status=500,body='test failure'))
      page.locator('.response button[type=submit]').click();page.wait_for_selector('.travel-feedback-error')
      assert page.locator('.travel-stamp').count()==0 and page.locator('#woreYes').is_checked()
      page.unroute('**/recommend/feedback')
      previous_url=page.url;page.locator('.response button[type=submit]').click();page.wait_for_selector('.travel-stamp')
      assert page.url==previous_url
      from app.db import session_scope
      from app.models import Feedback
      with session_scope() as db:
        f=db.query(Feedback).order_by(Feedback.id.desc()).first()
        assert f and f.chosen_index==1 and f.wore_recommended is True
      print('confirmed real feedback write, selected candidate 2 + failure protection PASS',flush=True)
    else:
      page.locator('.travel-feedback-back').click();page.wait_for_selector('.travel-notebook[data-side=front]')
  if name=='reference':
   page.locator('.editorial-activity summary').click()
   page.locator('.travel-activities a[data-value=cycling]').click()
   page.wait_for_selector('.travel-diary[data-ready=true]')
   assert 'activity=cycling' in page.url and '骑行' in page.locator('.editorial-activity summary').inner_text()
   page.locator('.editorial-activity summary').click()
   page.locator('.travel-activities a[data-value=walking]').click()
   page.wait_for_selector('.travel-diary[data-ready=true]')
  page.locator('#themeToggle').click();assert page.locator('html').get_attribute('data-theme')=='dark'
  page.locator('.editorial-journey summary').first.click();page.locator('.travel-days a[data-value=tomorrow]').click();page.wait_for_selector('.travel-diary[data-ready=true]')
  assert '10' in page.locator('.travel-temp').inner_text() and not page.locator('.travel-feedback').count()
  assert_packing()
  if name=='reference':
   page.locator('#themeToggle').click();page.locator('.editorial-artboard').screenshot(path=str(output/'packing-tomorrow-10c.png'))
   page.locator('.editorial-journey summary').first.click();page.locator('.travel-days a[data-value=yesterday]').click();page.wait_for_selector('.travel-diary[data-ready=true]')
   assert '16' in page.locator('.travel-temp').inner_text();assert_packing()
   page.locator('.editorial-artboard').screenshot(path=str(output/'packing-yesterday-16c.png'))
  print(name,'PASS',flush=True);ctx.close()
 browser.close()
