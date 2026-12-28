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
 for cat in cats:s.add(WardrobeItem(user_id=u.id,category_id=cat.id,nickname='测试 '+cat.name,active=True,waterproof=cat.name=='运动裤',feedback_cnt=3 if cat.name=='运动裤' else 0))
srv=make_server('127.0.0.1',0,app);threading.Thread(target=srv.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{srv.server_port}'
def check_shelves(page):
    """Measure the real scrolled rectangles, including partially visible items."""
    assert page.locator('#wardrobeCaptionStrip').is_hidden()
    for row in ['bottom', 'footwear']:
        shelf = page.locator(f'#panel-lower [data-shelf-row={row}]')
        rects = shelf.evaluate("""list => {
            const box = list.getBoundingClientRect(), center = r => (r.left+r.right)/2;
            return [...list.querySelectorAll('li:not([hidden]) .pick')].map(button => {
                const image = button.querySelector('img').getBoundingClientRect();
                const label = button.querySelector('.shelf-name').getBoundingClientRect();
                return {dx: Math.abs(center(image)-center(label)), left: image.left,
                    right:image.right, nameLeft:label.left, nameRight:label.right,
                    gap:image.top-label.bottom, head:label.top-box.top, foot:box.bottom-image.bottom,
                    title:button.title, category:button.parentElement.dataset.category,
                    label:button.querySelector('.shelf-name').textContent,
                    onscreen:image.left<box.right-1 && image.right>box.left+1};
            }).filter(r=>r.onscreen);
        }""")
        gaps = []
        for i, item in enumerate(rects):
            assert item['dx']<1 and item['head']>=-1 and abs(item['foot'])<1, item
            assert -1<=item['gap']<=10, item
            assert item['label'].startswith((item['category'],item['title'])) and len(item['label'])<=8
            if i:
                gaps.append(item['left']-rects[i-1]['right'])
                assert gaps[-1]>=0 and item['nameLeft']>=rects[i-1]['nameRight'], rects
        if len(gaps)>=3:
            assert max(gaps)-min(gaps)>2, gaps
        print(page.viewport_size['width'],row,'label dx', [round(r['dx'],2) for r in rects],
              'gaps', [round(g,1) for g in gaps], flush=True)

def check_selected(page, card):
    assert card.locator('.pick').get_attribute('aria-pressed')=='true'
    assert page.locator('#pieceInfo h3').inner_text()==card.get_attribute('data-name')
    key=card.get_attribute('data-key')
    for action in ('toggle','delete'):
        assert f'/{key}/' in page.locator(f'#pieceActions form[action$="/{action}"]').get_attribute('action')
    fields=page.locator('#pieceInfo dd:visible').all_inner_texts()
    assert all(field.strip() and field!='—' for field in fields), fields
    assert page.locator('#pieceInfo dl dt:visible').count()==len(fields)

def check_paging(browser, width):
    mobile=width<500
    ctx=browser.new_context(viewport={'width':width,'height':844 if mobile else 1058},
                            has_touch=mobile,is_mobile=mobile,
                            reduced_motion='reduce' if mobile else 'no-preference')
    ctx.add_cookies([{'name':'session','value':cookie,'url':url}])
    page=ctx.new_page()
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(url+'/wardrobe/',wait_until='networkidle')
    page.reload(wait_until='networkidle')
    page.locator('#tab-lower').click()
    rows=[page.locator(f'#panel-lower [data-shelf-row={row}]') for row in ['bottom','footwear']]
    assert [row.locator('.pick').count() for row in rows]==[25,24]
    for row in rows:
        names=row.locator('.shelf-name').all_text_contents()
        assert len(set(names))==len(names)
    def offsets():
        return [r.evaluate('el=>el.scrollLeft') for r in rows]
    page.locator('[data-shelf-delta="1"]').click()
    page.wait_for_timeout(600)
    x,y=offsets()
    assert x>0 and y>0
    check_shelves(page)
    rows[0].evaluate("el=>el.scrollBy({left:el.clientWidth,behavior:'instant'})")
    page.wait_for_timeout(250)
    assert offsets()[0]>x and offsets()[1]==y, 'rows must scroll independently'
    check_shelves(page)
    last=rows[1].locator('li').last
    if mobile:
        rows[1].evaluate('el=>el.scrollLeft=el.scrollWidth')
        page.wait_for_timeout(200)
        last.locator('.shelf-name').tap()
        assert last.locator('img').evaluate("img=>getComputedStyle(img).transitionDuration")=='0s'
    else:
        rows[1].locator('.pick').nth(5).press('End')
    page.wait_for_timeout(350)
    check_selected(page,last)
    check_shelves(page)
    # Full-document capture can temporarily resize mobile layout and reset
    # nested snap positions. Keep the actual viewport for this scrolled state.
    before=offsets()
    page.screenshot(path=str(artifact/f'lower-49-{width}.png'))
    assert offsets()==before
    check_selected(page,last)
    if mobile:
        for size in [428,390]:
            page.set_viewport_size({'width':size,'height':844})
            page.wait_for_timeout(250)
            check_selected(page,last)
            check_shelves(page)
    target=rows[1].locator('li[data-name="运动鞋 扩展 19"]')
    label=target.locator('.shelf-name').inner_text()
    assert label=='运动鞋 19', label
    page.locator('#findItem').fill('运动鞋 扩展 19')
    assert rows[1].locator('.pick:visible').count()==1
    assert '运动鞋 扩展 19' in page.locator('#pieceInfo h3').inner_text()
    assert rows[1].locator('.shelf-name:visible').inner_text()==label
    check_shelves(page)
    page.locator('#findItem').fill('无匹配')
    assert page.locator('#pieceInfo dl').is_hidden() and not page.locator('#pieceActions form').count()
    page.locator('#findItem').fill('')
    page.locator('#overview').click()
    assert page.locator('.room.compact').count()==1 and page.locator('.shelf-name:visible').count()==0
    page.locator('#overview').click()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    assert not errors, errors
    print(width,'49 lower entries, independent scroll, labels, selection, last shoe, empty results, compact PASS',flush=True)
    ctx.close()

def check_actions(browser):
    ctx=browser.new_context(viewport={'width':390,'height':844},has_touch=True,is_mobile=True)
    ctx.add_cookies([{'name':'session','value':cookie,'url':url}])
    page=ctx.new_page()
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(url+'/wardrobe/',wait_until='networkidle')
    page.locator('[data-open-wardrobe]').tap()
    page.locator('#categorySelect').select_option(label='凉鞋')
    page.locator('#nickname').fill('雨天凉鞋')
    page.locator('#manual input[name=waterproof]').check()
    def submit(selector):
        with page.expect_navigation(wait_until='networkidle'):
            page.locator(selector).tap()
        page.locator('#panel-lower:visible').wait_for()
    submit('#manual form button[type=submit]')
    card=page.locator('#panel-lower [data-name=雨天凉鞋]')
    key=card.get_attribute('data-key')
    card=page.locator(f'#panel-lower li[data-key="{key}"]')
    card.locator('.shelf-name').tap()
    check_selected(page,card)
    assert '防水' in page.locator('[data-field=props]').inner_text()
    page.locator('#pieceActions summary').tap()
    page.locator(f'.nick-panel.is-portal #nick_{key}').fill('旅行凉鞋')
    submit('.nick-panel.is-portal form[action$="/rename"] button')
    assert card.get_attribute('data-name')=='旅行凉鞋'
    assert card.locator('.shelf-name').inner_text()=='旅行凉鞋'
    check_selected(page,card)
    submit('#pieceActions form[action$="/toggle"] button')
    assert card.evaluate("el=>el.classList.contains('is-off')")
    page.locator('#filterItems').select_option('no')
    assert page.locator('#panel-lower .pick:visible').count()==1
    check_selected(page,card)
    assert page.locator('[data-field=status]').inner_text()=='已停用'
    submit('#pieceActions form[action$="/toggle"] button')
    assert not card.evaluate("el=>el.classList.contains('is-off')")
    check_selected(page,card)
    remove=page.locator('#pieceActions form[action$="/delete"] button')
    remove.tap()
    page.locator('#confirmModal [data-modal-cancel]').last.tap()
    check_selected(page,card)
    remove.tap()
    submit('#confirmModal .modal-ok')
    assert not card.count()
    with session_scope() as s:
        assert s.get(WardrobeItem,int(key)) is None
    app.config['INK_STYLE_ENABLED']=False
    try:
        page.reload(wait_until='networkidle')
        assert page.locator('.layer-tab').count()==5
        assert not page.locator('.ink-wardrobe-proof,.shelf-name').count()
        page.locator('#tab-footwear').tap()
        assert page.locator('#wardrobeCaptionStrip button').first.is_visible()
    finally:
        app.config['INK_STYLE_ENABLED']=True
    assert not errors, errors
    print('mobile real add, rename, toggle twice, filter, cancel and confirm removal, five-tab rollback PASS',flush=True)
    ctx.close()

with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],args=['--no-sandbox','--disable-dev-shm-usage'])
 for w,h in [(1487,1058),(390,844)]:
  ctx=b.new_context(viewport={'width':w,'height':h},has_touch=w<500,is_mobile=w<500);ctx.add_cookies([{'name':'session','value':cookie,'url':url}]);page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto(url+'/wardrobe/',wait_until='networkidle');page.wait_for_selector('.ink-wardrobe-proof.room')
  page.reload(wait_until='networkidle')  # dismiss one-time registration flash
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
  check_shelves(page)
  trousers=page.locator('#panel-lower [data-category=运动裤]')
  label=trousers.locator('.shelf-name')
  label.tap() if w<500 else label.click()
  check_selected(page,trousers)
  assert '防水' in page.locator('[data-field=props]').inner_text()
  assert page.locator('[data-field=feedback]').inner_text()=='3 次'
  page.wait_for_timeout(300)
  page.screenshot(path=str(artifact/f'lower-fields-{w}.png'),full_page=True)
  if w>500:
   assert page.locator('#panel-lower [data-shelf-row=bottom]').evaluate('e=>e.scrollWidth<=e.clientWidth+1'), 'five folded items must fit on desktop'
  page.locator('#panel-lower [data-shelf-row=footwear] .pick').first.click();assert '凉鞋' in page.locator('#pieceInfo h3').inner_text()
  check_selected(page,page.locator('#panel-lower [data-category=凉鞋]'))
  for field in ['props','feedback']:
   assert page.locator(f'[data-field={field}]').is_hidden()
  page.wait_for_timeout(300)
  check_shelves(page)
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
 check_actions(b)
 # Populate both lower shelves beyond one page: independent row scrollers,
 # shared next control, stable actual selection and search by full name.
 with session_scope() as s:
  u=s.query(User).filter_by(username='ink_rollout').one()
  for kind in ('牛仔裤','运动鞋'):
   cat=s.query(GarmentCategory).filter_by(name=kind).one()
   for i in range(20):s.add(WardrobeItem(user_id=u.id,category_id=cat.id,nickname=f'{kind} 扩展 {i:02d}',active=True))
 for width in [1487,390]:
  check_paging(b,width)
 b.close()
