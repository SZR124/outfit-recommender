"""Local-only fixture, real recommender, browser real DOM."""
import os,sys,tempfile,threading
from urllib.parse import unquote
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
artifact=Path(os.environ['QA_ARTIFACT_DIR']); artifact.mkdir(exist_ok=True)
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'audit.db')
os.environ['APP_ENV']='development'
from app import create_app
from app.services.weather import DailySummary
from app.db import session_scope
from app.models import GarmentCategory,User,WardrobeItem
import app.routes.main as routes
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
app=create_app()
today=DailySummary(date='2026-12-28',ta_mean=8,ta_max=12,ta_min=5,weather_code=1,wind_speed=2)
w=today.to_weather('义乌市');w.today_daily=today;w.tomorrow_daily=today;w.yesterday_daily=today
routes.get_weather_cached=lambda *a,**k:w
app.config.update(TESTING=True,WTF_CSRF_ENABLED=False,SESSION_COOKIE_SECURE=False)
with app.test_client() as t:
 assert t.post('/auth/register',data={'username':'ink_demo','password':'testonly123','password2':'testonly123'}).status_code==302
 cookie=t.get_cookie('session').value
with session_scope() as s:
 u=s.query(User).filter_by(username='ink_demo').one()
 s.query(WardrobeItem).filter_by(user_id=u.id).delete()
 for name in ('衬衫','薄毛衣','牛仔裤','运动鞋'):
  cat=s.query(GarmentCategory).filter_by(name=name).one()
  s.add(WardrobeItem(user_id=u.id,category_id=cat.id,active=True))
server=make_server('127.0.0.1',0,app);threading.Thread(target=server.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{server.server_port}'
def check_contact_shadow(page, name):
    """Compare the shipped blend with the same browser scene, blend disabled."""
    from io import BytesIO
    from PIL import Image
    import numpy as np

    scene = page.locator('.editorial-artboard')
    def pixels():
        return np.array(Image.open(BytesIO(scene.screenshot())).convert('RGB'), dtype=int)

    painted = pixels()
    off = page.add_style_tag(content='.editorial-artboard::after {display:none!important}')
    original = pixels()
    off.evaluate('style => style.remove()')
    h, w = painted.shape[:2]

    # Three zones formerly occupied by warm scan paper along the lower left.
    for top, bottom, left, right in [(.75,.80,.145,.16),(.84,.86,.19,.205),(.88,.895,.218,.232)]:
        region = np.s_[int(h*top):int(h*bottom), int(w*left):int(w*right)]
        before, after = (im[region].mean(axis=(0,1)) for im in (original, painted))
        print(name, 'contact shadow RGB', before.round(1), '->', after.round(1), flush=True)
        assert before[0]-after[0] > 15 and after[2]>after[0]
    blue = (original[:,:,2]-original[:,:,0]>38) & (original[:,:,0]<145)
    assert np.abs(original[blue]-painted[blue]).max() <= 2, 'blue case paint changed'
    assert np.abs(original[:int(h*.60)]-painted[:int(h*.60)]).max() <= 1  # 8-bit rounding
    assert scene.evaluate("""el => [...el.querySelectorAll('.packed,.editorial-case-lip')]
        .every(img => +getComputedStyle(img).zIndex > +getComputedStyle(el,'::after').zIndex)""")

with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],args=['--no-sandbox','--disable-dev-shm-usage'])
 for name,width,height in [('desktop',1487,1058),('mobile',390,844)]:
  c=b.new_context(viewport={'width':width,'height':height},reduced_motion='reduce');c.add_cookies([{'name':'session','value':cookie,'url':url}]);page=c.new_page();errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
  page.goto(url+'/?activity=walking&ink_preview=1',wait_until='networkidle')
  page.wait_for_selector('.travel-diary[data-ready=true]')
  page.reload(wait_until='networkidle');page.wait_for_selector('.travel-diary[data-ready=true]')
  print(name, 'looks',page.locator('#outfitRest .look').count(),flush=True)
  candidates=page.locator('.travel-select-option')
  selected=False
  for i in range(candidates.count()):
   candidates.nth(i).click();page.wait_for_function("Array.from(document.querySelectorAll('.packed')).every(i=>i.complete&&i.naturalWidth>0)")
   sources=page.locator('.packed').evaluate_all("els=>els.map(e=>e.getAttribute('src'))")
   print(i,sources,flush=True)
   if any('衬衫.webp' in unquote(a) for a in sources) and any('薄毛衣.webp' in unquote(a) for a in sources):
    selected=True;break
  assert selected, 'actual recommendation lacked both sample garments'
  assert page.locator('input[name=chose_index]').nth(i).evaluate('e=>e.checked')
  assert page.locator('.ink-proof-label').is_visible()
  assert all('/ink-proof/folded/' in a for a in sources)
  assert 'room.webp' in page.locator('.editorial-artboard').evaluate("e=>getComputedStyle(e,'::before').backgroundImage")
  assert '/ink-proof/weather/' in page.locator('.weather-icon').get_attribute('src')
  assert page.locator('.editorial-case-picture').evaluate('i=>i.complete && i.naturalWidth===1448')
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  assert not errors,errors
  page.screenshot(path=str(artifact/f'ink-proof-{name}.png'),full_page=True)
  page.screenshot(path=str(artifact/f'ink-proof-{name}-viewport.png'))
  page.locator('.editorial-artboard').screenshot(path=str(artifact/f'ink-proof-{name}-art.png'))
  check_contact_shadow(page, name)
  if candidates.count()>1:
   candidates.nth(1).click();assert candidates.nth(1).get_attribute('aria-pressed')=='true';assert page.locator('input[name=chose_index]').nth(1).evaluate('e=>e.checked');candidates.nth(i).click()
  page.locator('.travel-feedback').click();page.wait_for_selector('.travel-notebook[data-side=back]');page.locator('.travel-feedback-back').click();page.wait_for_selector('.travel-notebook[data-side=front]')
  page.goto(url+'/?activity=walking',wait_until='networkidle');page.wait_for_selector('.travel-diary[data-ready=true]');assert not page.locator('.ink-proof-label').count();assert 'ink-proof/case.webp' in page.locator('.editorial-case-picture').get_attribute('src');assert page.locator('.brand-mark').evaluate('i=>i.complete&&i.naturalWidth>0');page.screenshot(path=str(artifact/f'home-{name}.png'),full_page=True);app.config['INK_STYLE_ENABLED']=False;page.reload(wait_until='networkidle');page.wait_for_selector('.travel-diary[data-ready=true]');assert 'folio/case.webp' in page.locator('.editorial-case-picture').get_attribute('src');app.config['INK_STYLE_ENABLED']=True
  print(name,'PASS',flush=True);c.close()
 b.close()
