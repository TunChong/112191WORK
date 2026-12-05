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
  s,n=re.subn(r'(?i)<body(?:\s[^>]*)?>',lambda m:m.group(0)+'<div style="background:#fff3cd;color:#713f12;padding:5px 10px;font:600 12px system-ui;text-align:center" class="mwg-preview-label">BẢN R5 · Máy chủ riêng, dữ liệu mới · Chưa nghiệm thu toàn bộ</div>',s,count=1);assert n==1,f
 if f.name=='kiem-ke.html':
  s=s.replace('Dữ liệu kiểm kê lưu cục bộ trên trình duyệt này, không đồng bộ giữa thiết bị.','Dữ liệu kiểm kê đồng bộ trên máy chủ riêng theo mã kho.')
  s=s.replace("href='https://mwg-insight-dashboard.vercel.app/'","href='/'")
  s=s.replace("else ok=addRows([r]);clearEntry();","else ok=addRows([r]);if(!ok){render();notify('CHƯA LƯU. Sao chép dữ liệu nhập trước khi tải lại kho.',true);return}clearEntry();")
  s=s.replace("const ok=addRows(newRows);$('paste').value='';","const ok=addRows(newRows);if(!ok){render();notify('CHƯA LƯU. Sao chép dữ liệu trước khi tải lại kho.',true);return}$('paste').value='';")
  s=s.replace("rowsNow().splice(Number(b.dataset.del),1);save();clearEntry();render()","rowsNow().splice(Number(b.dataset.del),1);const ok=save();clearEntry();render();if(!ok)notify('CHƯA XÓA: kiểm tra trạng thái kho.',true)")
  s=s.replace("rowsNow().splice(0);save();clearEntry();render();notify('Đã xóa dữ liệu mục này.')","rowsNow().splice(0);const ok=save();clearEntry();render();notify(ok?'Đã xóa dữ liệu mục này.':'CHƯA XÓA: kiểm tra trạng thái kho.',!ok)")
 f.write_text(s)
print('Verified source entries:',count,'; prepared files:',sum(1 for f in site.rglob('*') if f.is_file()))
