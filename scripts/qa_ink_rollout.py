"""Exercise all actual standard categories and art layers on isolated test DB."""
import os,sys,tempfile,threading
from pathlib import Path
from urllib.parse import unquote
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
artifact=Path(os.environ['QA_ARTIFACT_DIR']);artifact.mkdir(exist_ok=True)
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'wardrobe.db');os.environ['APP_ENV']='development'
from app import create_app
from app.db import session_scope
from app.models import GarmentCategory,User,WardrobeItem
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
app=create_app();app.config.update(TESTING=True,WTF_CSRF_ENABLED=False,SESSION_COOKIE_SECURE=False)
with app.test_client() as t:
 assert t.post('/auth/register',data={'username':'ink_rollout','password':'testonly123','password2':'testonly123'}).status_code==302
 cookie=t.get_cookie('session').value
with session_scope() as s:
 u=s.query(User).filter_by(username='ink_rollout').one();s.query(WardrobeItem).filter_by(user_id=u.id).delete()
 cats=s.query(GarmentCategory).all();assert len(cats)==26
 for cat in cats:s.add(WardrobeItem(user_id=u.id,category_id=cat.id,nickname='测试 '+cat.name,active=True))
srv=make_server('127.0.0.1',0,app);threading.Thread(target=srv.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{srv.server_port}'
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],args=['--no-sandbox','--disable-dev-shm-usage'])
 for w,h in [(1487,1058),(390,844)]:
  ctx=b.new_context(viewport={'width':w,'height':h},has_touch=w<500,is_mobile=w<500);ctx.add_cookies([{'name':'session','value':cookie,'url':url}]);page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto(url+'/wardrobe/',wait_until='networkidle');page.wait_for_selector('.ink-wardrobe-proof.room')
  assert page.locator('.comic-wardrobe-card').count()==26
  assert not page.locator('.ink-proof-label').count()
  assert page.locator('#panel-hanging .turn-stage').count()==17
  imgs=page.locator('.comic-wardrobe-card img.thumbnail,.turn-stage img')
  paths=imgs.evaluate_all('els=>els.map(e=>e.getAttribute("src"))')
  assert len(paths)==60,(len(paths),paths)
  assert all('/ink-proof/' in x for x in paths)
  for endpoint in set(paths):
   resp=ctx.request.get(url+endpoint);assert resp.ok,(endpoint,resp.status)
  page.evaluate("document.querySelectorAll('img[loading=lazy]').forEach(e=>e.loading='eager')")
  page.wait_for_function("Array.from(document.querySelectorAll('#panel-hanging img')).every(i=>i.complete&&i.naturalWidth>0)")
  page.screenshot(path=str(artifact/f'all-hanging-{w}.png'),full_page=True)
  page.locator('#filterLayer').select_option('outer')
  page.wait_for_timeout(450);page.screenshot(path=str(artifact/f'outer-{w}.png'),full_page=True)
  assert page.locator('#panel-hanging .pick:visible').count()==7
  page.locator('#filterLayer').select_option('')
  assert page.locator('.layer-tab').count()==2
  page.locator('#tab-lower').click();page.wait_for_selector('#panel-lower:visible');page.wait_for_function("Array.from(document.querySelectorAll('#panel-lower img')).every(i=>i.complete&&i.naturalWidth>0)")
  assert page.locator('#panel-lower [data-shelf-row=bottom] .pick').count()==5
  assert page.locator('#panel-lower [data-shelf-row=footwear] .pick').count()==4
  assert page.locator('#panel-lower [data-shelf-row=bottom]').is_visible() and page.locator('#panel-lower [data-shelf-row=footwear]').is_visible()
  assert page.locator('#wardrobeCaptionStrip button').evaluate_all('els=>els.every(e=>e.scrollWidth<=e.clientWidth+1)'), 'short labels must be fully visible'
  assert page.locator('.lower-caption-row').count()==2
  assert page.locator('.lower-caption-row').evaluate_all("rows=>rows.every(row=>{const els=[...row.querySelectorAll('button')];const b=els.map(e=>e.getBoundingClientRect());return b.every((r,i)=>i===0||r.left>=b[i-1].right-1)})"), 'labels cannot overlap'
  if w>500:
   assert page.locator('#panel-lower [data-shelf-row=bottom]').evaluate('e=>e.scrollWidth<=e.clientWidth+1'), 'five folded items must fit on desktop'
  page.locator('#panel-lower [data-shelf-row=footwear] .pick').first.click();assert '凉鞋' in page.locator('#pieceInfo h3').inner_text()
  page.screenshot(path=str(artifact/f'all-lower-{w}.png'),full_page=True)
  page.locator('[data-open-wardrobe]').click();page.locator('#manual[open]').wait_for()
  opts=page.locator('#categorySelect option[data-layer]');assert opts.count()==26
  art=opts.evaluate_all('els=>els.map(e=>e.dataset.inkArt)')
  assert all(a and '/ink-proof/' in a for a in art)
  for i in [0,6,15,21,25]:
   page.locator('#categorySelect').select_option(opts.nth(i).get_attribute('value'))
   page.wait_for_function("document.querySelector('#wardrobePreview').complete&&document.querySelector('#wardrobePreview').naturalWidth>0")
   assert '/ink-proof/' in page.locator('#wardrobePreview').get_attribute('src')
  page.screenshot(path=str(artifact/f'add-{w}.png'),full_page=True)
  assert not errors,errors
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  ctx.close()
  g=b.new_context(viewport={'width':w,'height':h});page=g.new_page()
  for route in ['login','register']:
   page.goto(url+'/auth/'+route,wait_until='networkidle')
   page.wait_for_function("document.querySelector('.comic-passport-art')?.complete&&document.querySelector('.comic-passport-art')?.naturalWidth>0")
   assert 'ink-proof/auth.webp' in page.locator('.comic-passport-art').get_attribute('src')
   assert page.locator('#username').is_visible() and page.locator('#password').is_visible()
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
   page.screenshot(path=str(artifact/f'{route}-{w}.png'),full_page=True)
  g.close()
  print(w,'26 garments, 17x3 angles + 9 lower items, actual drawer category images, login/register PASS',flush=True)
 # Populate both lower shelves beyond one page: independent row scrollers,
 # shared next control, stable actual selection and search by full name.
 with session_scope() as s:
  u=s.query(User).filter_by(username='ink_rollout').one()
  for kind in ('牛仔裤','运动鞋'):
   cat=s.query(GarmentCategory).filter_by(name=kind).one()
   for i in range(20):s.add(WardrobeItem(user_id=u.id,category_id=cat.id,nickname=f'{kind} 扩展 {i:02d}',active=True))
 c=b.new_context(viewport={'width':1487,'height':1058});c.add_cookies([{'name':'session','value':cookie,'url':url}]);p=c.new_page()
 p.goto(url+'/wardrobe/',wait_until='networkidle');p.locator('#tab-lower').click();p.locator('#panel-lower:visible').wait_for()
 assert p.locator('[data-shelf-row=bottom] .pick').count()==25
 assert p.locator('[data-shelf-row=footwear] .pick').count()==24
 p.locator('[data-shelf-delta="1"]').click();p.wait_for_timeout(550)
 assert p.locator('[data-shelf-row=bottom]').evaluate('e=>e.scrollLeft')>0 and p.locator('[data-shelf-row=footwear]').evaluate('e=>e.scrollLeft')>0
 p.locator('#findItem').fill('运动鞋 扩展 19')
 assert p.locator('[data-shelf-row=footwear] .pick:visible').count()==1
 assert '运动鞋 扩展 19' in p.locator('#pieceInfo h3').inner_text()
 p.locator('#findItem').fill('');p.locator('#overview').click();assert p.locator('.room.compact').count()==1
 p.locator('#overview').click();assert p.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
 print('49 actual lower-shelf entries: both rows page, search last shoe, compact toggle PASS',flush=True);c.close();b.close()
