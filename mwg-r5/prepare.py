import pathlib as p, shutil, json, re, hashlib, sys
root=p.Path(sys.argv[1]); printdir=p.Path(sys.argv[2]); site=p.Path('site')
assert not site.exists(), 'Refuse overwriting site'
raw=(root/'manifest.json').read_bytes()
assert hashlib.sha256(raw).hexdigest()=='7fe211b66284b1824e507a4a2fd3f39183e9c42bdb3b9bb74637cd763f3a2aad'
manifest=json.loads(raw); count=0
for row in manifest:
 if row.get('saved'):
  f=root/row['path']; assert f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest()==row['sha256'];count+=1
assert count==38
shutil.copytree(root/'mwg-insight-dashboard.vercel.app',site)
b=(printdir/'thiet-ke-in-an.html').read_bytes(); assert hashlib.sha256(b).hexdigest()=='37ba27e8dbb32f019597f0ea65ed1be7cd37d595a1010851b67ecd17927bf21f';(site/'thiet-ke-in-an.html').write_bytes(b)
shutil.copyfile('warehouse.js',site/'mwg-warehouse-sync.js')
CSP="connect-src 'self' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net https://unpkg.com https://tessdata.projectnaptha.com https://www.jsdelivr.com https://fonts.googleapis.com https://fonts.gstatic.com; form-action 'self'; frame-src 'self' blob: data:; object-src 'none'"
for f in site.rglob('*.html'):
 s=f.read_text(); s,n=re.subn(r'(?i)<head(?:\s[^>]*)?>',lambda m:m.group(0)+'<meta http-equiv="Content-Security-Policy" content="'+CSP+'">'+('<base href="/">' if f.parent!=site else ''),s,count=1);assert n==1,f
 if f.name=='index.html' and f.parent.name!='gvgs-hang-tuan':
  s,n=re.subn(r'(?i)<body(?:\s[^>]*)?>',lambda m:m.group(0)+'<div style="background:#fff3cd;color:#713f12;padding:5px 10px;font:600 12px system-ui;text-align:center" class="mwg-preview-label">MWG INSIGHT · Máy chủ riêng · Dữ liệu mới</div>',s,count=1);assert n==1,f
 if f.name=='kiem-ke.html':
  s=s.replace('Dữ liệu kiểm kê lưu cục bộ trên trình duyệt này, không đồng bộ giữa thiết bị.','Dữ liệu kiểm kê đồng bộ trên máy chủ riêng theo mã kho.')
  s=s.replace("href='https://mwg-insight-dashboard.vercel.app/'","href='/'")
  s=s.replace("else ok=addRows([r]);clearEntry();","else ok=addRows([r]);if(!ok){render();notify('CHƯA LƯU. Sao chép dữ liệu nhập trước khi tải lại kho.',true);return}clearEntry();")
  s=s.replace("const ok=addRows(newRows);$('paste').value='';","const ok=addRows(newRows);if(!ok){render();notify('CHƯA LƯU. Sao chép dữ liệu trước khi tải lại kho.',true);return}$('paste').value='';")
  s=s.replace("rowsNow().splice(Number(b.dataset.del),1);save();clearEntry();render()","rowsNow().splice(Number(b.dataset.del),1);const ok=save();clearEntry();render();if(!ok)notify('CHƯA XÓA: kiểm tra trạng thái kho.',true)")
  s=s.replace("rowsNow().splice(0);save();clearEntry();render();notify('Đã xóa dữ liệu mục này.')","rowsNow().splice(0);const ok=save();clearEntry();render();notify(ok?'Đã xóa dữ liệu mục này.':'CHƯA XÓA: kiểm tra trạng thái kho.',!ok)")
 f.write_text(s)
# Recover only the specific same-origin resources referenced by the original public Audio tool.
import urllib.request as u, urllib.parse as up, subprocess
class SameOrigin(u.HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  if up.urlsplit(newurl).netloc!='mwg-insight-dashboard.vercel.app':raise ValueError('Unexpected redirect')
  return super().redirect_request(req,fp,code,msg,headers,newurl)
opener=u.build_opener(SameOrigin())
assets={}
for name,limit in [('audio-mau-local.mp3',12_000_000),('line-qr-tunchongdei.png',1_000_000),('vietqr-payment.png',1_000_000)]:
 try:
  url='https://mwg-insight-dashboard.vercel.app/'+name
  with opener.open(u.Request(url,headers={'User-Agent':'MWG authorized public asset recovery/1.0'}),timeout=20) as r:
   data=r.read(limit+1)
   assert r.status==200 and 0<len(data)<=limit
   ct=r.headers.get_content_type()
  f=site/name
  if name.endswith('.mp3'):
   assert ct in ('audio/mpeg','audio/mp3','application/octet-stream') and (data.startswith(b'ID3') or data[0]==255 and data[1]&224==224)
   f.write_bytes(data)
   dur=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(f)],text=True).strip())
   assert 1<dur<600
   assets[name]={'available':True,'bytes':len(data),'duration':dur,'sha256':hashlib.sha256(data).hexdigest()}
  else:
   assert data.startswith(bytes.fromhex('89504e470d0a1a0a')) and data.endswith(bytes.fromhex('49454e44ae426082'))
   f.write_bytes(data);assets[name]={'available':True,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
 except Exception as e:
  f=site/name
  if f.exists():f.unlink()
  assets[name]={'available':False,'reason':type(e).__name__}
f=site/'audio.html';s=f.read_text()
s=s.replace("new Audio('./audio-mau-local.mp3?v=1')","new Audio('/audio-mau-local.mp3?v=2')")
s=s.replace("if(audio.ended)audio.currentTime=0;","if(audio.error)audio.load();if(audio.ended)audio.currentTime=0;")
s=s.replace("sampleError='Chưa phát được Audio: '+(err?.message||err);","sampleError='Chưa tải được Audio mẫu. Vui lòng thử lại.';audio.pause();")
s=s.replace("throw new Error(sampleError);","return;")
if not assets['audio-mau-local.mp3']['available']:
 s=s.replace("const audio=ensureSampleAudio();","sampleError='Chưa có tệp Audio mẫu gốc. Vui lòng nghe tại website gốc.';updateSampleUI();return;\n const audio=ensureSampleAudio();",1)
 s=s.replace("🎙 Audio Mẫu Nghe Thử","🎙 Audio Mẫu Nghe Thử · <a href=\"https://mwg-insight-dashboard.vercel.app/thu-audio\" target=\"_blank\" rel=\"noopener noreferrer\">Mở bản gốc</a>")
if not assets['line-qr-tunchongdei.png']['available']:
 s=s.replace('<img src="./line-qr-tunchongdei.png" alt="Mã QR kết bạn LINE với tunchongdei" loading="eager">','<span>Mở LINE · tunchongdei</span>')
if not assets['vietqr-payment.png']['available']:
 s=s.replace('<a href="./vietqr-payment.png" target="_blank" rel="noopener">mã VietQR thanh toán</a>','<span>mã VietQR do Admin xác nhận (chưa có tệp gốc)</span>')
f.write_text(s)
p.Path('asset-results.json').write_text(json.dumps(assets,ensure_ascii=False,indent=2))
print('Asset results:',json.dumps({k:v['available'] for k,v in assets.items()}))
print('Verified source entries:',count,'; prepared files:',sum(1 for f in site.rglob('*') if f.is_file()))
