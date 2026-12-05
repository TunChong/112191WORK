"""Independent MWG server. Python 3.10+, standard library only."""
import base64, hmac, hashlib, html, http.client, ipaddress, json, os, re, secrets, socket, sqlite3, ssl, threading, time
from collections import deque
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from html.parser import HTMLParser
from pathlib import Path
from contextlib import contextmanager
from urllib.parse import urlsplit, urljoin, parse_qs
ROOT=Path(__file__).resolve().parent
DATABASE_URL=os.environ.get("DATABASE_URL", "").strip()
DB=Path(os.environ.get('MWG_DB',str(ROOT/'private'/'warehouse.sqlite3')))
PRODUCT={'dienmayxanh.com','www.dienmayxanh.com','thegioididong.com','www.thegioididong.com'}
IMAGE=PRODUCT|{'cdn.tgdd.vn','cdn.tgdd.com.vn','cdn.dienmayxanh.com','cdn.thegioididong.com'}
MAX_BODY=8_000_000
QUOTE_LOCK=threading.Lock()
QUOTE_SLOTS=threading.BoundedSemaphore(3)
QUOTE_TIMES=deque()
AUTH_LOCK=threading.Lock()
AUTH_FAILURES={}

def auth_limited(ip,failed=False,success=False):
    with AUTH_LOCK:
        now=time.monotonic()
        for k in list(AUTH_FAILURES):
            if now-AUTH_FAILURES[k][1]>300:del AUTH_FAILURES[k]
        n,t=AUTH_FAILURES.get(ip,(0,now))
        if success:AUTH_FAILURES.pop(ip,None);return False
        if failed:
            if len(AUTH_FAILURES)<4096 or ip in AUTH_FAILURES:AUTH_FAILURES[ip]=(n+1,now)
        return n>=15


def quote_allow():
    with QUOTE_LOCK:
        now=time.monotonic()
        while QUOTE_TIMES and now-QUOTE_TIMES[0]>=60:QUOTE_TIMES.popleft()
        if len(QUOTE_TIMES)>=45:return False
        QUOTE_TIMES.append(now);return True
CSP="connect-src 'self' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net https://unpkg.com https://tessdata.projectnaptha.com https://www.jsdelivr.com https://fonts.googleapis.com https://fonts.gstatic.com; form-action 'self'; frame-src 'self' blob: data:; object-src 'none'"
def _connect():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=10); c.execute('PRAGMA journal_mode=WAL');c.execute('CREATE TABLE IF NOT EXISTS warehouse(code TEXT PRIMARY KEY, rev INTEGER NOT NULL, snapshot TEXT NOT NULL)');c.execute('CREATE TABLE IF NOT EXISTS history(code TEXT, rev INTEGER, snapshot TEXT, saved_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(code,rev))');return c
@contextmanager
def db():
    c=_connect()
    try:
        with c:yield c
    finally:c.close()
def blank(): return {'imei':{'stock':[],'scan':[]},'qty':{'stock':[],'scan':[]},'active':{'imei':[],'qty':[]}}
def validate(s):
    if not isinstance(s,dict) or not {'imei','qty','active'}<=set(s) or not set(s)<={'imei','qty','active','stockNames','stockImportSummary'}: raise ValueError('Dữ liệu kho không hợp lệ')
    if 'stockNames' in s and (not isinstance(s['stockNames'],dict) or len(s['stockNames'])>10000 or any(len(k)>150 or not isinstance(v,str) or len(v)>500 for k,v in s['stockNames'].items())):raise ValueError('Danh mục tên không hợp lệ')
    if 'stockImportSummary' in s and (not isinstance(s['stockImportSummary'],str) or len(s['stockImportSummary'])>2000):raise ValueError('Tóm tắt không hợp lệ')
    for group in ('imei','qty','active'):
        keys=('imei','qty') if group=='active' else ('stock','scan')
        if not isinstance(s[group],dict) or set(s[group])!=set(keys): raise ValueError('Danh sách không hợp lệ')
        for k in keys:
            rows=s[group][k];typ=k if group=='active' else group
            if not isinstance(rows,list) or len(rows)>5000: raise ValueError('Tối đa 5.000 dòng mỗi danh sách')
            for r in rows:
                if not isinstance(r,dict) or not set(r)<= {'code','value','name'} or not isinstance(r.get('code'),str) or len(r['code'])>150: raise ValueError('Mã sản phẩm không hợp lệ')
                if 'name' in r and (not isinstance(r['name'],str) or len(r['name'])>500):raise ValueError('Tên quá dài')
                v=r.get('value')
                if typ=='imei':
                    if not isinstance(v,str) or not v or len(v)>100 or v=='118': raise ValueError('IMEI không hợp lệ')
                elif type(v)!=int or not 0<=v<=1_000_000_000: raise ValueError('Số lượng không hợp lệ')
    return s
