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
 import base64,time,json
 c=context(1487,1058);page=visit(c);cards=page.locator('#panel-hanging .comic-wardrobe-card')
 d=artifact/'motion-frames';d.mkdir(exist_ok=True);frames=[];session=c.new_cdp_session(page)
 def on_frame(event):
  name=f'{len(frames):04d}.jpg';(d/name).write_bytes(base64.b64decode(event['data']))
  frames.append({'name':name,'timestamp':event['metadata'].get('timestamp',time.time())})
  session.send('Page.screencastFrameAck',{'sessionId':event['sessionId']})
 session.on('Page.screencastFrame',on_frame)
 session.send('Page.startScreencast',{'format':'jpeg','quality':90,'maxWidth':1280,'maxHeight':960,'everyNthFrame':1})
 page.wait_for_timeout(750)
 for i in [1,2,0]:
  cards.nth(i).locator('.pick').hover();page.wait_for_timeout(650)
  page.mouse.move(1450,40);page.wait_for_timeout(500)
 page.wait_for_timeout(650);session.send('Page.stopScreencast')
 (d/'frames.json').write_text(json.dumps(frames))
 print('ACTUAL CDP FRAMES',len(frames), 'duration',frames[-1]['timestamp']-frames[0]['timestamp'])
 assert len(frames)>15
 c.close();b.close()
