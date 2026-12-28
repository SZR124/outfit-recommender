"""Actual browser flow for comic wardrobe drawer and real persisted mutations."""
import os,tempfile,threading,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
output=Path(os.getenv('QA_ARTIFACT_DIR',tempfile.mkdtemp(prefix='outfit-v5-qa-')));output.mkdir(parents=True,exist_ok=True)
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'audit.db');os.environ['APP_ENV']='development'
from app import create_app
from app.db import session_scope
from app.models import User,WardrobeItem
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
app=create_app();app.config.update(TESTING=True,WTF_CSRF_ENABLED=False,SESSION_COOKIE_SECURE=False)
server=make_server('127.0.0.1',0,app);threading.Thread(target=server.serve_forever,daemon=True).start()
url=f'http://127.0.0.1:{server.server_port}'
with sync_playwright() as p:
 exe=os.getenv('CHROMIUM_EXECUTABLE')
 b=p.chromium.launch(**({'executable_path':exe} if exe else {}))
 for label,w,h in [('desktop',1672,941),('mobile',390,844)]:
  ctx=b.new_context(viewport={'width':w,'height':h},reduced_motion='reduce');page=ctx.new_page();page.set_default_timeout(10000)
  with app.test_client() as c:
   assert c.post('/auth/register',data={'username':'wardrobe-'+label,'password':'password123','password2':'password123'}).status_code==302
   cookie=c.get_cookie('session').value
  ctx.add_cookies([{'name':'session','value':cookie,'url':url}])
  page.goto(url+'/wardrobe/');assert page.locator('.comic-wardrobe').count()==1
  assert page.locator('.comic-empty-hanger').evaluate('e=>e.complete&&e.naturalWidth>0')
  assert not page.locator('#manual').evaluate('e=>e.open')
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  page.screenshot(path=str(output/f'wardrobe-v5-empty-{label}.png'),full_page=True)
  page.locator('[data-open-wardrobe]').first.click();assert page.locator('#manual').evaluate('e=>e.open')
  page.locator('#categorySelect').select_option(label='短袖T恤');page.fill('#nickname', 'QA shirt')
  page.screenshot(path=str(output/f'wardrobe-v5-add-{label}.png'),full_page=True)
  page.locator('#manual form button[type=submit]').click();page.wait_for_url('**/wardrobe/**')
  page.wait_for_selector('.comic-wardrobe-card')
  assert page.locator('.comic-wardrobe-card .thumbnail').first.get_attribute('src').startswith('/static/img/travel/hanging/')
  with session_scope() as s:
   u=s.query(User).filter_by(username='wardrobe-'+label).one();it=s.query(WardrobeItem).filter_by(user_id=u.id).one();ident=it.id;uid=u.id;assert it.nickname=='QA shirt'
  page.locator('#pieceInfo .nick-btn').first.click();page.wait_for_selector('.nick-panel.is-portal:visible')
  page.fill('#nick_'+str(ident),'QA renamed')
  page.locator('.nick-panel.is-portal form[action$="/rename"] button').click()
  page.wait_for_selector('#wardrobeCaptionStrip button')
  assert 'QA renamed' in page.locator('#wardrobeCaptionStrip button').first.inner_text()
  page.locator('#pieceInfo form[action$="/toggle"] button').click()
  page.wait_for_selector('.comic-wardrobe-card.is-off')
  with session_scope() as s:assert s.get(WardrobeItem,ident).active is False
  page.locator('#pieceInfo form[action$="/delete"] button').click()
  page.wait_for_selector('#confirmModal:not([hidden])')
  page.locator('#confirmModal [data-modal-cancel]').last.click()
  assert page.locator('.comic-wardrobe-card').count()==1
  page.locator('#pieceInfo form[action$="/delete"] button').click()
  page.locator('#confirmModal .modal-ok').click()
  page.wait_for_selector('.comic-empty-hanger')
  with session_scope() as s:assert s.get(WardrobeItem,ident) is None
  page.locator('form[action$="/apply-template/full"] button').first.click()
  page.wait_for_selector('#confirmModal:not([hidden])')
  page.locator('#confirmModal .modal-ok').click()
  page.wait_for_selector('.comic-wardrobe-card')
  assert page.locator('.layer-tab').count()==5
  with session_scope() as s:assert s.query(WardrobeItem).filter_by(user_id=uid).count()==26
  page.locator('#tab-outer').click();assert page.locator('#tab-outer').get_attribute('aria-selected')=='true'
  page.reload(wait_until='networkidle')
  page.locator('#panel-outer .pick').nth(2).click()
  page.wait_for_function("""[...document.querySelectorAll('#panel-outer .pick img')].slice(0,3).every(i=>i.naturalWidth>0&&i.getBoundingClientRect().height>88)""")
  page.screenshot(path=str(output/f'wardrobe-v5-full-{label}.png'),full_page=True)

  # Every displayed upper garment is the single integrated hanger asset.
  # For flat-storage tabs, the object's lower edge must meet the actual
  # measured board, not hover mid-cabinet. Labels are outside the artboard.
  for layer in ['inner','mid','outer','bottom','footwear']:
   page.locator('#tab-'+layer).click()
   page.wait_for_function('layer=>document.querySelector(".room").dataset.shelfLayer===layer',arg=layer)
   page.wait_for_function('layer=>[...document.querySelectorAll("#panel-"+layer+" .pick img")].slice(0,3).every(i=>i.complete&&i.naturalWidth>0)',arg=layer)
   assert page.locator('#wardrobeCaptionStrip').is_visible()
   assert page.locator('#wardrobeCaptionStrip button').count()>=1
   assert page.locator('#wardrobeCaptionStrip').bounding_box()['y']>=page.locator('#layerStage').bounding_box()['y']+page.locator('#layerStage').bounding_box()['height']-1
   if layer in ('inner','mid','outer','bottom'):
    assert page.locator('#panel-'+layer+' .pick img').evaluate_all("els=>els.every(i=>i.currentSrc.includes('/hanging/'))")
    assert page.locator('#panel-'+layer+' .pick').first.evaluate("e=>getComputedStyle(e,'::before').content==='none'")
    assert page.locator('#panel-'+layer+' .pick img').evaluate_all("els=>els.every(i=>{const a=i.closest('#layerStage').getBoundingClientRect();const y=i.getBoundingClientRect().top-a.top;return Math.abs(y/a.height-.13)<.02})")
   else:
    assert page.locator('#layerStage').evaluate("e=>getComputedStyle(e).backgroundImage.includes('shoerack')")
    ratio=.61
    assert page.locator('#panel-'+layer+' .pick img').evaluate_all("(els,ratio)=>els.every(i=>{const a=i.closest('#layerStage').getBoundingClientRect();const y=i.getBoundingClientRect().bottom-a.top;return Math.abs(y/a.height-ratio)<.055})",ratio)
   page.screenshot(path=str(output/f'wardrobe-{layer}-{label}.png'),full_page=True)
  page.locator('#tab-outer').click();
  page.locator('[data-shelf-delta="1"]').click();page.wait_for_function("document.querySelector('#panel-outer .list').scrollLeft > 0")
  assert page.locator('.comic-shelf-nav').count()==1
  page.screenshot(path=str(output/f'wardrobe-v5-scroll-{label}.png'),full_page=True)
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  ctx.close();print(label,'PASS',flush=True)
 b.close()
