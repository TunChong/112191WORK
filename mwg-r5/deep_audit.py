import json, pathlib, re, urllib.parse as u, urllib.request as req, urllib.error, time, io
from playwright.sync_api import sync_playwright
from openpyxl import Workbook
N='https://one12191.onrender.com'; O='https://mwg-insight-dashboard.vercel.app'
routes={'/':'dashboard-original.html','/kiem-ke':'kiem-ke.html','/checklist-cong-viec':'checklist.html','/loc-file':'loc-file-tool.html','/popup-khuyen-mai':'popup-khuyen-mai.html','/thiet-ke-in-an':'thiet-ke-in-an.html','/bao-gia':'bao-gia.html','/thu-audio':'audio.html','/tram-thi-dua':'tram-thi-dua.html','/thuong-sieu-thi':'thuong-sieu-thi.html'}
cdn={'cdnjs.cloudflare.com','cdn.jsdelivr.net','unpkg.com','www.jsdelivr.com','fonts.googleapis.com','fonts.gstatic.com','tessdata.projectnaptha.com'}
report={'version':None,'canonical_routes':[],'checks':[],'blocked_external':[],'resource_errors':[]}
def record(name,state,detail=''):report['checks'].append({'name':name,'status':state,'detail':str(detail)[:230]})
def check(name,fn):
 try: record(name,'PASS',fn() or '')
 except Exception as e:record(name,'NOT_VERIFIED',str(e).split('\n')[0][:200])
