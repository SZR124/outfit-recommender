"""Exercise a dense wardrobe without touching a user's database or weather service."""
import os
import sys
import tempfile
import threading
from pathlib import Path
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
output = Path(os.environ.get('QA_ARTIFACT_DIR', tempfile.mkdtemp()))
output.mkdir(exist_ok=True, parents=True)
os.environ.update(APP_ENV='development', DATABASE_URL='sqlite:///' + tempfile.mkdtemp() + '/scale.sqlite')
from app import create_app
from app.db import session_scope
from app.models import WardrobeItem, GarmentCategory, User

app = create_app()
app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, SESSION_COOKIE_SECURE=False)
with app.test_client() as c:
    assert c.post('/auth/register',data=dict(username='journal_test',password='testonly123',password2='testonly123')).status_code == 302
    cookie = c.get_cookie('session').value
    assert c.post('/wardrobe/apply-template/full').status_code == 302
    c.get('/wardrobe/')
with session_scope() as db:
    uid = db.query(User).filter_by(username='journal_test').one().id
    coat = db.query(GarmentCategory).filter_by(name='风衣').one()
    for i in range(100):
        db.add(WardrobeItem(user_id=uid,category_id=coat.id,nickname=f'远行{i:03}',active=i%2==0))
server = make_server('127.0.0.1',0,app)
threading.Thread(target=server.serve_forever,daemon=True).start()
url = f'http://127.0.0.1:{server.server_port}'
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('CHROMIUM_EXECUTABLE'))
    for width in [1672,1050,820,390,320]:
        ctx = browser.new_context(viewport=dict(width=width,height=941),reduced_motion='reduce')
        ctx.add_cookies([dict(name='session',value=cookie,url=url)])
        page=ctx.new_page()
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('console',lambda m:errors.append(m.text) if m.type=='error' else None)
        page.set_default_timeout(6000)
        page.goto(url+'/wardrobe/',wait_until='networkidle')
        page.reload(wait_until='networkidle')
        page.click('#tab-outer')
        page.wait_for_selector('#panel-outer .pick')
        assert page.text_content('#tab-outer .n')=='107'
        first=page.locator('#panel-outer .pick').first
        span=first.bounding_box()['width']
        first.press('End')
        page.wait_for_function('document.querySelector("#panel-outer .list").scrollLeft > 0')
        assert page.locator('#panel-outer .pick').last.get_attribute('aria-pressed')=='true'
        page.fill('#findItem','远行')
        page.select_option('#filterItems','no')
        assert page.text_content('#tab-outer .n')=='50'
        assert abs(page.locator('#panel-outer .pick:visible').first.bounding_box()['width']-span)<1
        page.click('#overview')
        assert page.locator('#panel-outer .list').evaluate('e=>e.scrollHeight>e.clientHeight')
        if width in (1672,390):
            page.screenshot(path=str(output/f'overview-{width}.png'),full_page=True)
        page.fill('#findItem','远行099')
        assert page.text_content('#pieceInfo h3')=='远行099'
        page.click('#overview')
        page.fill('#findItem','不存在')
        assert page.text_content('#pieceInfo h3')=='没有匹配衣物'
        assert not page.locator('#pieceActions button').count()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        assert not errors,errors
        print(width,'PASS 126 items, keyboard, filters, overview, empty result')
        ctx.close()
    browser.close()
