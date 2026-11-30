import os, json, math, re, unicodedata
from flask import Flask, request
import psycopg
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024
def db():
    conn = psycopg.connect(os.environ['DATABASE_URL'])
    conn.execute("CREATE TABLE IF NOT EXISTS circuit_records (player text PRIMARY KEY, nick text NOT NULL, seconds double precision NOT NULL, ghost jsonb NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS circuit_players (player text PRIMARY KEY, nick text NOT NULL, nick_key text UNIQUE NOT NULL)")
    return conn
@app.get('/')
def home():
    return app.send_static_file('index.html')
@app.get('/health')
def health():
    return {'ok': True}
@app.get('/api/rank')
def rank():
    if not os.getenv('DATABASE_URL'): return {'error':'DATABASE_URL not configured'},503
    with db() as c:
        rows=c.execute('SELECT player,nick,seconds FROM circuit_records ORDER BY seconds LIMIT 100').fetchall()
    return {'records':[dict(id=p,nick=n,seconds=s) for p,n,s in rows]}
@app.get('/api/ghost/<player>')
def ghost(player):
    if not os.getenv('DATABASE_URL'): return {'error':'database unavailable'},503
    with db() as c:
        row=c.execute('SELECT nick,seconds,ghost FROM circuit_records WHERE player=%s',(player,)).fetchone()
    return dict(nick=row[0],seconds=row[1],ghost=row[2]) if row else ({'error':'not found'},404)
@app.post('/api/rank')
def submit():
    if not os.getenv('DATABASE_URL'): return {'error':'database unavailable'},503
    d=request.get_json(silent=True) or {}
    p,n,s,g=(d.get(k) for k in ('id','nick','seconds','ghost'))
    if not isinstance(p,str) or not re.fullmatch('[a-zA-Z0-9-]{16,80}',p) or not isinstance(n,str) or not 1<=len(n.strip())<=20 or type(s) not in (int,float) or not 10<=s<=3600 or not isinstance(g,list) or not 2<=len(g)<=36001 or d.get('tas'):
        return {'error':'invalid record'},400
    prev=-1
    for f in g:
        if not isinstance(f,list) or len(f) not in (4,6) or any(type(x) not in (int,float) or not math.isfinite(x) for x in f) or not prev<f[0]<=s+.1 or abs(f[1])>2000 or abs(f[2])>2000:
            return {'error':'invalid ghost'},400
        if len(f)==6 and (type(f[4]) is not int or not 0<=f[4]<=511 or not 0<=f[5]<=65.1): return {'error':'invalid inputs'},400
        prev=f[0]
    if g[0][0]>.2 or abs(g[-1][0]-s)>.25: return {'error':'incomplete ghost'},400
    with db() as c:
        registered=c.execute('SELECT nick FROM circuit_players WHERE player=%s',(p,)).fetchone()
        if not registered or registered[0]!=n: return {'error':'registration required'},403
        c.execute('INSERT INTO circuit_records VALUES (%s,%s,%s,%s::jsonb) ON CONFLICT(player) DO UPDATE SET nick=EXCLUDED.nick,seconds=EXCLUDED.seconds,ghost=EXCLUDED.ghost WHERE EXCLUDED.seconds<circuit_records.seconds OR circuit_records.nick<>EXCLUDED.nick',(p,n.strip(),s,json.dumps(g)))
    return {'ok':True}

@app.get('/api/player/<player>')
def player_get(player):
    if not os.getenv('DATABASE_URL'): return {'error':'database unavailable'},503
    with db() as c:
        row=c.execute('SELECT nick FROM circuit_players WHERE player=%s',(player,)).fetchone()
    return {'nick':row[0]} if row else ({'error':'not registered'},404)

@app.post('/api/player')
def player_register():
    if not os.getenv('DATABASE_URL'): return {'error':'database unavailable'},503
    d=request.get_json(silent=True) or {}
    p,n=d.get('id'),d.get('nick')
    if not isinstance(p,str) or not re.fullmatch('[a-zA-Z0-9-]{16,80}',p) or not isinstance(n,str): return {'error':'invalid'},400
    n=unicodedata.normalize('NFKC',n).strip()
    if not 4<=len(n)<=20 or any(unicodedata.category(x).startswith('C') for x in n): return {'error':'4〜20文字で入力してね'},400
    with db() as c:
        row=c.execute('SELECT nick FROM circuit_players WHERE player=%s',(p,)).fetchone()
        if row: return {'nick':row[0]}
        row=c.execute('INSERT INTO circuit_players VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING nick',(p,n,n.casefold())).fetchone()
        if not row:
            row=c.execute('SELECT nick FROM circuit_players WHERE player=%s',(p,)).fetchone()
            if not row: return {'error':'そのニックネームは使用されています'},409
        return {'nick':row[0]}
