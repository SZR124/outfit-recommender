"""Real SQL query-count regression for full 26-category wardrobe."""
import os,tempfile,time,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'db.sqlite')
os.environ['APP_ENV']='development'
from sqlalchemy import event
from app import create_app
from app.db import engine,session_scope
from app.models import User
from app.services.pipeline import build_recommendation
from app.services.weather import Weather
from app.services.calibrator import accessory_threshold
app=create_app()
app.config.update(TESTING=True,WTF_CSRF_ENABLED=False)
with app.test_client() as c:
 assert c.post('/auth/register',data={'username':'backend_test','password':'safe-test123','password2':'safe-test123'}).status_code==302
 assert c.post('/wardrobe/apply-template/full',data={}).status_code==302
queries=[]
def record(conn,cursor,statement,params,context,many):
 if statement.lstrip().upper().startswith('SELECT'):queries.append(statement)
with session_scope() as s:
 u=s.query(User).filter_by(username='backend_test').one()
 w=Weather(ta=12,apparent_ta=11,rh=60,wind_speed=2,precip_prob=0,precip=0,weather_code=0,city_name='测试')
 event.listen(engine,'before_cursor_execute',record)
 begin=time.perf_counter()
 try: res=build_recommendation(s,u,w,activity='walking',persist=False)
 finally: event.remove(engine,'before_cursor_execute',record)
 elapsed=(time.perf_counter()-begin)*1000
 assert res.ok and res.candidates
 out={'selects':len(queries),'category_selects':sum('garment_category' in q.lower() for q in queries),'param_selects':sum('user_param' in q.lower() for q in queries),'elapsed_ms':round(elapsed,2),'candidate_keys':[c['key'] for c in res.candidates],'target_clo':res.target_user}
 print(json.dumps(out,ensure_ascii=False),flush=True)
 if '--measure' not in __import__('sys').argv:
  assert out['category_selects']<=1,out
  assert out['param_selects']<=2,out