def pg_connection():
    import psycopg
    # Hosted data must be encrypted in transit. Require a dedicated database.
    return psycopg.connect(DATABASE_URL, sslmode='require', connect_timeout=10)

def pg_init():
    if os.environ.get('MWG_MANAGED_PROXY')=='1':
        with pg_connection() as c:
            c.execute('SELECT code,rev,snapshot FROM mwg_warehouse LIMIT 0')
            c.execute('SELECT code,rev,snapshot FROM mwg_history LIMIT 0')
        return
    with pg_connection() as c:
        with c.cursor() as cur:
            cur.execute("CREATE TABLE IF NOT EXISTS mwg_warehouse (code TEXT PRIMARY KEY, rev BIGINT NOT NULL, snapshot TEXT NOT NULL)")
            cur.execute("CREATE TABLE IF NOT EXISTS mwg_history (code TEXT NOT NULL, rev BIGINT NOT NULL, snapshot TEXT NOT NULL, saved_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(code,rev))")

def pg_read(code):
    with pg_connection() as c:
        with c.cursor() as cur:
            cur.execute('SELECT rev,snapshot FROM mwg_warehouse WHERE code=%s',(code,))
            r=cur.fetchone()
    return {'rev':r[0],'snapshot':json.loads(r[1])} if r else {'rev':0,'snapshot':blank()}

def pg_write(code,rev,snapshot,raw):
    with pg_connection() as c:
        with c.cursor() as cur:
            # Row lock also handles concurrent first writes: INSERT waits for the winning transaction.
            cur.execute('INSERT INTO mwg_warehouse(code,rev,snapshot) VALUES(%s,0,%s) ON CONFLICT(code) DO NOTHING',(code,json.dumps(blank())))
            cur.execute('SELECT rev,snapshot FROM mwg_warehouse WHERE code=%s FOR UPDATE',(code,))
            actual,previous=cur.fetchone()
            if actual!=rev:return None
            if actual>0:
                cur.execute('INSERT INTO mwg_history(code,rev,snapshot) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING',(code,actual,previous))
            cur.execute('UPDATE mwg_warehouse SET rev=%s,snapshot=%s WHERE code=%s',(rev+1,raw,code))
    return {'rev':rev+1,'snapshot':snapshot}

def read(code):
    if DATABASE_URL:return pg_read(code)
    with db() as c: r=c.execute('SELECT rev,snapshot FROM warehouse WHERE code=?',(code,)).fetchone()
    return {'rev':r[0],'snapshot':json.loads(r[1])} if r else {'rev':0,'snapshot':blank()}
def write(code,rev,snapshot):
    validate(snapshot)
    if type(rev)!=int or rev<0:raise ValueError('Phiên bản không hợp lệ')
    raw=json.dumps(snapshot,ensure_ascii=False,separators=(',',':'))
    if DATABASE_URL:return pg_write(code,rev,snapshot,raw)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT rev,snapshot FROM warehouse WHERE code=?',(code,)).fetchone();actual=r[0] if r else 0
        if actual!=rev:return None
        if r:c.execute('INSERT OR IGNORE INTO history(code,rev,snapshot) VALUES(?,?,?)',(code,r[0],r[1]))
        c.execute('INSERT INTO warehouse VALUES(?,?,?) ON CONFLICT(code) DO UPDATE SET rev=excluded.rev,snapshot=excluded.snapshot',(code,rev+1,raw))
    return {'rev':rev+1,'snapshot':snapshot}
class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self,host,ip):super().__init__(host,443,timeout=10,context=ssl.create_default_context());self.ip=ip
    def connect(self):
        sock=socket.create_connection((self.ip,443),self.timeout);self.sock=self._context.wrap_socket(sock,server_hostname=self.host)
def checked(url,allowed):
    if not isinstance(url,str) or len(url)>2000 or any(ord(c)<33 for c in url):raise ValueError('Link không hợp lệ')
    p=urlsplit(url)
    if p.scheme!='https' or p.hostname not in allowed or p.username or p.password or p.port not in (None,443):raise ValueError('Chỉ hỗ trợ link HTTPS chính thức MWG/CDN cho phép')
    return p
