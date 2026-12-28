import os,sys,tempfile,threading
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root));artifact=Path(os.environ['QA_ARTIFACT_DIR']);artifact.mkdir(parents=True,exist_ok=True)
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'wardrobe.db');os.environ['APP_ENV']='development'
from app import create_app
from app.db import session_scope
from app.models import GarmentCategory,User,WardrobeItem
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
app=create_app();app.config.update(TESTING=True,WTF_CSRF_ENABLED=False,SESSION_COOKIE_SECURE=False)
with app.test_client() as t:
 assert t.post('/auth/register',data={'username':'wardrobe_proof','password':'testonly123','password2':'testonly123'}).status_code==302
 cookie=t.get_cookie('session').value
with session_scope() as s:
 u=s.query(User).filter_by(username='wardrobe_proof').one();s.query(WardrobeItem).filter_by(user_id=u.id).delete()
 for name,nick in [('衬衫','蓝细条纹衬衫'),('薄毛衣','浅绿色薄毛衣'),('牛仔外套','水洗蓝牛仔外套'),('牛仔裤','浅蓝牛仔裤'),('运动鞋','步行运动鞋')]:
  cat=s.query(GarmentCategory).filter_by(name=name).one();s.add(WardrobeItem(user_id=u.id,category_id=cat.id,nickname=nick,active=True))
