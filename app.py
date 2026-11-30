import os, json, math, re, unicodedata, hmac, secrets, hashlib
from flask import Flask, request, make_response
import psycopg
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024
def db():
    conn = psycopg.connect(os.environ['DATABASE_URL'])
    conn.execute("CREATE TABLE IF NOT EXISTS circuit_records (player text PRIMARY KEY, nick text NOT NULL, seconds double precision NOT NULL, ghost jsonb NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS circuit_players (player text PRIMARY KEY, nick text NOT NULL, nick_key text UNIQUE NOT NULL)")
    conn.execute('CREATE TABLE IF NOT EXISTS circuit_bans (player text PRIMARY KEY)')
    conn.execute("ALTER TABLE circuit_bans ADD COLUMN IF NOT EXISTS reason text NOT NULL DEFAULT '理由なし'")
    conn.execute('ALTER TABLE circuit_players ADD COLUMN IF NOT EXISTS owner_hash text')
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
        if len(f)==6 and (type(f[4]) is not int or not 0<=f[4]<=511 or not -12.1<=f[5]<=90.1): return {'error':'invalid inputs'},400
        prev=f[0]
    if g[0][0]>.2 or abs(g[-1][0]-s)>.25: return {'error':'incomplete ghost'},400
    with db() as c:
        ban=c.execute('SELECT reason FROM circuit_bans WHERE player=%s',(p,)).fetchone()
        if ban: return {'error':'banned','reason':ban[0]},403
        registered=c.execute('SELECT nick FROM circuit_players WHERE player=%s',(p,)).fetchone()
        if not registered or registered[0]!=n: return {'error':'registration required'},403
        c.execute('INSERT INTO circuit_records VALUES (%s,%s,%s,%s::jsonb) ON CONFLICT(player) DO UPDATE SET nick=EXCLUDED.nick,seconds=EXCLUDED.seconds,ghost=EXCLUDED.ghost WHERE EXCLUDED.seconds<circuit_records.seconds OR circuit_records.nick<>EXCLUDED.nick',(p,n.strip(),s,json.dumps(g)))
    return {'ok':True}

@app.get('/api/player/<player>')
def player_get(player):
    if not os.getenv('DATABASE_URL'): return {'error':'database unavailable'},503
    with db() as c:
        ban=c.execute('SELECT reason FROM circuit_bans WHERE player=%s',(player,)).fetchone()
        if ban: return {'error':'banned','reason':ban[0]},403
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
        ban=c.execute('SELECT reason FROM circuit_bans WHERE player=%s',(p,)).fetchone()
        if ban: return {'error':'banned','reason':ban[0]},403
        row=c.execute('SELECT nick FROM circuit_players WHERE player=%s',(p,)).fetchone()
        if row: return {'nick':row[0]}
        row=c.execute('INSERT INTO circuit_players VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING nick',(p,n,n.casefold())).fetchone()
        if not row:
            row=c.execute('SELECT nick FROM circuit_players WHERE player=%s',(p,)).fetchone()
            if not row: return {'error':'そのニックネームは使用されています'},409
        return {'nick':row[0]}

@app.post('/api/admin')
def admin():
    secret=os.getenv('ADMIN_KEY')
    d=request.get_json(silent=True) or {}
    key=d.get('key')
    if not secret or not isinstance(key,str) or not hmac.compare_digest(key.encode(),secret.encode()): return {'error':'unauthorized'},403
    with db() as c:
        actor=c.execute('SELECT nick FROM circuit_players WHERE player=%s',(d.get('id'),)).fetchone()
        if not actor or actor[0]!='taitti9': return {'error':'unauthorized'},403
        action=d.get('action')
        if action=='list':
            rows=c.execute('SELECT p.player,p.nick,b.player IS NOT NULL FROM (SELECT player,nick FROM circuit_players UNION ALL SELECT player,nick FROM circuit_records r WHERE NOT EXISTS (SELECT 1 FROM circuit_players q WHERE q.player=r.player)) p LEFT JOIN circuit_bans b ON p.player=b.player ORDER BY p.nick').fetchall()
            return {'players':[dict(id=p,nick=n,banned=b) for p,n,b in rows]}
        target=d.get('target')
        if not isinstance(target,str) or target==d.get('id'): return {'error':'invalid target'},400
        if action=='delete': c.execute('DELETE FROM circuit_records WHERE player=%s',(target,))
        elif action=='ban':
            reason=d.get('reason')
            if not isinstance(reason,str) or not 1<=len(reason.strip())<=300: return {'error':'invalid reason'},400
            c.execute('INSERT INTO circuit_bans (player,reason) VALUES (%s,%s) ON CONFLICT(player) DO UPDATE SET reason=EXCLUDED.reason',(target,reason.strip()))
            c.execute('DELETE FROM circuit_records WHERE player=%s',(target,))
        elif action=='unban': c.execute('DELETE FROM circuit_bans WHERE player=%s',(target,))
        else: return {'error':'invalid action'},400
    return {'ok':True}

def owner_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

@app.post('/api/owner')
def owner():
    d=request.get_json(silent=True) or {}
    p=d.get('id')
    if not isinstance(p,str) or not re.fullmatch('[a-zA-Z0-9-]{16,80}',p): return {'error':'invalid'},400
    token=request.cookies.get('cr_owner')
    with db() as c:
        row=c.execute('SELECT owner_hash FROM circuit_players WHERE player=%s FOR UPDATE',(p,)).fetchone()
        if not row: return {'error':'not registered'},404
        if row[0]:
            if not token or not hmac.compare_digest(row[0],owner_digest(token)): return {'error':'ownership not verified'},403
            return {'ok':True}
        token=secrets.token_urlsafe(32)
        c.execute('UPDATE circuit_players SET owner_hash=%s WHERE player=%s',(owner_digest(token),p))
    response=make_response({'ok':True})
    response.set_cookie('cr_owner',token,httponly=True,secure=True,samesite='Strict',max_age=31536000)
    return response

@app.post('/api/rank/delete')
def delete_own():
    d=request.get_json(silent=True) or {}
    p=d.get('id')
    token=request.cookies.get('cr_owner')
    if not isinstance(p,str) or not token: return {'error':'unauthorized'},403
    with db() as c:
        row=c.execute('SELECT owner_hash FROM circuit_players WHERE player=%s',(p,)).fetchone()
        if not row or not row[0] or not hmac.compare_digest(row[0],owner_digest(token)): return {'error':'unauthorized'},403
        c.execute('DELETE FROM circuit_records WHERE player=%s',(p,))
    return {'ok':True}