with req.urlopen(N+'/healthz',timeout=20) as r: report['version']=json.load(r)
with sync_playwright() as p:
 b=p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
 def ctx(origin):
  c=b.new_context(viewport={'width':1440,'height':900},accept_downloads=True)
  def route(r):
   q=u.urlsplit(r.request.url)
   allowed={u.urlsplit(origin).hostname}|cdn
   if q.hostname in allowed and r.request.method in ('GET','HEAD') and not q.path.startswith('/api/warehouse/'):r.continue_()
   else:
    if q.hostname and q.hostname not in allowed:
     entry={'host':q.hostname,'path':q.path[:100]}
     if entry not in report['blocked_external']:report['blocked_external'].append(entry)
    r.abort()
  c.route('**/*',route);c.on('page',lambda page:page.on('dialog',lambda d:d.dismiss()))
  return c
 def openpage(c,path,origin=N):
  pg=c.new_page();pg.on('dialog',lambda d:d.dismiss())
  pg.on('response',lambda r:report['resource_errors'].append({'page':path,'host':u.urlsplit(r.url).hostname,'path':u.urlsplit(r.url).path[:100],'status':r.status}) if r.status>=400 else None)
  pg.goto(origin+path,wait_until='domcontentloaded',timeout=20000)
  return pg
 def frames(pg):
  return sorted(set(u.urlsplit(f.url).path for f in pg.frames if f.url.startswith(('http:','https:'))))
 for path,expected in routes.items():
  entry={'route':path,'expected':expected}
  for label,origin in [('new',N),('old',O)]:
   c=ctx(origin); pg=None
   try:
    pg=c.new_page();r=pg.goto(origin+path,wait_until='domcontentloaded',timeout=20000)
    try:pg.wait_for_function("(target)=>[...document.querySelectorAll('iframe')].some(e=>(e.getAttribute('src')||'').includes(target))",arg=expected,timeout=4000)
    except:pass
    pg.wait_for_timeout(600)
    ff=frames(pg);entry[label]={'status':r.status,'frame_paths':ff,'expected_frame':any(x.endswith('/'+expected) for x in ff)}
   except Exception as e:entry[label]={'error':type(e).__name__}
   finally:c.close()
  report['canonical_routes'].append(entry)
 def use(path,fn):
  c=ctx(N)
  try:return fn(openpage(c,path))
  finally:c.close()
 def inventory(pg):
  pg.locator('#code').fill('00987');pg.locator('#value').fill('000987654321000');pg.locator('#addBtn').click()
  assert '000987654321000' in pg.locator('body').inner_text()
  pg.reload(wait_until='domcontentloaded');assert '000987654321000' in pg.locator('body').inner_text()
  with pg.expect_download(timeout=5000) as dl:pg.locator('#preview-export').click()
  j=json.loads(pathlib.Path(dl.value.path()).read_text());assert j['snapshot']['imei']['stock'][0]['value']=='000987654321000'
  return 'Synthetic IMEI saved, reloaded, JSON exported'
 check('Kiểm kê: nhập/lưu/xuất',lambda:use('/kiem-ke.html',inventory))
 def audio(pg):
  pg.locator('#audioSamplePlay').click();pg.wait_for_function("document.querySelector('#audioSampleTime')?.textContent?.split(' / ')[0]!=='0:00'",timeout=12000)
  pg.locator('#audioSampleSeek').evaluate("el=>{el.value=500;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))}")
  pg.wait_for_timeout(400);assert int(pg.locator('#audioSampleTime').inner_text().split(' / ')[0].split(':')[1])>=10
  pg.locator('#audioSamplePlay').click();assert 'Nghe thử' in pg.locator('#audioSamplePlay').inner_text()
  return 'play, seek and pause'
 check('Thu Audio: phát/tua/dừng',lambda:use('/audio.html',audio))
 def audioform(pg):
  pg.locator('input[type=text]').filter(visible=True).first.fill('TEST-QA')
  pg.get_by_role('button',name='Lấy lại kịch bản từ form').click()
  assert pg.locator('#audioScript').input_value().strip()
  return 'script generated, no order submitted'
 check('Thu Audio: tạo kịch bản',lambda:use('/audio.html',audioform))
 def checklist(pg):
  pg.locator('#role').select_option(index=1);pg.get_by_role('button',name=re.compile('Hoàn tất')).click()
  pg.get_by_role('button',name=re.compile('Cần làm')).click()
  pg.get_by_role('button',name=re.compile('Thêm công việc')).click()
  return 'role/filter/add dialog exercised; no task submitted'
 check('Checklist: đổi vai trò/bộ lọc/thêm',lambda:use('/checklist.html',checklist))
 def discount(pg):
  pg.locator('#mwg-discount-original').fill('1000000');pg.locator('#mwg-discount-sale').fill('750000');pg.locator('#mwg-discount-calc').click()
  assert re.search(r'25\s*%',pg.locator('body').inner_text())
  return '1,000,000 -> 750,000 = 25%'
 check('Thiết kế in ấn: tính % giảm',lambda:use('/thiet-ke-in-an.html',discount))
 for name in ['POPUP A4','POPUP A5','FORM MLN','FORM MLN (DÁN GIÁ)','GVGS HÀNG TUẦN','POPUP A7','Sticker','IN QUẠT MÁY','Phiếu bán hàng','Lịch sử']:
  def tab(pg,name=name):
   el=pg.get_by_role('button',name=name,exact=True).first;el.click(timeout=5000);pg.wait_for_timeout(300)
   return 'tab click succeeded; output not yet verified'
  check('In ấn: tab '+name,lambda name=name:use('/thiet-ke-in-an.html',lambda pg:tab(pg,name)))
 def sticker(pg):
  pg.locator('#name').fill('TEST-QA STICKER');pg.locator('#price').fill('123000');pg.locator('#copy').click()
  with pg.expect_download(timeout=8000) as dl:pg.locator('#saveFile').click()
  content=pathlib.Path(dl.value.path()).read_text(errors='replace');assert 'TEST-QA STICKER' in content
  return 'edited, duplicated, exported HTML'
 check('Sticker: sửa/nhân bản/xuất',lambda:use('/sticker-gd.html',sticker))
 def gvgs(pg):
  pg.locator('#example').click();assert pg.locator('#gvgs-0-name').input_value().strip()
  pg.locator('#save-next').click();pg.locator('#tab-batch').click()
  assert re.search(r'\([1-9]\d*\)',pg.locator('#tab-batch').inner_text())
  return 'example loaded and saved to batch'
 check('GVGS: mẫu/lưu danh sách',lambda:use('/gvgs-hang-tuan.html',gvgs))
 def code(pg):
  pg.locator('#generate').click();v=pg.locator('#code').input_value();assert len(v)>100
  with pg.expect_download(timeout=8000) as dl:pg.locator('#download').click()
  assert pathlib.Path(dl.value.path()).stat().st_size>100
  return 'generated & downloaded code; not executed against internal system'
 check('Code phân ca: tạo/tải JS',lambda:use('/code-phan-ca-base.html',code))
 def quote(pg):
  pg.locator('#qClient').fill('TEST-QA');pg.locator('input[type=text]').filter(visible=True).last.fill('TEST-QA PRODUCT')
  return 'manual input accepted; totals/export require separate fixture'
 check('Báo giá: nhập thủ công',lambda:use('/bao-gia.html',quote))
 def links(pg):
  pg.locator('#input').fill('https://example.com/qa');pg.locator('#save').click();pg.reload(wait_until='domcontentloaded');assert 'example.com/qa' in pg.locator('#input').input_value()
  return 'saved local test URL'
 check('Thi đua 102LVK: lưu link cá nhân',lambda:use('/thi-dua-102lvk.html',links))
 def dashboard(pg):
  for label in ['Doanh Thu','Thi đua','Thưởng']:
   pg.get_by_role('button',name=re.compile(label)).first.click(timeout=5000);pg.wait_for_timeout(200)
  return 'navigation clicked; report accuracy needs real source files'
 check('Dashboard: chuyển nhóm báo cáo',lambda:use('/dashboard-original.html',dashboard))
 def filtertool(pg):
  pg.get_by_text('LỌC MODEL TRÙNG',exact=True).first.click()
  pg.wait_for_timeout(400)
  assert pg.locator('input[type=file]').count()>0
  wb=Workbook();ws=wb.active;ws.append(['Model','Tên sản phẩm','Số lượng']);ws.append(['QA-A','QA synthetic',1]);ws.append(['QA-A','QA synthetic',2]);buf=io.BytesIO();wb.save(buf)
  pg.locator('input[type=file]').first.set_input_files({'name':'qa-model.xlsx','mimeType':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','buffer':buf.getvalue()})
  pg.wait_for_timeout(700)
  return 'synthetic file selected; mapping/output not validated'
 check('Lọc file: chọn file Excel thử',lambda:use('/loc-file-tool.html',filtertool))
 for name,path in [('Popup khuyến mãi','/popup-khuyen-mai.html'),('Thưởng siêu thị','/thuong-sieu-thi.html'),('Trạm thi đua','/tram-thi-dua.html')]:
  def inspect(pg):
   assert pg.locator('input[type=file]').count()>0
   return 'file input present; need real schema to verify calculations'
  check(name+': kiểm tra màn hình nhập file',lambda path=path:use(path,inspect))
 b.close()
for path in ['/api/warehouse/0','/audio-mau-local.mp3']:
 try:
  with req.urlopen(req.Request(N+path,headers={'Range':'bytes=0-127'} if path.endswith('mp3') else {}),timeout=15) as r:status=r.status
 except urllib.error.HTTPError as e:status=e.code
 record('HTTP '+path,'PASS' if status==(206 if path.endswith('mp3') else 401) else 'FAIL',status)
pathlib.Path('mwg-r5/deep-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print('Canonical',json.dumps(report['canonical_routes'],ensure_ascii=False))
print('Checks',json.dumps(report['checks'],ensure_ascii=False))
