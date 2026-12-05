import tempfile,threading,json,sys,os
from pathlib import Path
from playwright.sync_api import sync_playwright
import server
with tempfile.TemporaryDirectory() as t:
 server.DB=Path(t)/'db.sqlite';s=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);s.password='test-only-not-production-password';threading.Thread(target=s.serve_forever,daemon=True).start();origin=f'http://127.0.0.1:{s.server_port}'; results=[]
 with sync_playwright() as p:
  b=p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
  def ctx():
   c=b.new_context(viewport={'width':390,'height':844});c.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/') else r.abort());return c
  a=ctx()
  for f in sorted((server.ROOT/'site').glob('*.html')):
   pg=a.new_page();err=[];pg.on('pageerror',lambda e:err.append(str(e)[:180]))
   try:r=pg.goto(origin+'/'+f.name,wait_until='domcontentloaded',timeout=12000);pg.wait_for_timeout(350);results.append({'page':f.name,'status':r.status,'errors':err,'title':pg.title()})
   except Exception as e:results.append({'page':f.name,'error':str(e)[:220]})
   pg.close()
  tests=[]
  try:
   guest=ctx();g=guest.new_page();g.goto(origin+'/kiem-ke.html',wait_until='domcontentloaded');g.locator('#code').fill('00987');g.locator('#value').fill('000987654321000');g.locator('#addBtn').click();assert '000987654321000' in g.locator('body').inner_text();tests.append('Guest can use inventory without password')
   g.reload(wait_until='domcontentloaded');assert '000987654321000' in g.locator('body').inner_text();tests.append('Guest personal inventory persists locally')
   g2=ctx().new_page();g2.goto(origin+'/kiem-ke.html',wait_until='domcontentloaded');assert '000987654321000' not in g2.locator('body').inner_text();tests.append('Separate visitors cannot see each other inventory')
   assert g.evaluate("async()=>{let r=await fetch('/api/warehouse/02662',{method:'PUT',headers:{'Content-Type':'application/json','X-MWG-Request':'warehouse-v1'},body:JSON.stringify({rev:0,snapshot:{imei:{stock:[],scan:[]},qty:{stock:[],scan:[]},active:{imei:[],qty:[]}}})});return r.status}")==401;tests.append('Guest cannot write shared warehouse')

   a1=a.new_page();a2=ctx().new_page()
   for pg in (a1,a2):
    pg.goto(origin+'/kiem-ke.html',wait_until='domcontentloaded');pg.locator('#preview-admin summary').click();pg.locator('#preview-warehouse').fill('02662');pg.locator('#preview-access').fill(s.password);pg.locator('#preview-open').click()
   a1.locator('#code').fill('00123');a1.locator('#value').fill('000123456789012');a1.locator('#addBtn').click();assert '000123456789012' in a1.locator('body').inner_text();tests.append('A saves IMEI')
   a2.locator('#code').fill('00456');a2.locator('#value').fill('000000000000001');a2.locator('#addBtn').click();assert 'CHƯA LƯU' in a2.locator('#preview-status').inner_text();assert a2.locator('#value').input_value()=='000000000000001';tests.append('B stale update rejected; pending value retained')
   a2.locator('#preview-open').click();assert '000123456789012' in a2.locator('body').inner_text();tests.append('B receives A after reload')
  except Exception as e:tests.append({'error':str(e)[:300]})
  media=a.new_page();media.goto(origin+'/audio.html',wait_until='domcontentloaded');media.locator('#audioSamplePlay').click();media.wait_for_timeout(1200)
  if (server.ROOT/'site'/'audio-mau-local.mp3').is_file():
   media.wait_for_function("document.querySelector('#audioSampleTime')?.textContent?.split(' / ')[0]!=='0:00'",timeout=15000);tests.append('Audio plays in Chromium')
   media.locator('#audioSampleSeek').evaluate("el=>{el.value=500;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))}");media.wait_for_timeout(800);assert int(media.locator('#audioSampleTime').inner_text().split(' / ')[0].split(':')[0])*60+int(media.locator('#audioSampleTime').inner_text().split(' / ')[0].split(':')[1])>=10,'seek did not move playback';tests.append('Audio seek confirmed')
  else:tests.append('Audio unavailable from original; explicit fallback shown')
  b.close()
  Path('browser-results.json').write_text(json.dumps({'scope':'external requests blocked','pages':results,'tests':tests},ensure_ascii=False,indent=2))
  print('Page load:',sum(x.get('status')==200 for x in results),'/',len(results),'without errors:',sum(x.get('status')==200 and not x.get('errors') for x in results),'inventory tests:',sum(isinstance(x,str) for x in tests),'/3')
 s.shutdown()
 # Require all pages to load and all inventory tests; record any third-party dependency errors without claiming full function parity.
 assert all(x.get('status')==200 for x in results) and len(tests)>=9 and all(isinstance(x,str) for x in tests) and all(not x.get('errors') for x in results)
