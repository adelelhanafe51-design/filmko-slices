import json,os,sys,hmac,hashlib,urllib.request,urllib.parse,subprocess,tempfile
UA={'User-Agent':'Mozilla/5.0'}
API_KEY='AIzaSyDlEh6-H-kMIFcMGPmw-KTml1LMVAy1-FU'
def post(u,body):
    r=urllib.request.Request(u,data=json.dumps(body).encode(),headers={'Content-Type':'application/json','User-Agent':'Mozilla/5.0'})
    return json.loads(urllib.request.urlopen(r,timeout=30).read())
def signin():
    j=post(f'https://identitytoolkit.googleapis.com/v1/accounts:signUp?key={API_KEY}',{"returnSecureToken":True})
    return j['idToken']
def resolve(ref,tok):
    u='https://filmko-cron.maser0000000.workers.dev/resolve?ref='+urllib.parse.quote(ref,safe='')+'&t='+urllib.parse.quote(tok,safe='')
    r=urllib.request.Request(u,headers=UA)
    class NR(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*a,**k): return None
    try:
        return urllib.request.build_opener(NR).open(r,timeout=40).geturl()
    except urllib.error.HTTPError as e:
        return e.headers.get('Location') or f'HTTP{e.code}'
def head_range(url,n=1500000):
    r=urllib.request.Request(url,headers={'Range':f'bytes=0-{n-1}','User-Agent':'Mozilla/5.0'})
    with urllib.request.urlopen(r,timeout=90) as f:
        return f.read(), f.headers.get('Content-Range') or f.headers.get('Content-Length')
def dec_prefix(khex,name,buf):
    k=bytes.fromhex(khex)
    fk=hmac.new(k,('k|'+name).encode(),hashlib.sha256).digest()
    iv=bytearray(hmac.new(k,('i|'+name).encode(),hashlib.sha256).digest()[:16])
    from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
    c=Cipher(algorithms.AES(fk),modes.CTR(bytes(iv))).decryptor()
    return c.update(buf)
def dur_of(data):
    p=tempfile.NamedTemporaryFile(delete=False,suffix='.mp4'); p.write(data); p.close()
    try:
        o=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',p.name],capture_output=True,text=True,timeout=60)
        return (o.stdout or o.stderr).strip()[:60]
    finally:
        os.unlink(p.name)
# usage: python3 tools/verify_part.py <titleId> <vkeys-k-base64> <q1,q2,..> '<refs-json>'
# refs-json: {"<titleId>_<q>":"tg://...", ...} from vmirrors/<id>
# prints, per quality: ftyp box (proves the key is right) and the mvhd duration in seconds.
if __name__=='__main__':
    import base64
    title=sys.argv[1]; khex=base64.b64decode(sys.argv[2]).hex(); qualities=sys.argv[3].split(',')
    refs=json.loads(sys.argv[4])   # {"720":"tg://..."} 
    tok=signin()
    print('signed in (anonymous), token len',len(tok))
    for q in qualities:
        ref=refs.get(q) or refs.get(title+'_'+q) or ''
        if not ref: print(q,'no ref'); continue
        u=resolve(ref,tok)
        if not u.startswith('http'): print(q,'resolve failed',u[:80]); continue
        name=f'{title}-{q}'
        try:
            buf,cr=head_range(u)
        except Exception as e:
            print(q,'fetch err',str(e)[:80]); continue
        data=dec_prefix(khex,name,buf)
        print(q,'bytes',len(buf),'| ftyp:',data[4:8],'| duration:',dur_of(data))