server=make_server('127.0.0.1',0,app);threading.Thread(target=server.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{server.server_port}'
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],args=['--no-sandbox','--disable-dev-shm-usage'])
 def context(width,height,touch=False,reduce=False):
  c=b.new_context(viewport={'width':width,'height':height},has_touch=touch,is_mobile=touch,reduced_motion='reduce' if reduce else 'no-preference');c.add_cookies([{'name':'session','value':cookie,'url':url}]);return c
 def visit(c):
  page=c.new_page();page.goto(url+'/wardrobe/?ink_preview=1',wait_until='networkidle');page.reload(wait_until='networkidle');page.wait_for_selector('.ink-wardrobe-proof.room #panel-hanging .pick');page.wait_for_function("Array.from(document.querySelectorAll('#panel-hanging .thumbnail')).slice(0,3).every(i=>i.complete&&i.naturalWidth>0)");return page
 c=context(1487,1058);page=visit(c);cards=page.locator('#panel-hanging .comic-wardrobe-card');assert cards.count()==3
 assert all('ink-proof/wardrobe/' in src for src in cards.locator('img').evaluate_all('els=>els.map(e=>e.getAttribute("src"))'))
 assert page.locator('#wardrobeCaptionStrip button').all_text_contents()==['衬衫','毛衣','牛仔衣'];assert cards.nth(1).locator('.turn-side').evaluate("e=>getComputedStyle(e).opacity")=='1';page.screenshot(path=str(artifact/'wardrobe-rest-desktop.png'));pick=cards.nth(1).locator('.pick');box0=pick.bounding_box();pick.hover();page.wait_for_timeout(450)
 assert cards.nth(1).locator('.turn-front').evaluate("e=>getComputedStyle(e).opacity")=='1';assert cards.nth(1).evaluate("e=>e.classList.contains('is-forward')") and cards.nth(0).evaluate("e=>e.classList.contains('space-left')") and cards.nth(2).evaluate("e=>e.classList.contains('space-right')")
 assert page.locator('#pieceInfo h3').inner_text()==cards.nth(1).get_attribute('data-name');assert pick.bounding_box()==box0
 page.screenshot(path=str(artifact/'wardrobe-hover-desktop.png'));page.mouse.move(1450,40);page.wait_for_timeout(450);assert page.locator('.is-forward').count()==0;page.screenshot(path=str(artifact/'wardrobe-return-desktop.png'));assert (artifact/'wardrobe-return-desktop.png').read_bytes()==(artifact/'wardrobe-rest-desktop.png').read_bytes()
 pick.focus();pick.press('ArrowRight');assert page.locator('#pieceInfo h3').inner_text()==cards.nth(2).get_attribute('data-name');page.locator('#pieceActions summary').click();page.locator('.nick-panel.is-portal').wait_for();page.keyboard.press('Escape');page.locator('.nick-panel.is-portal').wait_for(state='hidden')
 page.locator('#findItem').fill('蓝细条纹');assert cards.locator('.pick:visible').count()==1;page.locator('#findItem').fill('');page.locator('#filterLayer').select_option('outer');assert cards.locator('.pick:visible').count()==1;page.locator('#filterLayer').select_option('')
 page.locator('#tab-lower').click();page.locator('#panel-lower [data-shelf-row=bottom] .pick').wait_for();assert '/ink-proof/folded/' in page.locator('#panel-lower [data-shelf-row=bottom] .thumbnail').get_attribute('src');assert 'lower-cabinet.webp' in page.locator('#layerStage').evaluate("e=>getComputedStyle(e,'::before').backgroundImage");page.locator('#panel-lower [data-shelf-row=footwear] .pick').wait_for();assert '/ink-proof/folded/' in page.locator('#panel-lower [data-shelf-row=footwear] .thumbnail').get_attribute('src');page.screenshot(path=str(artifact/'wardrobe-lower-desktop.png'));assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');print('desktop mouse, release, fixed hitbox, detail, keyboard, edit, search, category and lower shelf tabs PASS',flush=True);c.close()
 c=context(390,844,True);page=visit(c);cards=page.locator('#panel-hanging .comic-wardrobe-card');pick=cards.nth(1).locator('.pick');page.screenshot(path=str(artifact/'wardrobe-rest-mobile.png'),full_page=True)
 pick.tap();page.wait_for_timeout(450);assert cards.nth(1).evaluate("e=>e.classList.contains('is-forward')");assert page.locator('#pieceInfo h3').inner_text()==cards.nth(1).get_attribute('data-name');assert not page.locator('.nick-panel.is-portal').count();page.screenshot(path=str(artifact/'wardrobe-select-mobile.png'),full_page=True)
 pick.tap();page.locator('.nick-panel.is-portal').wait_for();page.screenshot(path=str(artifact/'wardrobe-edit-mobile.png'),full_page=True);page.locator('.nick-panel.is-portal .comic-edit-close').tap();page.locator('.nick-panel.is-portal').wait_for(state='hidden');assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');print('mobile first tap select, second tap real editor, close, no overflow PASS',flush=True);c.close()
 c=context(1487,1058,reduce=True);page=visit(c);page.locator('#panel-hanging .pick').nth(1).hover();assert page.locator('#panel-hanging .thumbnail').nth(1).evaluate("e=>getComputedStyle(e).transitionDuration")== '0s';c.close()
 with session_scope() as s:
  u=s.query(User).filter_by(username='wardrobe_proof').one();cat=s.query(GarmentCategory).filter_by(name='衬衫').one()
  for i in range(121):s.add(WardrobeItem(user_id=u.id,category_id=cat.id,nickname=f'测试衬衫 {i+1:03}',active=True))
 c=context(1487,1058);page=visit(c);assert page.locator('#panel-hanging .comic-wardrobe-card').count()==124;assert page.locator('#closet-title').inner_text().endswith('126 件')
 page.locator('[data-shelf-delta="1"]').click();page.wait_for_timeout(500);assert page.locator('#panel-hanging .list').evaluate('e=>e.scrollLeft')>0;page.locator('#findItem').fill('测试衬衫 121');assert page.locator('#panel-hanging .pick:visible').count()==1;page.locator('#findItem').fill('');page.locator('#overview').click();assert page.locator('.room.compact').count()==1;page.locator('#overview').click();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');print('126 actual rows, 124 hung pieces, scroll next, search last piece, optional compact, reduced motion PASS',flush=True);c.close();b.close()
