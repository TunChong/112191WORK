import server, json, pathlib, base64, datetime
url='https://www.dienmayxanh.com/may-loc-nuoc/may-loc-nuoc-ro-nong-nguoi-lanh-hoa-phat-hpn666-11-loi'
out={'product':{},'image':{}}
result={'url':url,'verified':False}
try:
 u,ct,d=server.fetch(url,server.PRODUCT,4_000_000)
 if ct not in ('text/html','application/xhtml+xml'):raise ValueError('Non HTML source')
 p=server.parse_product(u,d)
 assert 'HPN666' in p['title'].upper(), 'Model mismatch'
 image=p['image']
 _,ct,img=server.fetch(image,server.IMAGE,4_000_000)
 typ=server.image_type(img,ct)
 q=server.checked(url,server.PRODUCT)
 p['verified_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
 out['product'][q.hostname+q.path.rstrip('/')]=p
 out['image'][image]={'ok':True,'data_url':'data:'+typ+';base64,'+base64.b64encode(img).decode()}
 pathlib.Path('site/quote-cache.json').write_text(json.dumps(out,ensure_ascii=False))
 result.update({'verified':True,'title':p['title'],'image_bytes':len(img),'verified_at':p['verified_at']})
except Exception as e:
 result.update({'error':type(e).__name__,'message':str(e)[:180]})
pathlib.Path('quote-results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print('Quote source check:',json.dumps(result,ensure_ascii=False))
