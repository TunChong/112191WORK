import unittest,tempfile,threading,base64,json,urllib.request,urllib.error,os
from pathlib import Path
from unittest.mock import patch
import server
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();server.DB=Path(self.tmp.name)/'db.sqlite';self.s=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);self.s.password='test-only-not-production-password';self.t=threading.Thread(target=self.s.serve_forever,daemon=True);self.t.start();self.base='http://127.0.0.1:'+str(self.s.server_port);self.auth='Basic '+base64.b64encode(('mwg:'+self.s.password).encode()).decode()
 def tearDown(self):self.s.shutdown();self.s.server_close();self.tmp.cleanup()
 def req(self,path,body=None,auth=True,headers=None):
  h={'Authorization':self.auth} if auth else {};h.update(headers or {})
  if body is not None:h.update({'Content-Type':'application/json','X-MWG-Request':'warehouse-v1'})
  r=urllib.request.Request(self.base+path,data=json.dumps(body).encode() if body is not None else None,headers=h,method='PUT' if body is not None else 'GET')
  try:
   with urllib.request.urlopen(r,timeout=5) as f:return f.status,json.loads(f.read()) if f.headers.get_content_type()=='application/json' else f.read()
  except urllib.error.HTTPError as e:return e.code,json.loads(e.read()) if e.headers.get_content_type()=='application/json' else b''
 def test_auth(self):self.assertEqual(self.req('/api/warehouse/02662',auth=False)[0],401);self.assertEqual(self.req('/',auth=False)[0],200);self.assertEqual(self.req('/api/warehouse/02662',auth=False)[0],401)
 def test_guest_write_denied(self):
  p='/api/warehouse/02662';self.assertEqual(self.req(p,{'rev':0,'snapshot':server.blank()},auth=False)[0],401);self.assertEqual(self.req(p)[1]['rev'],0)
  self.assertEqual(self.req(p,auth=False,headers={'X-MWG-Access':'wrong-password'})[0],401)
  self.assertEqual(self.req(p,auth=False,headers={'X-MWG-Access':self.s.password})[0],200)
 def test_conflict_and_separate(self):
  p='/api/warehouse/02662';a=self.req(p)[1];b=self.req(p)[1];a['snapshot']['imei']['stock']=[{'code':'00123','value':'000123456789012'}];self.assertEqual(self.req(p,a)[0],200);self.assertEqual(self.req(p,b)[0],409);self.assertEqual(self.req(p)[1]['snapshot']['imei']['stock'][0]['value'],'000123456789012');self.assertEqual(self.req('/api/warehouse/02663')[1]['rev'],0)
  a=self.req(p)[1];a['snapshot']['stockNames']={'00123':'Máy lọc nước'};self.assertEqual(self.req(p,a)[0],200)
  with server.db() as c:self.assertEqual(c.execute('select count(*) from history').fetchone()[0],1)
 def test_bad_snapshot(self):self.assertEqual(self.req('/api/warehouse/1',{'rev':0,'snapshot':{}})[0],400)
 def test_cross_origin(self):
  for h in [{'Sec-Fetch-Site':'cross-site'},{'Origin':'https://evil.example'}]:
   self.assertEqual(self.req('/api/warehouse/1',{'rev':0,'snapshot':server.blank()},headers=h)[0],403)
 def test_quote(self):
  raw=b'<script type="application/ld+json">{"@type":"Product","name":"Model 123","image":["https://cdn.tgdd.vn/a.jpg"]}</script>'
  with patch.object(server,'fetch',return_value=('https://www.dienmayxanh.com/a','text/html',raw)):
   s,d=self.req('/api/quote-data?kind=product&url=https://www.dienmayxanh.com/a');self.assertEqual(s,200);self.assertEqual(d['title'],'Model 123')
  with patch.object(server,'fetch',return_value=('https://cdn.tgdd.vn/a.jpg','image/jpeg',b'\xff\xd8\xffx')):
   self.assertTrue(self.req('/api/quote-data?kind=image&url=https://cdn.tgdd.vn/a.jpg')[1]['data_url'].startswith('data:image/jpeg;base64,'))
 def test_quote_connection_retry(self):
  from unittest.mock import MagicMock
  one=MagicMock();one.request.side_effect=TimeoutError()
  two=MagicMock();response=two.getresponse.return_value;response.status=200;response.getheader.return_value='text/html';response.read.return_value=b'html'
  with patch.object(server.socket,'getaddrinfo',return_value=[(None,None,None,None,('8.8.8.8',443)),(None,None,None,None,('1.1.1.1',443))]),patch.object(server,'PinnedHTTPS',side_effect=[one,two]):
   self.assertEqual(server.fetch('https://www.dienmayxanh.com/a',server.PRODUCT,1024)[2],b'html')
  self.assertTrue(one.close.called and two.close.called)
 def test_quote_cache_fallback(self):
  sample={'title':'Verified fixture','image':'https://cdn.tgdd.vn/a.jpg','images':['https://cdn.tgdd.vn/a.jpg']}
  with patch.object(server,'fetch',side_effect=TimeoutError()),patch.object(server,'quote_cache',return_value=sample):
   status,data=self.req('/api/quote-data?kind=product&url=https://www.dienmayxanh.com/a',auth=False);self.assertEqual(status,200);self.assertEqual(data['title'],'Verified fixture')
 def test_ssrf(self):
  for u in ['http://127.0.0.1','https://localhost','https://www.dienmayxanh.com.evil.com','https://www.dienmayxanh.com:444/','https://x@www.dienmayxanh.com/']:
   with self.assertRaises(ValueError):server.checked(u,server.PRODUCT)
  with patch.object(server.socket,'getaddrinfo',return_value=[(None,None,None,None,('127.0.0.1',443))]):
   with self.assertRaises(ValueError):server.fetch('https://www.dienmayxanh.com/a',server.PRODUCT,1024)
 def test_static(self):
  for f in (server.ROOT/'site').rglob('*.html'):self.assertEqual(self.req('/'+str(f.relative_to(server.ROOT/'site')))[0],200)
 def test_health(self):self.assertEqual(self.req('/healthz',auth=False),(200,{'status':'ok','version':'R5.2'}))
 def test_proxy_https(self):
  self.s.managed_proxy=True;self.assertEqual(self.req('/')[0],403);self.assertEqual(self.req('/',auth=False,headers={'X-Forwarded-Proto':'https'})[0],200)
 def test_no_ephemeral_hosted_db(self):
  with patch.dict(os.environ,{'RENDER':'true','MWG_MANAGED_PROXY':'1','MWG_BIND':'0.0.0.0','MWG_PASSWORD':'test-only-password-at-least-20'},clear=True),patch.object(server,'DATABASE_URL',''):
   with self.assertRaisesRegex(SystemExit,'durable DATABASE_URL'):server.main()
 def test_no_plaintext_public_server(self):
  with patch.dict(os.environ,{'MWG_BIND':'0.0.0.0','MWG_PASSWORD':'test-only-password-at-least-20'},clear=True):
   with self.assertRaisesRegex(SystemExit,'Non-loopback requires TLS'):server.main()
if __name__=='__main__':unittest.main(verbosity=2)
