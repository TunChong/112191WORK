import io, os, sys, zipfile, pathlib, hashlib, json
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
CTX=b'MWG-R5-bundle-v1'
def derive(private,public):
 return HKDF(algorithm=hashes.SHA256(),length=32,salt=None,info=CTX).derive(private.exchange(public))
def encrypt():
 pub=X25519PublicKey.from_public_bytes(bytes.fromhex(pathlib.Path('bundle-public.hex').read_text().strip()))
 ephemeral=X25519PrivateKey.generate()
 buf=io.BytesIO()
 manifest={}
 with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
  for f in sorted(pathlib.Path('site').rglob('*')):
   if f.is_file():
    name=str(f.relative_to('site'));data=f.read_bytes();z.writestr(name,data);manifest[name]=hashlib.sha256(data).hexdigest()
  z.writestr('__manifest.json',json.dumps(manifest,sort_keys=True))
 nonce=os.urandom(12)
 out=ephemeral.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)+nonce+AESGCM(derive(ephemeral,pub)).encrypt(nonce,buf.getvalue(),CTX)
 pathlib.Path('site.encrypted').write_bytes(out)
 print('Encrypted verified site:',len(manifest),'files; ciphertext SHA256',hashlib.sha256(out).hexdigest())
def decrypt():
 seed=os.environ['MWG_BUNDLE_KEY']
 private=X25519PrivateKey.from_private_bytes(bytes.fromhex(seed))
 expected=pathlib.Path('bundle-public.hex').read_text().strip()
 assert private.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()==expected,'Key mismatch'
 raw=pathlib.Path('site.encrypted').read_bytes()
 data=AESGCM(derive(private,X25519PublicKey.from_public_bytes(raw[:32]))).decrypt(raw[32:44],raw[44:],CTX)
 with zipfile.ZipFile(io.BytesIO(data)) as z:
  manifest=json.loads(z.read('__manifest.json'))
  assert 38<=len(manifest)<=41 and set(z.namelist())==set(manifest)|{'__manifest.json'}
  site=pathlib.Path('site');site.mkdir(exist_ok=True)
  for name,sha in manifest.items():
   p=pathlib.PurePosixPath(name)
   assert not p.is_absolute() and '..' not in p.parts
   b=z.read(name);assert hashlib.sha256(b).hexdigest()==sha
   dest=site.joinpath(*p.parts);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(b)
 print('Verified and restored',len(manifest),'files without contacting old website')
if __name__=='__main__':
 {'encrypt':encrypt,'decrypt':decrypt}[sys.argv[1]]()