def fetch(url,allowed,max_bytes):
    deadline=time.monotonic()+22
    for _ in range(4):
        p=checked(url,allowed)
        ips=list(dict.fromkeys(x[4][0] for x in socket.getaddrinfo(p.hostname,443,type=socket.SOCK_STREAM)))
        if not ips or any(not ipaddress.ip_address(x).is_global for x in ips):raise ValueError('Địa chỉ mạng không được phép')
        last=None;redirect=None
        for ip in sorted(ips,key=lambda x:':' in x)[:3]:
            remaining=deadline-time.monotonic()
            if remaining<=0:raise TimeoutError('Source connection deadline')
            c=PinnedHTTPS(p.hostname,ip);c.timeout=min(7,remaining)
            try:
                c.request('GET',(p.path or '/')+('?' + p.query if p.query else ''),headers={'User-Agent':'MWG-Independent-Quote/1.1','Accept':'text/html,application/xhtml+xml,image/*','Accept-Encoding':'identity','Accept-Language':'vi-VN,vi;q=0.9'})
                r=c.getresponse()
                if r.status in (301,302,303,307,308):
                    redirect=urljoin(url,r.getheader('Location',''));break
                if r.status!=200:raise ValueError('Nguồn sản phẩm trả HTTP '+str(r.status))
                ct=r.getheader('Content-Type','').split(';')[0].lower();data=r.read(max_bytes+1)
                if len(data)>max_bytes:raise ValueError('Tệp nguồn quá lớn')
                return url,ct,data
            except (OSError,http.client.HTTPException) as e:
                last=e
                # Retry connection failures only; never retry explicit denial or invalid TLS.
                if isinstance(e,ssl.SSLCertVerificationError):raise
            finally:c.close()
        if redirect is not None:url=redirect;continue
        if last:raise last
        raise OSError('No source response')
    raise ValueError('Quá nhiều chuyển hướng')
