import openpyxl, json, gzip, os, re, sys, secrets, hashlib, base64
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
SRC=sys.argv[1]; OUT=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'data','clutch')
PASS=os.environ['CLUTCH_PASS']  # passphrase is never committed
wb=openpyxl.load_workbook(SRC,read_only=True,data_only=True)
def rows(name):
    it=wb[name].iter_rows(values_only=True); head=[str(h) for h in next(it)]
    for r in it: yield dict(zip(head,r))
prio={}
for r in rows('ICP_CEE'): prio[str(r['Профиль Clutch'])]=r['Приоритет']
def s(v,n=None):
    v='' if v is None else str(v).strip()
    return v[:n] if n else v
def norm(x): return re.sub(r'[^a-z0-9]+',' ',re.sub(r'\b(inc|llc|ltd|gmbh|ag|sa|bv|plc|corp|corporation|co|company|limited|group|sp z o o|s r o|srl)\b','',x.lower())).strip()
recs=[]
for r in rows('IT_все'):
    url=s(r['Профиль Clutch']); name=s(r['Компания'])
    if not name: continue
    recs.append([name,s(r['Сайт']).lower().removeprefix('www.'),url.replace('https://clutch.co/profile/',''),s(r['Страна']),s(r['Город']),s(r['Сотрудники']),s(r['Ставка']),s(r['Мин. проект']),
      s(r['Основная услуга']),s(r['Все услуги'],240),s(r['Топ-индустрия']),s(r['Индустрии'],240),s(r['Клиенты Small %']),s(r['Клиенты Mid %']),s(r['Клиенты Enterprise %']),
      s(r['Офисов']),s(r['Слоган'],160),s(r['Описание'],420),s(r['Регион']),s(r['Группа услуг']),prio.get(url,'')])
FIELDS=['name','site','clutch','country','city','employees','rate','minProject','mainService','services','topIndustry','industries','small','mid','enterprise','offices','tagline','description','region','group','priority']
NS=48
shards=[[] for _ in range(NS)]
def shard_of(key): return int(hashlib.md5(key.encode()).hexdigest(),16)%NS
index=[]
for i,r in enumerate(recs):
    sh=shard_of(r[2]); shards[sh].append(r)
    index.append([r[0],r[1],r[3],r[5],r[19],r[18],r[20],r[6],r[10],sh,r[8]])
salt=secrets.token_bytes(16); iters=200000
key=PBKDF2HMAC(algorithm=hashes.SHA256(),length=32,salt=salt,iterations=iters).derive(PASS.encode())
aes=AESGCM(key)
def enc(obj,fn):
    raw=gzip.compress(json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode(),9)
    iv=secrets.token_bytes(12); open(os.path.join(OUT,fn),'wb').write(iv+aes.encrypt(iv,raw,None)); return len(raw)
sz=enc({'fields':['name','site','country','employees','group','region','priority','rate','topIndustry','shard','mainService'],'rows':index},'index.bin')
tot=sz
for i,sh in enumerate(shards): tot+=enc({'fields':FIELDS,'rows':sh},f's{i:02d}.bin')
check=aes.encrypt(b'\0'*12,b'signal-radar-ok',None)
json.dump({'salt':base64.b64encode(salt).decode(),'iterations':iters,'shards':NS,'count':len(recs),'priorityA':sum(1 for r in recs if r[20]=='A'),
 'check':base64.b64encode(check).decode(),'source':'Clutch, разбор базы (лист IT_все + приоритеты ICP_CEE)','built':'2026-12-07'},open(os.path.join(OUT,'meta.json'),'w'))
print(len(recs),'records; index gz',sz//1024,'KB; total gz',tot//1024,'KB')
