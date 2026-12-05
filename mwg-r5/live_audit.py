import json, urllib.parse as u, urllib.request as req, urllib.error, time, pathlib as p
from playwright.sync_api import sync_playwright
NEW='https://one12191.onrender.com'; OLD='https://mwg-insight-dashboard.vercel.app'
audit=json.loads(p.Path('mwg-r5/audit-results.json').read_text())
routes=['/']+['/'+x['path'] for x in audit['pages'] if x['path']!='index.html']+['/'+x['path'].split('/')[0] for x in audit['pages'] if x['path'].endswith('/index.html')]
def http(url,headers=None):
 try:
  with req.urlopen(req.Request(url,headers=headers or {}),timeout=25) as r:
   return {'status':r.status,'type':r.headers.get_content_type(),'auth':bool(r.headers.get('WWW-Authenticate'))}
 except urllib.error.HTTPError as e:return {'status':e.code,'auth':bool(e.headers.get('WWW-Authenticate'))}
 except Exception as e:return {'error':type(e).__name__}
health=http(NEW+'/healthz')
with req.urlopen(NEW+'/healthz',timeout=20) as r:
 version=json.load(r)
assert version.get('version')=='R5.2',version
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(max_workers=4) as pool: 
 result=list(pool.map(lambda path:{'path':path,'new':http(NEW+path),'old':http(OLD+path)},routes))
allowed={'one12191.onrender.com','mwg-insight-dashboard.vercel.app','cdnjs.cloudflare.com','cdn.jsdelivr.net','unpkg.com','www.jsdelivr.com','fonts.googleapis.com','fonts.gstatic.com','tessdata.projectnaptha.com'}
pages=[];tests=[]
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
 def context():
  c=b.new_context(viewport={'width':1440,'height':900},accept_downloads=True)
  c.route('**/*',lambda r:r.continue_() if u.urlsplit(r.request.url).hostname in allowed and r.request.method in ('GET','HEAD') and not u.urlsplit(r.request.url).path.startswith('/api/warehouse/') else r.abort())
  return c
 c=context()
 for row in audit['pages']:
  path='/'+row['path']; pg=c.new_page();errors=[];failed=[];pg.on('pageerror',lambda e:errors.append(str(e)[:150]))
  pg.on('response',lambda r:failed.append({'host':u.urlsplit(r.url).hostname,'path':u.urlsplit(r.url).path[:130],'status':r.status}) if r.status>=400 and u.urlsplit(r.url).hostname in allowed else None)
  try:
   r=pg.goto(NEW+path,wait_until='domcontentloaded',timeout=25000);pg.wait_for_timeout(600)
   frames=[]
   for f in pg.frames:
    if u.urlsplit(f.url).hostname not in ('one12191.onrender.com',):continue
    data=f.evaluate("""()=>({title:document.title,buttons:[...document.querySelectorAll('button')].filter(e=>e.getClientRects().length).map(e=>({id:e.id,text:(e.innerText||e.getAttribute('aria-label')||'').trim().slice(0,60)})).slice(0,35),inputs:[...document.querySelectorAll('input,select,textarea')].filter(e=>e.getClientRects().length).map(e=>({id:e.id,type:e.type||e.tagName})).slice(0,25),tabs:[...document.querySelectorAll('[role=tab]')].map(e=>(e.innerText||'').slice(0,50)).slice(0,25)})""")
    frames.append({'path':u.urlsplit(f.url).path,**data})
   pages.append({'path':path,'status':r.status,'frames':frames,'errors':errors,'failed':failed})
  except Exception as e:pages.append({'path':path,'error':str(e)[:180]})
  pg.close()
 pg=c.new_page();pg.goto(NEW+'/kiem-ke.html',wait_until='domcontentloaded');pg.locator('#code').fill('00987');pg.locator('#value').fill('000987654321000');pg.locator('#addBtn').click();assert '000987654321000' in pg.locator('body').inner_text();pg.reload(wait_until='domcontentloaded');assert '000987654321000' in pg.locator('body').inner_text();tests.append('Public guest can enter and reload synthetic inventory')
 pg.goto(NEW+'/audio.html',wait_until='domcontentloaded');pg.locator('#audioSamplePlay').click();pg.wait_for_function("document.querySelector('#audioSampleTime')?.textContent?.split(' / ')[0]!=='0:00'",timeout=15000);tests.append('Public audio plays')
 pg.locator('#audioSampleSeek').evaluate("el=>{el.value=500;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))}");pg.wait_for_timeout(800);assert int(pg.locator('#audioSampleTime').inner_text().split(' / ')[0].split(':')[0])*60+int(pg.locator('#audioSampleTime').inner_text().split(' / ')[0].split(':')[1])>=10;tests.append('Public audio seek works')
 b.close()
media=http(NEW+'/audio-mau-local.mp3',{'Range':'bytes=0-127'})
protected=http(NEW+'/api/warehouse/0')
report={'health':version,'routes':result,'pages':pages,'tests':tests,'media':media,'protected_read':protected}
p.Path('mwg-r5/live-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print('Live public paths:',sum(x['new'].get('status')==200 and not x['new'].get('auth') for x in result),'/',len(result))
print('Original paths HTTP 200:',sum(x['old'].get('status')==200 for x in result),'/',len(result))
print('Browser pages:',sum(x.get('status')==200 and not x.get('errors') for x in pages),'/',len(pages))
print('Tests:',json.dumps(tests));print('Range:',media,'Protected data:',protected)
assert all(x['new'].get('status')==200 and not x['new'].get('auth') for x in result)
assert media.get('status')==206 and protected.get('status')==401