class Metadata(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.meta={};self.ld=[];self.in_ld=False;self.buff=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='meta':
            key=a.get('property') or a.get('name') or a.get('itemprop');v=a.get('content');
            if key and v:self.meta.setdefault(key.lower(),v)
        if tag=='script' and a.get('type','').lower()=='application/ld+json':self.in_ld=True;self.buff=[]
    def handle_data(self,s):
        if self.in_ld:self.buff.append(s)
    def handle_endtag(self,tag):
        if tag=='script' and self.in_ld:
            self.in_ld=False
            try:self.ld.append(json.loads(''.join(self.buff)))
            except ValueError:pass
def nodes(obj):
    if isinstance(obj,list):
        for x in obj:yield from nodes(x)
    elif isinstance(obj,dict):
        yield obj
        if '@graph' in obj:yield from nodes(obj['@graph'])
def parse_product(url,data):
    p=Metadata();p.feed(data.decode('utf-8','replace'));prod=next((n for n in nodes(p.ld) if 'Product' in ([n.get('@type')] if isinstance(n.get('@type'),str) else n.get('@type') or [])),{})
    if not prod and p.meta.get('og:type','').lower() not in ('product','og:product'):raise ValueError('Không xác nhận được đây là trang sản phẩm; nhập thủ công')
    title=prod.get('name') or p.meta.get('og:title') or p.meta.get('twitter:title')
    imgs=prod.get('image') or p.meta.get('og:image') or p.meta.get('twitter:image') or []
    if not isinstance(imgs,list):imgs=[imgs]
    images=[]
    for i in imgs:
        if isinstance(i,dict):i=i.get('url') or i.get('contentUrl')
        if isinstance(i,str):
            u=urljoin(url,i)
            try:checked(u,IMAGE)
            except ValueError:continue
            if u not in images:images.append(u)
    if not isinstance(title,str) or not title.strip() or not images:raise ValueError('Không tìm thấy tên và ảnh sản phẩm xác thực; nhập thủ công')
    return {'title':html.unescape(title).strip()[:500],'image':images[0],'images':images[:6]}
def image_type(data,ct):
    if ct=='image/jpeg' and data.startswith(b'\xff\xd8\xff'):return ct
    if ct=='image/png' and data.startswith(b'\x89PNG\r\n\x1a\n'):return ct
    if ct=='image/webp' and data[:4]==b'RIFF' and data[8:12]==b'WEBP':return ct
    if ct=='image/gif' and data[:6] in (b'GIF87a',b'GIF89a'):return ct
    raise ValueError('Định dạng ảnh không hợp lệ')
def quote_cache(kind,url):
    try:
        q=checked(url,PRODUCT if kind=='product' else IMAGE)
        key=q.hostname+q.path.rstrip('/') if kind=='product' and not q.query else url
        data=json.loads((ROOT/'site'/'quote-cache.json').read_text())
        entry=data.get(kind,{}).get(key)
        if not isinstance(entry,dict):return None
        if kind=='product':
            if not entry.get('title') or not entry.get('image'):return None
            checked(entry['image'],IMAGE)
            return dict(entry,source='verified-cache')
        v=entry.get('data_url','')
        ct,b=v.split(';base64,',1)
        raw=base64.b64decode(b,validate=True)
        if len(raw)>4_000_000 or ct!='data:'+image_type(raw,ct.removeprefix('data:')):return None
        return entry
    except (ValueError,OSError,TypeError,AttributeError,KeyError):return None
def is_db_error(e):
    if isinstance(e,sqlite3.Error):return True
    if DATABASE_URL:
        import psycopg
        return isinstance(e,psycopg.Error)
    return False

class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw):super().__init__(*a,directory=str(ROOT/'site'),**kw)
    def setup(self):
        super().setup();self.connection.settimeout(30)
    def log_message(self,fmt,*args):pass # do not log warehouse IDs or links
    def list_directory(self,path):self.send_error(404);return None
    def end_headers(self):
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','SAMEORIGIN');self.send_header('X-Robots-Tag','noindex, nofollow');self.send_header('Referrer-Policy','no-referrer');self.send_header('Content-Security-Policy',CSP);self.send_header('Cache-Control','no-store');super().end_headers()
    def json(self,obj,status=200):
        data=json.dumps(obj,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def secure(self):
        if getattr(self.server,'managed_proxy',False) and self.headers.get('X-Forwarded-Proto','').lower()!='https':
            self.send_error(403,'HTTPS required');return False
        return True
    def auth(self):
        expected='Basic '+base64.b64encode(('mwg:'+self.server.password).encode()).decode()
        supplied=self.headers.get('X-MWG-Access','')
        if hmac.compare_digest(supplied.encode(),self.server.password.encode()) or hmac.compare_digest(self.headers.get('Authorization',''),expected):return True
        if auth_limited(self.client_address[0],failed=True):self.json({'error':'Quá nhiều yêu cầu không hợp lệ.'},429);return False
        self.json({'error':'Chỉ quản trị viên được truy cập dữ liệu kho chung.'},401);return False
    def sample_media(self,head=False):
        f=ROOT/'site'/'audio-mau-local.mp3'
        if not f.is_file():return self.send_error(404)
        size=f.stat().st_size;first,last=0,size-1;status=200
        rng=self.headers.get('Range')
        if rng:
            m=re.fullmatch(r'bytes=(\d*)-(\d*)',rng)
            if not m or not any(m.groups()):
                self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.end_headers();return
            a,b=m.groups()
            if a:first=int(a);last=min(int(b),size-1) if b else size-1
            else:first=max(0,size-int(b))
            if first>last or first>=size:
                self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.end_headers();return
            status=206
        self.send_response(status);self.send_header('Content-Type','audio/mpeg');self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(last-first+1))
        if status==206:self.send_header('Content-Range',f'bytes {first}-{last}/{size}')
        self.end_headers()
        if not head:
            with f.open('rb') as src:
                src.seek(first);remaining=last-first+1
                while remaining:
                    chunk=src.read(min(65536,remaining))
                    if not chunk:break
                    self.wfile.write(chunk);remaining-=len(chunk)
    def warehouse(self,p):
        m=re.fullmatch(r'/api/warehouse/(\d{1,12})',p);return m.group(1) if m else None
    def do_HEAD(self):
        if not self.secure():return
        p=urlsplit(self.path)
        if p.path=='/audio-mau-local.mp3':return self.sample_media(head=True)
        if p.path.startswith('/api/'):return self.send_error(405)
        return super().do_HEAD()
    def do_GET(self):
        if self.path=='/healthz':return self.json({'status':'ok','version':'R5.2'})
        if not self.secure():return
        p=urlsplit(self.path);code=self.warehouse(p.path)
        try:
            if p.path=='/audio-mau-local.mp3':return self.sample_media()
            if code:
                if not self.auth():return
                return self.json(read(code))
            if p.path=='/api/quote-data':
                if not quote_allow() or not QUOTE_SLOTS.acquire(blocking=False):return self.json({'error':'Tạm thời quá nhiều yêu cầu báo giá. Thử lại sau.'},429)
                try:
                    q=parse_qs(p.query);kind=q.get('kind',[''])[0];url=q.get('url',[''])[0]
                    if kind=='product':
                        checked(url,PRODUCT)
                        try:
                            u,ct,d=fetch(url,PRODUCT,4_000_000)
                            if ct not in ('text/html','application/xhtml+xml'):raise ValueError('Nguồn không phải trang sản phẩm')
                            product=parse_product(u,d)
                            return self.json(product)
                        except (OSError,http.client.HTTPException,ValueError) as e:
                            cached=quote_cache('product',url)
                            print('quote product unavailable:',type(e).__name__,flush=True)
                            if cached:return self.json(cached)
                            if isinstance(e,ValueError):raise
                            return self.json({'error':'Không kết nối được nguồn Điện Máy Xanh/TGDD từ máy chủ. Có thể nhập tên và tải ảnh thủ công.'},502)
                    if kind=='image':
                        checked(url,IMAGE)
                        cached=quote_cache('image',url)
                        if cached:return self.json(cached)
                        try:
                            _,ct,d=fetch(url,IMAGE,4_000_000);typ=image_type(d,ct);return self.json({'ok':True,'data_url':'data:'+typ+';base64,'+base64.b64encode(d).decode()})
                        except (OSError,http.client.HTTPException) as e:
                            print('quote image unavailable:',type(e).__name__,flush=True)
                            return self.json({'error':'Không tải được hình từ máy chủ ảnh. Hãy chọn ảnh trên thiết bị.'},502)
                    raise ValueError('Loại truy vấn không hỗ trợ')
                finally:QUOTE_SLOTS.release()
            if p.path.startswith('/api/'):return self.json({'error':'Không tìm thấy API'},404)
            return super().do_GET()
        except ValueError as e:return self.json({'error':str(e)},400)
        except (OSError,http.client.HTTPException,sqlite3.Error):return self.json({'error':'Nguồn hoặc máy chủ tạm thời không phản hồi'},502)
        except Exception as e:
            if is_db_error(e):return self.json({'error':'Cơ sở dữ liệu tạm thời không phản hồi'},503)
            raise
    def do_PUT(self):
        if not self.secure() or not self.auth():return
        code=self.warehouse(urlsplit(self.path).path)
        if not code:return self.json({'error':'Không tìm thấy API'},404)
        if self.headers.get('Origin') and urlsplit(self.headers['Origin']).netloc!=self.headers.get('Host'):return self.json({'error':'Origin không hợp lệ'},403)
        if self.headers.get('X-MWG-Request')!='warehouse-v1' or self.headers.get('Content-Type','').split(';')[0]!='application/json' or self.headers.get('Sec-Fetch-Site') not in (None,'same-origin'):return self.json({'error':'Yêu cầu không hợp lệ'},403)
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=MAX_BODY:raise ValueError('Kích thước không hợp lệ')
            v=json.loads(self.rfile.read(n));out=write(code,v.get('rev'),v.get('snapshot'))
            return self.json(out or {'error':'Kho đã thay đổi trên thiết bị khác. Tải lại và nhập lại thay đổi.'},200 if out else 409)
        except (ValueError,AttributeError,TypeError) as e:return self.json({'error':str(e)},400)
        except Exception as e:
            if is_db_error(e):return self.json({'error':'Không lưu được dữ liệu'},503)
            raise
