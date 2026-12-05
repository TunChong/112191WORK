import pathlib as p, json, re, sys, urllib.parse as u
from html.parser import HTMLParser
from collections import Counter
site=p.Path('site');original=p.Path('../original/mwg-insight-dashboard.vercel.app')
class Doc(HTMLParser):
 def __init__(self):
  super().__init__(convert_charrefs=True);self.links=[];self.controls=Counter();self.ids=set();self.title='';self.intitle=False
 def handle_starttag(self,t,attrs):
  a=dict(attrs)
  if t=='title':self.intitle=True
  if a.get('id'):self.ids.add(a['id'])
  if t in ('button','input','select','textarea','canvas','form','table','audio','video'):self.controls[t]+=1
  for attr in ('src','href'):
   v=a.get(attr)
   if v and t not in ('base',):self.links.append((t,attr,v))
 def handle_endtag(self,t):
  if t=='title':self.intitle=False
 def handle_data(self,t):
  if self.intitle:self.title+=t
def parse(f):
 x=Doc();x.feed(f.read_text());return x
def resolved(v,rel):
 if v.startswith(('#','javascript:','data:','blob:','mailto:','tel:')):return None
 base='https://mwg-insight-dashboard.vercel.app/'+rel
 q=u.urlsplit(u.urljoin(base,v))
 if q.hostname!='mwg-insight-dashboard.vercel.app':return None
 path=u.unquote(q.path).lstrip('/')
 f=site/path
 if f.is_dir():f=f/'index.html'
 return f
pages=[]
for f in sorted(site.rglob('*.html')):
 rel=str(f.relative_to(site));a=parse(f);o=original/rel
 b=parse(o) if o.is_file() else None
 missing=[];external=set()
 for t,attr,v in a.links:
  dest=resolved(v,rel)
  if dest is not None and not dest.is_file():missing.append({'tag':t,'path':str(dest.relative_to(site))})
  host=u.urlsplit(v).hostname
  if host and host!='mwg-insight-dashboard.vercel.app':external.add(host)
 pages.append({'path':rel,'title':a.title.strip(),'controls':dict(a.controls),'original_title':b.title.strip() if b else None,'original_controls':dict(b.controls) if b else None,'missing_original_control_ids':sorted(b.ids-a.ids) if b else [],'missing_local_refs':missing,'external_hosts':sorted(external)})
report={'scope':'Original recovered source vs prepared release; static HTML links and controls, not a full functional test','pages':pages,'html_count':len(pages),'missing_refs':sum(len(x['missing_local_refs']) for x in pages)}
p.Path('audit-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print('Static audit:',report['html_count'],'HTML paths,',report['missing_refs'],'missing local references')