def main():
    bind=os.environ.get('MWG_BIND','127.0.0.1');port=int(os.environ.get('PORT','8765'));password=os.environ.get('MWG_PASSWORD') or secrets.token_urlsafe(24)
    cert=os.environ.get('MWG_TLS_CERT');key=os.environ.get('MWG_TLS_KEY')
    managed=os.environ.get('RENDER')=='true' and os.environ.get('MWG_MANAGED_PROXY')=='1'
    if managed and (not DATABASE_URL or not os.environ.get('MWG_PASSWORD')):raise SystemExit('Hosted mode requires durable DATABASE_URL and explicit MWG_PASSWORD; refusing ephemeral SQLite or temporary password.')
    if bind not in ('127.0.0.1','localhost','::1') and not (cert and key) and not managed:raise SystemExit('Non-loopback requires TLS or explicit supported managed proxy.')
    if DATABASE_URL:pg_init()
    if len(password)<20:raise SystemExit('MWG_PASSWORD must be at least 20 characters')
    s=ThreadingHTTPServer((bind,port),Handler);s.password=password;s.managed_proxy=managed
    if cert and key:
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert,key);s.socket=ctx.wrap_socket(s.socket,server_side=True)
    print(('https' if cert and key else 'http')+f'://{bind}:{port}/ · user: mwg',flush=True)
    if not os.environ.get('MWG_PASSWORD'):print('Temporary local password: '+password,flush=True)
    s.serve_forever()
if __name__=='__main__':main()
