# Vortex Arena Admin Panel - Python + Flask + shared SQLite database
# Run: python Vortex_Arena_Admin_Panel.py
# Place this file beside Vortex_Arena_User_App_Fixed.py. Both use vortex_arena_users.db.
import os, sys, sqlite3, threading, time, webbrowser, secrets, re, html, subprocess
from pathlib import Path
from datetime import datetime
try:
    from flask import Flask, request, redirect, url_for, session, flash, render_template_string, g
except ImportError:
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'flask'])
    from flask import Flask, request, redirect, url_for, session, flash, render_template_string, g
from werkzeug.security import generate_password_hash, check_password_hash

BASE=Path(__file__).resolve().parent
DB=Path(os.environ.get('VORTEX_DB_PATH', str(BASE/'vortex_arena_users.db'))).resolve()
UPLOADS=Path(os.environ.get('VORTEX_UPLOADS_DIR', str(BASE/'vortex_uploads'))).resolve()
UPLOADS.mkdir(parents=True, exist_ok=True)
app=Flask(__name__)
app.secret_key=os.environ.get('VORTEX_SECRET_KEY') or 'vortex-local-key-set-VORTEX_SECRET_KEY-in-Render'
app.config.update(
    SESSION_COOKIE_NAME='vortex_admin_session',
    SESSION_COOKIE_PATH='/',
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=bool(os.environ.get('RENDER')),
    PERMANENT_SESSION_LIFETIME=60*60*24*30,
    SESSION_REFRESH_EACH_REQUEST=True,
)
app.config['MAX_CONTENT_LENGTH']=50*1024*1024
from werkzeug.utils import secure_filename
GAMES=['Free Fire','BGMI','Roblox','Minecraft','Call of Duty Mobile','Valorant','eFootball','Viral Land','Other']

def connect():
    c=sqlite3.connect(DB, timeout=10); c.row_factory=sqlite3.Row; return c

def init_db():
    with connect() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,phone TEXT DEFAULT '',username TEXT DEFAULT '',player_uid TEXT DEFAULT '',team_name TEXT DEFAULT '',game TEXT DEFAULT 'Free Fire',game_uid TEXT DEFAULT '',avatar TEXT DEFAULT '',created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
        c.execute('''CREATE TABLE IF NOT EXISTS tournaments(id INTEGER PRIMARY KEY AUTOINCREMENT,game TEXT NOT NULL,title TEXT NOT NULL,entry_fee INTEGER NOT NULL,prize_pool INTEGER NOT NULL,slots INTEGER NOT NULL,players INTEGER NOT NULL,start_time TEXT NOT NULL,end_time TEXT NOT NULL,room_id TEXT DEFAULT '',room_password TEXT DEFAULT '',status TEXT DEFAULT 'Upcoming',youtube_url TEXT DEFAULT '',image_url TEXT DEFAULT '')''')
        c.execute('''CREATE TABLE IF NOT EXISTS registrations(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,tournament_id INTEGER NOT NULL,utr TEXT DEFAULT '',payment_status TEXT DEFAULT 'Pending review',created_at TEXT DEFAULT CURRENT_TIMESTAMP,registration_status TEXT DEFAULT 'Pending',winner_status TEXT DEFAULT '',payout_status TEXT DEFAULT 'Not paid',UNIQUE(user_id,tournament_id))''')
        # Upgrade older user-app database without removing existing data.
        for table, col, definition in [('tournaments','image_url',"TEXT DEFAULT ''"),('registrations','registration_status',"TEXT DEFAULT 'Pending'"),('registrations','winner_status',"TEXT DEFAULT ''"),('registrations','payout_status',"TEXT DEFAULT 'Not paid'")]:
            cols=[r['name'] for r in c.execute(f'PRAGMA table_info({table})')]
            if col not in cols: c.execute(f'ALTER TABLE {table} ADD COLUMN {col} {definition}')
        c.execute('''CREATE TABLE IF NOT EXISTS admin_accounts(id INTEGER PRIMARY KEY AUTOINCREMENT,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
        c.execute('''CREATE TABLE IF NOT EXISTS admin_notifications(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,message TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP,seen INTEGER DEFAULT 0)''')
        c.execute('''CREATE TABLE IF NOT EXISTS support_messages(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,sender_role TEXT NOT NULL,sender_id INTEGER,message TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP,seen INTEGER DEFAULT 0)''')
        c.execute('''CREATE TABLE IF NOT EXISTS admin_audit(id INTEGER PRIMARY KEY AUTOINCREMENT,admin_name TEXT DEFAULT 'Admin',action TEXT NOT NULL,details TEXT DEFAULT '',created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
        c.execute("CREATE TABLE IF NOT EXISTS site_visits(id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL, visitor_key TEXT NOT NULL, visited_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        c.execute('''CREATE TABLE IF NOT EXISTS user_notifications(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,message TEXT NOT NULL,seen INTEGER DEFAULT 0,created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
        c.execute("CREATE TABLE IF NOT EXISTS challenge_entries(id INTEGER PRIMARY KEY AUTOINCREMENT,challenge_id INTEGER NOT NULL,user_id INTEGER NOT NULL,player_name TEXT NOT NULL,game_uid TEXT NOT NULL,player_card_id TEXT DEFAULT '',created_at TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(challenge_id,user_id))")
        c.execute('''CREATE TABLE IF NOT EXISTS banners(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT DEFAULT '',image_url TEXT NOT NULL,link_url TEXT DEFAULT '',active INTEGER DEFAULT 1,created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
        c.execute('''CREATE TABLE IF NOT EXISTS tournament_results(id INTEGER PRIMARY KEY AUTOINCREMENT,tournament_id INTEGER NOT NULL,player_name TEXT NOT NULL,team_name TEXT DEFAULT '',kills INTEGER DEFAULT 0,score INTEGER DEFAULT 0,position INTEGER NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
        # First-run account is intentionally a temporary credential; change it immediately.
        if c.execute('SELECT COUNT(*) FROM admin_accounts').fetchone()[0]==0:
            username=os.environ.get('VORTEX_ADMIN_USER','admin')
            password=os.environ.get('VORTEX_ADMIN_PASSWORD','ChangeMe-123!')
            c.execute('INSERT INTO admin_accounts(username,password_hash) VALUES(?,?)',(username,generate_password_hash(password)))

        # ACTC and Hacker Record additive migrations; existing data is untouched.
        c.execute("""CREATE TABLE IF NOT EXISTS actc_captains(user_id INTEGER PRIMARY KEY,code TEXT UNIQUE NOT NULL,active INTEGER DEFAULT 1,created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE TABLE IF NOT EXISTS actc_members(user_id INTEGER PRIMARY KEY,captain_id INTEGER NOT NULL,verified_code TEXT DEFAULT '',status TEXT DEFAULT 'Active',blocked INTEGER DEFAULT 0,joined_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE TABLE IF NOT EXISTS actc_messages(id INTEGER PRIMARY KEY AUTOINCREMENT,captain_id INTEGER NOT NULL,sender_role TEXT NOT NULL,sender_id INTEGER NOT NULL,message TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP,seen_by_admin INTEGER DEFAULT 0,seen_by_captain INTEGER DEFAULT 0)""")
        c.execute("""CREATE TABLE IF NOT EXISTS hacker_records(user_id INTEGER PRIMARY KEY,status TEXT DEFAULT 'Flagged',reason TEXT DEFAULT '',marked_by TEXT DEFAULT 'Admin',created_at TEXT DEFAULT CURRENT_TIMESTAMP,updated_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        hacker_cols=[r['name'] for r in c.execute('PRAGMA table_info(hacker_records)').fetchall()]
        for col,definition in [('player_name',"TEXT DEFAULT ''"),('reported_uid',"TEXT DEFAULT ''"),('video_path',"TEXT DEFAULT ''"),('evidence_url',"TEXT DEFAULT ''"),('public_visible','INTEGER DEFAULT 0')]:
            if col not in hacker_cols: c.execute(f'ALTER TABLE hacker_records ADD COLUMN {col} {definition}')

def db():
    if 'db' not in g:g.db=connect()
    return g.db
@app.teardown_appcontext
def close_db(exc):
    c=g.pop('db',None)
    if c:c.close()

def logged(): return bool(session.get('admin_id'))
def need_login():
    if not logged(): return redirect(url_for('login'))
    return None

def shell(title,active,body):
    return render_template_string('''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{{title}} · Vortex Arena Admin</title><style>
:root{color-scheme:dark;--bg:#050916;--panel:#0b1430;--line:#283b70;--purple:#842cff;--blue:#086be9;--text:#f3f5ff;--muted:#9eafd7;--cyan:#08c8ef}*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 75% 0%,#111c4b 0,transparent 45%),var(--bg);color:var(--text);font:15px system-ui,Arial}a{color:inherit;text-decoration:none}button,.btn{border:0;border-radius:10px;padding:11px 15px;background:linear-gradient(110deg,var(--purple),var(--blue));color:white;font-weight:700;cursor:pointer;display:inline-block}button:hover,.btn:hover{filter:brightness(1.14);transform:translateY(-1px)}input,select,textarea{width:100%;padding:12px;border:1px solid #314675;border-radius:9px;background:#070d20;color:white;margin:5px 0 12px}label{display:block;color:#c4d0f5;font-size:13px}h1{font-size:clamp(24px,3vw,34px);margin:0 0 6px}h2{font-size:20px;margin:0 0 12px}.muted{color:var(--muted)}.layout{display:grid;grid-template-columns:245px minmax(0,1fr);min-height:100vh;align-items:start}.side{position:sticky;top:0;height:100vh;overflow-y:auto;align-self:start;padding:22px 14px;border-right:1px solid #1a2c55;background:#040918}.brand{font-weight:900;font-size:20px;letter-spacing:2px;padding:6px 10px 25px}.brand b{color:#a34cff}.nav{display:grid;gap:7px}.nav a{padding:13px;border-radius:10px;color:#c2cdef}.nav a.active,.nav a:hover{background:linear-gradient(100deg,#7417ef,#064bb9);color:#fff}.main{min-width:0;min-height:100vh}.top{height:76px;position:sticky;top:0;z-index:900;background:#050916f2;backdrop-filter:blur(12px);border-bottom:1px solid #1b2c54;display:flex;align-items:center;justify-content:space-between;padding:0 28px}.online{color:#28e6a0}.content{padding:26px;max-width:1500px;margin:auto}.hero{padding:25px;border:1px solid #6025d8;border-radius:17px;background:linear-gradient(105deg,#0c1432,#080b20 65%,#21105a);margin-bottom:22px}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:18px 0}.stat,.card{background:linear-gradient(145deg,#0d1735,#080e20);border:1px solid #263e76;border-radius:14px;padding:17px;min-width:0}.stat strong{display:block;font-size:28px;margin-top:8px}.stat:nth-child(3n+1){border-color:#7828df}.stat:nth-child(3n+2){border-color:#067fe7}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.between{justify-content:space-between}.tablewrap{overflow-x:auto;border:1px solid #243866;border-radius:12px;margin:14px 0}table{border-collapse:collapse;width:100%;min-width:760px;background:#080f24}th,td{text-align:left;padding:12px;border-bottom:1px solid #1c2d50;vertical-align:top}th{color:#b4c8ff;background:#101b39;font-size:12px;text-transform:uppercase}td small{color:var(--muted)}.pill{display:inline-block;padding:4px 9px;border-radius:99px;background:#182d53;color:#a8c7ff;font-size:12px}.ok{color:#48e4a5}.warn{color:#ffd16d}.bad{color:#ff7d9c}.danger{background:#9c2449}.secondary{background:#1a2a4c}.two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.flash{background:#12284b;border:1px solid #315da2;border-radius:10px;padding:12px;margin-bottom:14px}.formgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.full{grid-column:1/-1}.loginbox{max-width:420px;margin:8vh auto;padding:26px}.foot{color:#8295c7;border-top:1px solid #1b2c54;padding:20px 26px;font-size:13px}@media(max-width:850px){.layout{display:block;min-height:100vh;padding-bottom:78px}.side{position:fixed;z-index:1000;left:0;right:0;bottom:0;top:auto;height:auto;padding:6px 7px calc(6px + env(safe-area-inset-bottom));border-right:0;border-top:1px solid #314675;background:#040918f5;backdrop-filter:blur(14px);overflow-x:auto;overflow-y:hidden}.brand{display:none}.nav{display:flex;gap:5px;overflow-x:auto;overflow-y:hidden;scrollbar-width:none}.nav::-webkit-scrollbar{display:none}.nav a{flex:0 0 auto;white-space:nowrap;padding:10px 12px;font-size:12px}.top{padding:0 15px;height:60px;position:sticky;top:0;background:#050916f2;z-index:900}.content{padding:15px}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.two{grid-template-columns:1fr}.formgrid{grid-template-columns:1fr}.full{grid-column:auto}}@media(max-width:420px){.grid{gap:8px}.stat,.card{padding:12px}.stat strong{font-size:22px}}
</style></head><body>{% if logged %}<div class="layout"><aside class="side"><div class="brand">⚡ VORTEX <b>ARENA</b><div class="muted" style="font-size:10px;letter-spacing:3px">ESPORTS · ADMIN PANEL</div></div><nav class="nav">{% for href,label in nav %}<a class="{{'active' if active==href else ''}}" href="{{url_for(href)}}">{{label}}</a>{% endfor %}</nav></aside><section class="main"><header class="top"><b>♢ ADMIN PANEL</b><span class="online">● Online &nbsp; <span style="color:white">{{session.get('admin_name','Admin')}}</span></span></header><main class="content">{% for m in get_flashed_messages() %}<div class="flash">{{m}}</div>{% endfor %}{{body|safe}}</main><footer class="foot">Vortex Arena © 2026 · Admin Control Panel <span style="float:right">Play · Compete · Win</span></footer></section></div>{% else %}{% for m in get_flashed_messages() %}<div class="flash">{{m}}</div>{% endfor %}{{body|safe}}{% endif %}</body></html>''',title=title,active=active,body=body,logged=logged(),session=session,nav=[('dashboard','⌂ Dashboard'),('tournaments','Manage Tournaments'),('users','Users'),('payments','Payments'),('results','Results'),('pops_reports_admin','POPS Reports'),('manage_challenges','Challenges'),('support_chat','Admin Chat'),('banners','Banners'),('settings','Settings'),('logout','Logout'),('shop_manager','Shop Manager'),('visitors','Website Visitors'),('actc_admin','ACTC Control'),('hacker_records','Hacker Records')])

@app.route('/uploads/<path:name>')
def uploaded_file(name):
    from flask import send_from_directory
    return send_from_directory(UPLOADS,name)

@app.route('/')
def root():return redirect(url_for('dashboard' if logged() else 'login'))
@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        name=request.form.get('username','').strip(); pw=request.form.get('password','')
        a=db().execute('SELECT * FROM admin_accounts WHERE username=?',(name,)).fetchone()
        if a and check_password_hash(a['password_hash'],pw):
            session.clear(); session.permanent=True; session['admin_id']=a['id']; session['admin_name']=a['username']
            return redirect(url_for('dashboard'))
        flash('Login details सही नहीं हैं।')
    body='''<div class="loginbox card"><div class="brand">⚡ VORTEX <b>ARENA</b><div class="muted">ADMIN CONTROL PANEL</div></div><h1>Welcome Back</h1><p class="muted">Sign in to manage tournaments, players and payments.</p><form method="post"><label>Admin username</label><input name="username" required autocomplete="username" placeholder="admin"><label>Password</label><input name="password" type="password" required autocomplete="current-password"><button style="width:100%">Secure Admin Login</button></form><p class="muted" style="font-size:12px">First run default: admin / ChangeMe-123! — change it in Settings immediately.</p></div>'''
    return shell('Admin Login','',body)
@app.route('/logout')
def logout():session.clear();return redirect(url_for('login'))
@app.route('/dashboard')
def dashboard():
    r=need_login()
    if r:return r
    c=db(); users=c.execute('SELECT COUNT(*) n FROM users').fetchone()['n']; ts=c.execute('SELECT COUNT(*) n FROM tournaments').fetchone()['n']; pending=c.execute("SELECT COUNT(*) n FROM registrations WHERE payment_status NOT IN ('Verified','Rejected')").fetchone()['n']; live=c.execute("SELECT COUNT(*) n FROM tournaments WHERE status='Live'").fetchone()['n']
    recent=c.execute('SELECT r.id,r.utr,r.payment_status,u.email,t.title,t.entry_fee FROM registrations r JOIN users u ON u.id=r.user_id JOIN tournaments t ON t.id=r.tournament_id ORDER BY r.id DESC LIMIT 8').fetchall()
    rows=''.join(f"<tr><td>#{x['id']}</td><td>{x['email']}</td><td>{x['title']}<br><small>₹{x['entry_fee']}</small></td><td>{x['utr'] or '—'}</td><td>{x['payment_status']}</td><td><a class='btn' href='{url_for('payments')}'>Review</a></td></tr>" for x in recent) or '<tr><td colspan="6">अभी कोई registration नहीं है।</td></tr>'
    body=f'''<section class="hero"><h1>Welcome Back, <span style="color:#a64cff">Admin</span></h1><p class="muted">Manage Tournaments · Verify Payments · Update Results · Grow Your Esports Community</p></section><div class="grid"><div class="stat"><span class="muted">Total Players</span><strong>{users}</strong></div><div class="stat"><span class="muted">Tournaments</span><strong>{ts}</strong></div><div class="stat"><span class="muted">Pending Payments</span><strong>{pending}</strong></div><div class="stat"><span class="muted">Live Matches</span><strong>{live}</strong></div></div><div class="grid"><a class="card" href="{url_for('tournaments')}" style="text-align:center"><div style="font-size:38px;color:#c35bff">＋</div><h2>Add Tournament</h2><p class="muted">Create match, fees, slots, timing and artwork.</p></a><a class="card" href="{url_for('results')}" style="text-align:center"><div style="font-size:38px;color:#13cafa">🏆</div><h2>Add Result</h2><p class="muted">Set winner and prize payout status.</p></a><a class="card" href="{url_for('users')}" style="text-align:center"><div style="font-size:38px;color:#a64cff">♙</div><h2>Users</h2><p class="muted">View registered players and game IDs.</p></a><a class="card" href="{url_for('tournaments')}" style="text-align:center"><div style="font-size:38px;color:#a64cff">↗</div><h2>Live / Room Control</h2><p class="muted">Room ID, scheduled password release and YouTube link.</p></a></div><h2>Recent Registrations & Payments</h2><div class="tablewrap"><table><tr><th>ID</th><th>Player</th><th>Tournament</th><th>UTR</th><th>Status</th><th>Action</th></tr>{rows}</table></div>'''
    return shell('Dashboard','dashboard',body)

@app.route('/tournaments',methods=['GET','POST'])
def tournaments():
    r=need_login()
    if r:return r
    c=db()
    if request.method=='POST':
        action=request.form.get('action')
        try:
            if action=='delete':
                tid=int(request.form['id']); c.execute('DELETE FROM registrations WHERE tournament_id=?',(tid,)); c.execute('DELETE FROM tournaments WHERE id=?',(tid,)); c.commit(); flash('Tournament और उसकी registrations delete हुईं।')
            elif action=='save':
                game=request.form.get('custom_game','').strip() or request.form.get('game','Other'); game=game[:80]; title=request.form.get('title','').strip(); fee=int(request.form.get('entry_fee',0)); prize=int(request.form.get('prize_pool',100)); slots=int(request.form.get('slots',48)); start=request.form.get('start_time','').strip(); end=request.form.get('end_time','').strip(); status=request.form.get('status','Upcoming'); room=request.form.get('room_id','').strip(); pw=request.form.get('room_password','').strip(); yt=request.form.get('youtube_url','').strip(); img=request.form.get('image_url','').strip(); uploaded=request.files.get('banner_file'); tid=request.form.get('id','').strip()
                if uploaded and uploaded.filename:
                    ext=Path(uploaded.filename).suffix.lower()
                    if ext not in ('.png','.jpg','.jpeg','.webp'): raise ValueError('Banner PNG/JPG/WEBP होना चाहिए।')
                    fname='banner_'+secrets.token_hex(10)+ext; uploaded.save(UPLOADS/fname); img='/uploads/'+fname
                if not title or fee<0 or prize<0 or slots<1 or not start or not end: raise ValueError('सभी जरूरी fields सही भरें।')
                if status not in ('Upcoming','Live','Completed'):status='Upcoming'
                if tid:
                    c.execute('UPDATE tournaments SET game=?,title=?,entry_fee=?,prize_pool=?,slots=?,start_time=?,end_time=?,status=?,room_id=?,room_password=?,youtube_url=?,image_url=? WHERE id=?',(game,title,fee,prize,slots,start,end,status,room,pw,yt,img,int(tid))); flash('Tournament update हो गया।')
                else:
                    c.execute('INSERT INTO tournaments(game,title,entry_fee,prize_pool,slots,players,start_time,end_time,status,room_id,room_password,youtube_url,image_url) VALUES(?,?,?,?,?,0,?,?,?,?,?,?,?)',(game,title,fee,prize,slots,start,end,status,room,pw,yt,img)); flash('नया tournament बन गया।')
                c.commit()
        except (ValueError,sqlite3.Error) as e: c.rollback();flash('Save नहीं हुआ: '+str(e))
        return redirect(url_for('tournaments'))
    edit=None
    if request.args.get('edit','').isdigit():edit=c.execute('SELECT * FROM tournaments WHERE id=?',(int(request.args['edit']),)).fetchone()
    val=lambda k,d='': (edit[k] if edit and k in edit.keys() and edit[k] is not None else d)
    saved_game=val('game','Free Fire')
    gameopts=''.join(f'<option {"selected" if saved_game==g else ""}>{g}</option>' for g in GAMES)
    if saved_game and saved_game not in GAMES: gameopts+=f'<option selected>{saved_game}</option>'
    body=f'''<h1>Manage Tournaments</h1><p class="muted">Create or edit tournament details. Room password only appears to players after the scheduled start time in the compatible user app.</p><section class="card"><h2>{'Edit Tournament' if edit else 'Add Tournament'}</h2><form method="post" enctype="multipart/form-data"><input type="hidden" name="action" value="save"><input type="hidden" name="id" value="{val('id')}"><div class="formgrid"><div><label>Game (list)</label><select name="game" id="game-select">{gameopts}</select><label>Or enter your own game name</label><input name="custom_game" maxlength="80" value="" placeholder="e.g. आज का नया गेम (optional)"></div><div><label>Tournament title</label><input name="title" required value="{val('title')}" placeholder="Free Fire Squad Battle"></div><div><label>Entry fee (₹)</label><input type="number" min="0" name="entry_fee" value="{val('entry_fee','5')}" required></div><div><label>Prize pool / reward (₹)</label><input type="number" min="0" name="prize_pool" value="{val('prize_pool','100')}" required></div><div><label>Total slots</label><input type="number" min="1" name="slots" value="{val('slots','48')}" required></div><div><label>Status</label><select name="status">{''.join(f'<option {"selected" if val("status","Upcoming")==s else ""}>{s}</option>' for s in ['Upcoming','Live','Completed'])}</select></div><div><label>Start time (local; e.g. 2026-10-12 19:50)</label><input name="start_time" value="{val('start_time')}" required placeholder="2026-10-12 19:50"></div><div><label>End time</label><input name="end_time" value="{val('end_time')}" required placeholder="2026-10-12 20:50"></div><div><label>Room ID</label><input name="room_id" value="{val('room_id')}" placeholder="Room ID"></div><div><label>Room password (release after start)</label><input name="room_password" value="{val('room_password')}" placeholder="Room password"></div><div><label>YouTube Live URL</label><input name="youtube_url" value="{val('youtube_url')}" placeholder="https://youtube.com/live/..."></div><div><label>Banner image URL (optional)</label><input name="image_url" value="{val('image_url')}" placeholder="https://.../game-art.jpg"><label>Or upload banner image</label><input type="file" name="banner_file" accept="image/png,image/jpeg,image/webp"></div><div class="full"><button>{'Save Changes' if edit else '＋ Create Tournament'}</button> <a class="btn secondary" href="{url_for('tournaments')}">Clear</a></div></div></form></section><h2 style="margin-top:24px">All Tournaments</h2>'''
    rows=c.execute('SELECT t.*, (SELECT COUNT(*) FROM registrations r WHERE r.tournament_id=t.id) AS reg_count FROM tournaments t ORDER BY id DESC').fetchall()
    body+='<div class="tablewrap"><table><tr><th>Game / Title</th><th>Fee / Prize</th><th>Players</th><th>Time</th><th>Status</th><th>Actions</th></tr>'
    for t in rows:
        body+=f'''<tr><td><b>{t['game']}</b><br>{t['title']}<br><small>{t['image_url'] or 'No image URL'}</small></td><td>₹{t['entry_fee']} / ₹{t['prize_pool']}</td><td>{t['reg_count']}/{t['slots']}</td><td>{t['start_time']}<br><small>Ends: {t['end_time']}</small></td><td><span class="pill">{t['status']}</span></td><td><div class="row"><a class="btn" href="{url_for('tournaments',edit=t['id'])}">Edit</a><form method="post" onsubmit="return confirm('Delete this tournament and its registrations?')"><input type="hidden" name="action" value="delete"><input type="hidden" name="id" value="{t['id']}"><button class="danger">Delete</button></form></div></td></tr>'''
    body+='</table></div>'
    return shell('Manage Tournaments','tournaments',body)

@app.route('/users',methods=['GET','POST'])
def users():
    r=need_login()
    if r:return r
    c=db()
    if request.method=='POST':
        try:
            uid=int(request.form.get('user_id','0')); action=request.form.get('action','')
            player=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
            if not player:
                flash('Player नहीं मिला।')
            elif action=='make_captain':
                already=c.execute('SELECT 1 FROM actc_captains WHERE user_id=? AND active=1',(uid,)).fetchone()
                if already:
                    flash('यह player पहले से Captain है।')
                    c.commit()
                    return redirect(url_for('users'))
                code='VA-'+secrets.token_hex(4).upper()
                while c.execute('SELECT 1 FROM actc_captains WHERE code=?',(code,)).fetchone(): code='VA-'+secrets.token_hex(4).upper()
                c.execute('INSERT INTO actc_captains(user_id,code,active) VALUES(?,?,1) ON CONFLICT(user_id) DO UPDATE SET code=excluded.code,active=1',(uid,code))
                c.execute('DELETE FROM actc_members WHERE user_id=?',(uid,))
                c.execute('INSERT INTO user_notifications(user_id,message) VALUES(?,?)',(uid,'Admin ने आपको ACTC Captain बनाया है। आपका Team Code: '+code))
                c.execute('INSERT INTO admin_audit(admin_name,action,details) VALUES(?,?,?)',(session.get('admin_name','Admin'),'Make Captain',f'user_id={uid}; code={code}'))
                flash('Captain appointed. Team Code user dashboard और ACTC में दिखेगा।')
            elif action=='remove_captain':
                c.execute('UPDATE actc_captains SET active=0 WHERE user_id=?',(uid,))
                c.execute("UPDATE actc_members SET status='Needs Reverification' WHERE captain_id=?",(uid,))
                flash('Captain role remove हुआ।')
            elif action=='mark_hacker':
                reason=request.form.get('reason','').strip()[:500] or 'Admin flagged account'
                evidence=request.form.get('evidence_url','').strip()[:500]
                f=request.files.get('record_video')
                video_path=''
                if f and f.filename:
                    ext=Path(secure_filename(f.filename)).suffix.lower()
                    if ext not in ('.mp4','.webm','.mov','.m4v'):
                        flash('Video MP4, WEBM या MOV format में होना चाहिए।')
                        return redirect(url_for('users'))
                    UPLOADS.mkdir(parents=True,exist_ok=True)
                    filename=f'hacker_{uid}_{int(time.time())}{ext}'
                    f.save(UPLOADS/filename)
                    video_path='/uploads/'+filename
                player_name=(player['username'] or 'Player')
                reported_uid=(player['game_uid'] or player['player_uid'] or (player['arena_uid'] if 'arena_uid' in player.keys() else '') or '')
                c.execute("""INSERT INTO hacker_records(user_id,status,reason,marked_by,player_name,reported_uid,video_path,evidence_url,public_visible)
                    VALUES(?,'Flagged',?,?,?,?,?,?,0)
                    ON CONFLICT(user_id) DO UPDATE SET status='Flagged',reason=excluded.reason,marked_by=excluded.marked_by,
                    player_name=excluded.player_name,reported_uid=excluded.reported_uid,
                    video_path=CASE WHEN excluded.video_path!='' THEN excluded.video_path ELSE hacker_records.video_path END,
                    evidence_url=excluded.evidence_url,updated_at=CURRENT_TIMESTAMP""",
                    (uid,reason,session.get('admin_name','Admin'),player_name,reported_uid,video_path,evidence))
                c.execute('INSERT INTO admin_audit(admin_name,action,details) VALUES(?,?,?)',(session.get('admin_name','Admin'),'Hacker Record: Flagged',f'user_id={uid}; uid={reported_uid}; reason={reason}'))
                flash('Hacker Record सेव हुआ और account auto-banned है। Public User Panel पर दिखाने के लिए Hacker Records में Publish करें।')
            c.commit()
        except (ValueError,sqlite3.Error) as e:
            c.rollback(); flash('Action पूरा नहीं हुआ: '+str(e))
        return redirect(url_for('users'))
    rows=c.execute("""SELECT u.*,(SELECT COUNT(*) FROM registrations r WHERE r.user_id=u.id) reg_count,
        ac.code captain_code,ac.active captain_active,hr.status hacker_status
        FROM users u LEFT JOIN actc_captains ac ON ac.user_id=u.id
        LEFT JOIN hacker_records hr ON hr.user_id=u.id ORDER BY u.id DESC""").fetchall()
    body='<h1>Players / Users</h1><p class="muted">Player details, Admin-appointed ACTC Captain and Hacker Record evidence.</p><div class="tablewrap"><table><tr><th>Player</th><th>Email / Phone</th><th>Game / UID</th><th>Team</th><th>Joined</th><th>Regs</th><th>ACTC / Security</th></tr>'
    for x in rows:
        captain=bool(x['captain_active'])
        controls=f"""<form method='post'><input type='hidden' name='user_id' value='{x['id']}'><button name='action' value='make_captain'>Make Captain</button></form>"""
        if captain: controls+=f"""<form method='post'><input type='hidden' name='user_id' value='{x['id']}'><button class='secondary' name='action' value='remove_captain'>Remove Captain</button></form>"""
        controls+=f"""<div class='muted'>Role: {'Captain · '+html.escape(x['captain_code'] or '') if captain else 'Player'}</div>
        <form method='post' enctype='multipart/form-data'><input type='hidden' name='user_id' value='{x['id']}'><input name='reason' maxlength='500' placeholder='Hacker record reason'><input type='file' name='record_video' accept='video/mp4,video/webm,video/quicktime,video/x-m4v'><input name='evidence_url' type='url' maxlength='500' placeholder='Evidence link (optional)'><button class='danger' name='action' value='mark_hacker'>Mark Hacker + Save Evidence</button></form>
        <small class='bad'>Security: {html.escape(x['hacker_status'] or 'Clear')}</small>"""
        body+=f"<tr><td><b>{html.escape(x['username'] or 'Player')}</b><br><small>UID: {html.escape(x['player_uid'] or '—')}</small></td><td>{html.escape(x['email'])}<br><small>{html.escape(x['phone'] or '—')}</small></td><td>{html.escape(x['game'] or '—')}<br><small>{html.escape(x['game_uid'] or '—')}</small></td><td>{html.escape(x['team_name'] or '—')}</td><td>{html.escape(x['created_at'] or '')}</td><td>{x['reg_count']}</td><td>{controls}</td></tr>"
    body+='</table></div>'
    return shell('Users','users',body)

@app.route('/actc-admin',methods=['GET','POST'])
def actc_admin():
    r=need_login()
    if r:return r
    c=db()
    if request.method=='POST':
        try:
            cid=int(request.form.get('captain_id','0')); action=request.form.get('action','')
            if action=='reply':
                msg=request.form.get('message','').strip()[:2000]
                if msg and c.execute('SELECT 1 FROM actc_captains WHERE user_id=? AND active=1',(cid,)).fetchone():
                    c.execute("INSERT INTO actc_messages(captain_id,sender_role,sender_id,message) VALUES(?,'admin',?,?)",(cid,session.get('admin_id'),msg))
                    c.execute('INSERT INTO user_notifications(user_id,message) VALUES(?,?)',(cid,'Admin ने ACTC private chat में reply दिया।'))
            elif action in ('kick','block','unblock'):
                mid=int(request.form.get('member_id','0'))
                status={'kick':'Kicked','block':'Blocked','unblock':'Needs Reverification'}[action]
                c.execute('UPDATE actc_members SET status=?,blocked=? WHERE user_id=? AND captain_id=?',(status,1 if action=='block' else 0,mid,cid))
            c.commit()
        except (ValueError,sqlite3.Error) as e: c.rollback(); flash('ACTC action पूरा नहीं हुआ: '+str(e))
        return redirect(url_for('actc_admin',captain_id=cid))
    caps=c.execute("""SELECT u.id,u.username,u.email,ac.code,(SELECT COUNT(*) FROM actc_members m WHERE m.captain_id=u.id AND m.status='Active') member_count,(SELECT COUNT(*) FROM actc_messages m WHERE m.captain_id=u.id AND m.sender_role='captain' AND m.seen_by_admin=0) unread,(SELECT MAX(created_at) FROM actc_messages m WHERE m.captain_id=u.id) last_activity FROM actc_captains ac JOIN users u ON u.id=ac.user_id WHERE ac.active=1 ORDER BY COALESCE(last_activity,'') DESC""").fetchall()
    try: cid=int(request.args.get('captain_id') or (caps[0]['id'] if caps else 0))
    except ValueError: cid=0
    chosen=next((x for x in caps if int(x['id'])==cid),None)
    listing=''.join(f"<a class='card' style='display:block;margin:8px 0' href='{url_for('actc_admin',captain_id=x['id'])}'><b>{html.escape(x['username'] or 'Captain')}</b><br><small>{html.escape(x['email'])}</small><br><span class='pill'>{x['member_count']} members</span> <span class='pill'>{x['unread']} unread</span><div class='muted'>Latest activity: {html.escape(x['last_activity'] or 'No messages')}</div></a>" for x in caps) or '<div class="card">No Captains yet. Use Users → Make Captain.</div>'
    chat=''; members=''
    if chosen:
        c.execute("UPDATE actc_messages SET seen_by_admin=1 WHERE captain_id=? AND sender_role='captain'",(cid,)); c.commit()
        msgs=c.execute('SELECT * FROM actc_messages WHERE captain_id=? ORDER BY id DESC LIMIT 100',(cid,)).fetchall()
        chat='<div class="card"><h2>Private Chat · '+html.escape(chosen['username'] or 'Captain')+'</h2><p class="muted">Only this Captain and Admin can see this conversation.</p>'
        for m in reversed(msgs): chat+=f"<div class='card'><b>{'Admin' if m['sender_role']=='admin' else 'Captain'}</b><p>{html.escape(m['message'])}</p><small class='muted'>{html.escape(m['created_at'])}</small></div>"
        chat+=f"<form method='post'><input type='hidden' name='captain_id' value='{cid}'><textarea name='message' maxlength='2000' required placeholder='Private reply'></textarea><button name='action' value='reply'>Send Reply</button></form></div>"
        ms=c.execute('SELECT m.user_id,m.status,u.username,u.email FROM actc_members m JOIN users u ON u.id=m.user_id WHERE m.captain_id=? ORDER BY m.joined_at DESC',(cid,)).fetchall()
        members='<div class="card"><h2>Members · Kick / Block</h2>'
        for m in ms:
            members+=f"<div class='row between' style='padding:9px 0;border-bottom:1px solid #263e76'><div><b>{html.escape(m['username'] or 'Member')}</b><div class='muted'>{html.escape(m['email'])} · {html.escape(m['status'])}</div></div><div class='row'><form method='post'><input type='hidden' name='captain_id' value='{cid}'><input type='hidden' name='member_id' value='{m['user_id']}'><button class='danger' name='action' value='kick'>Kick</button></form><form method='post'><input type='hidden' name='captain_id' value='{cid}'><input type='hidden' name='member_id' value='{m['user_id']}'><button class='danger' name='action' value='block'>Block</button></form><form method='post'><input type='hidden' name='captain_id' value='{cid}'><input type='hidden' name='member_id' value='{m['user_id']}'><button class='secondary' name='action' value='unblock'>Unblock</button></form></div></div>"
        members+='</div>'
    body=f"<h1>ACTC Control</h1><p class='muted'>Admin Chat To Captain · text-only private conversations. Who Is Talking shows latest message activity and unread count.</p><div class='grid'><div class='stat'><span class='muted'>Active Captains</span><strong>{len(caps)}</strong></div><div class='stat'><span class='muted'>Unread Messages</span><strong>{sum(int(x['unread'] or 0) for x in caps)}</strong></div></div><div class='two'><section><h2>Who Is Talking</h2>{listing}</section><section>{chat}{members}</section></div>"
    return shell('ACTC Control','actc_admin',body)

@app.route('/hacker-records',methods=['GET','POST'])
def hacker_records():
    r=need_login()
    if r:return r
    c=db()
    if request.method=='POST':
        action=request.form.get('action','clear')
        uid=int(request.form.get('user_id','0'))
        if action=='publish':
            c.execute("UPDATE hacker_records SET public_visible=1,updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND status='Flagged'",(uid,))
            flash('Reviewed Hacker Record अब User Panel पर दिखाई देगा।')
        elif action=='hide':
            c.execute('UPDATE hacker_records SET public_visible=0,updated_at=CURRENT_TIMESTAMP WHERE user_id=?',(uid,))
            flash('Record User Panel से hide कर दिया गया; Admin record सुरक्षित है।')
        else:
            c.execute("UPDATE hacker_records SET status='Cleared',public_visible=0,updated_at=CURRENT_TIMESTAMP WHERE user_id=?",(uid,))
            c.execute('INSERT INTO admin_audit(admin_name,action,details) VALUES(?,?,?)',(session.get('admin_name','Admin'),'Hacker Record: Cleared',f'user_id={uid}'))
            flash('Hacker Record clear हुआ; account unban हो गया।')
        c.commit(); return redirect(url_for('hacker_records'))
    rows=c.execute('SELECT h.*,u.username,u.email FROM hacker_records h LEFT JOIN users u ON u.id=h.user_id ORDER BY h.updated_at DESC').fetchall()
    body='<h1>Hacker Records</h1><p class="muted">Evidence review, player UID/name, publish/hide and account ban controls. Public records appear only after Admin presses Publish.</p>'
    if not rows: body+='<div class="card">अभी कोई Hacker Record नहीं है।</div>'
    for x in rows:
        player_name=x['player_name'] or x['username'] or 'Player'
        video=(f'<video controls preload="metadata" style="width:100%;max-height:320px;border-radius:10px;background:#020611"><source src="{html.escape(x["video_path"])}"></video>' if x['video_path'] else '<p class="muted">Video evidence not attached.</p>')
        evidence=(f'<p><a class="btn secondary" href="{html.escape(x["evidence_url"])}" target="_blank" rel="noopener">Open evidence link</a></p>' if x['evidence_url'] else '')
        publish=(f"<form method='post'><input type='hidden' name='user_id' value='{x['user_id']}'><button name='action' value='publish'>Publish to User Panel</button></form>" if not int(x['public_visible'] or 0) and x['status']=='Flagged' else f"<form method='post'><input type='hidden' name='user_id' value='{x['user_id']}'><button class='secondary' name='action' value='hide'>Hide from User Panel</button></form>")
        clear=(f"<form method='post'><input type='hidden' name='user_id' value='{x['user_id']}'><button class='danger' name='action' value='clear'>Clear Record / Unban</button></form>" if x['status']=='Flagged' else '<span class="ok">Cleared / Unbanned</span>')
        body+=f'<section class="card"><h2>{html.escape(player_name)}</h2><p>Email: {html.escape(x["email"] or "—")}</p><p>Game / Player UID: <b>{html.escape(x["reported_uid"] or "—")}</b></p><p>Reason: {html.escape(x["reason"] or "")}</p><p>Status: {html.escape(x["status"] or "") } · Public: {"Published" if x["public_visible"] else "Hidden"}</p>{video}{evidence}<p class="muted">Marked by {html.escape(x["marked_by"] or "Admin")} · {html.escape(x["updated_at"] or "")}</p><div class="row">{publish}{clear}</div></section>'
    return shell('Hacker Records','hacker_records',body)

@app.route('/payments',methods=['GET','POST'])
def payments():
    r=need_login()
    if r:return r
    c=db()
    if request.method=='POST':
        rid=request.form.get('registration_id',''); action=request.form.get('action')
        try:
            row=c.execute('SELECT r.*,t.title FROM registrations r JOIN tournaments t ON t.id=r.tournament_id WHERE r.id=?',(int(rid),)).fetchone()
            if row:
                if action=='verify':c.execute("UPDATE registrations SET payment_status='Verified',registration_status='Confirmed' WHERE id=?",(int(rid),));flash('Payment को manually Verified mark किया। पहले UTR/payment statement मिलाएँ।')
                elif action=='reject':c.execute("UPDATE registrations SET payment_status='Rejected',registration_status='Rejected' WHERE id=?",(int(rid),));flash('Payment rejected mark हुआ।')
                c.commit()
        except (ValueError,sqlite3.Error):c.rollback();flash('Action पूरा नहीं हुआ।')
        return redirect(url_for('payments'))
    rows=c.execute('SELECT r.*,u.email,u.username,t.title,t.entry_fee,t.game FROM registrations r JOIN users u ON u.id=r.user_id JOIN tournaments t ON t.id=r.tournament_id ORDER BY r.id DESC').fetchall()
    body='<h1>Payments & UTR Review</h1><p class="muted">UTR का format payment proof नहीं है। अपने UPI/bank statement में वास्तविक credit मिलाने के बाद ही Verify दबाएँ।</p><div class="tablewrap"><table><tr><th>Player</th><th>Tournament</th><th>Amount</th><th>UTR</th><th>Status</th><th>Review</th></tr>'
    for x in rows:
        body+=f'''<tr><td>{x['username'] or 'Player'}<br><small>{x['email']}</small></td><td>{x['title']}<br><small>{x['game']}</small></td><td>₹{x['entry_fee']}</td><td>{x['utr'] or 'Not submitted'}</td><td><span class="pill">{x['payment_status']}</span></td><td><div class="row"><form method="post" onsubmit="return confirm('Only verify after matching actual bank/UPI credit. Continue?')"><input type="hidden" name="registration_id" value="{x['id']}"><input type="hidden" name="action" value="verify"><button>Verify</button></form><form method="post" onsubmit="return confirm('Reject this payment submission?')"><input type="hidden" name="registration_id" value="{x['id']}"><input type="hidden" name="action" value="reject"><button class="danger">Reject</button></form></div></td></tr>'''
    body+='</table></div>'
    return shell('Payments','payments',body)

@app.route('/results',methods=['GET','POST'])
def results():
    r=need_login()
    if r:return r
    c=db()
    if request.method=='POST':
        action=request.form.get('action','')
        if action=='add_scoreboard':
            try:
                tid=int(request.form.get('tournament_id','0'))
                tournament=c.execute('SELECT id,title FROM tournaments WHERE id=?',(tid,)).fetchone()
                if not tournament:
                    flash('पहले सही tournament चुनें।')
                    return redirect(url_for('results'))
                # Replace the saved scoreboard for this tournament, so corrections don't create duplicates.
                entries=[]
                for i in range(1,13):
                    name=request.form.get(f'player_name_{i}','').strip()[:100]
                    team=request.form.get(f'team_name_{i}','').strip()[:100]
                    kills_raw=request.form.get(f'kills_{i}','0').strip()
                    score_raw=request.form.get(f'score_{i}','0').strip()
                    if not name:
                        continue
                    try:
                        kills=max(0,min(9999,int(kills_raw or 0)))
                        score=max(0,min(999999,int(score_raw or 0)))
                    except ValueError:
                        flash(f'Player {i} के Kills और Score में केवल संख्या लिखें।')
                        return redirect(url_for('results'))
                    entries.append((tid,name,team,kills,score,i))
                if not entries:
                    flash('कम से कम एक खिलाड़ी का नाम भरें।')
                    return redirect(url_for('results'))
                c.execute('DELETE FROM tournament_results WHERE tournament_id=?',(tid,))
                c.executemany('INSERT INTO tournament_results(tournament_id,player_name,team_name,kills,score,position) VALUES(?,?,?,?,?,?)',entries)
                c.commit()
                flash(f'{tournament["title"]}: {len(entries)} खिलाड़ियों का रिज़ल्ट सेव हो गया। User Panel के Result/Leaderboard में दिखेगा।')
            except (ValueError,sqlite3.Error) as e:
                c.rollback(); flash('रिज़ल्ट सेव नहीं हुआ: '+str(e))
            return redirect(url_for('results'))
        try:
            rid=int(request.form.get('registration_id','0')); action=request.form.get('action',''); row=c.execute('SELECT r.*,t.prize_pool,t.title FROM registrations r JOIN tournaments t ON t.id=r.tournament_id WHERE r.id=?',(rid,)).fetchone()
            if not row:flash('Registration नहीं मिला।')
            elif action=='winner':
                if row['payment_status']!='Verified':flash('Winner घोषित करने से पहले payment/registration verify करें।')
                else:
                    c.execute("UPDATE registrations SET winner_status='Winner' WHERE id=?",(rid,));c.execute("INSERT INTO admin_notifications(user_id,message) VALUES(?,?)",(row['user_id'],f"बधाई हो! आप {row['title']} के विजेता बने हैं। घोषित reward ₹{row['prize_pool']} है। Payout admin confirmation के अधीन है।"));c.commit();flash('Winner set हुआ और app notification record बना। SMS/push अपने-आप नहीं भेजा जाता।')
            elif action=='payout':c.execute("UPDATE registrations SET payout_status='Paid' WHERE id=?",(rid,));c.commit();flash('Payout को Paid mark किया। वास्तविक transfer अलग से करना और verify करना होगा।')
        except (ValueError,sqlite3.Error) as e:c.rollback();flash('Update नहीं हुआ: '+str(e))
        return redirect(url_for('results'))
    tournaments=c.execute('SELECT id,title,game FROM tournaments ORDER BY id DESC').fetchall()
    saved=c.execute('SELECT tr.*,t.title,t.game FROM tournament_results tr JOIN tournaments t ON t.id=tr.tournament_id ORDER BY tr.tournament_id DESC,tr.position ASC').fetchall()
    rows=c.execute("SELECT r.*,u.email,u.username,t.title,t.prize_pool,t.game FROM registrations r JOIN users u ON u.id=r.user_id JOIN tournaments t ON t.id=r.tournament_id WHERE r.payment_status='Verified' ORDER BY r.id DESC").fetchall()
    opts=''.join(f'<option value="{t["id"]}">{t["game"]} — {t["title"]}</option>' for t in tournaments)
    body='''<div class="row between"><div><h1>Results & Rewards</h1><p class="muted">12 खिलाड़ियों तक के kills, score, team और position भरें। सेव करने पर User Panel के Result/Leaderboard में दिखाई देगा।</p></div><a class="btn" href="#add-result">＋ Add Result</a></div>
    <section class="card" id="add-result"><h2>＋ Add Result / Scoreboard</h2><form method="post"><input type="hidden" name="action" value="add_scoreboard"><label>Tournament</label><select name="tournament_id" required>'''+opts+'''</select><p class="muted">पहली तीन positions पर 🥇🥈🥉 अपने-आप दिखेंगे। खाली खिलाड़ी छोड़ सकते हैं। दोबारा सेव करने पर उसी tournament का पुराना scoreboard बदल जाएगा।</p><div class="tablewrap"><table><tr><th>Position</th><th>Player Name</th><th>Team Name</th><th>Kills</th><th>Score</th></tr>'''
    medals={1:'🥇 1st',2:'🥈 2nd',3:'🥉 3rd'}
    for i in range(1,13):
        pos=medals.get(i,f'{i}th')
        body+=f'''<tr><td><b>{pos}</b></td><td><input name="player_name_{i}" placeholder="Player {i}" maxlength="100"></td><td><input name="team_name_{i}" placeholder="Team"></td><td><input name="kills_{i}" type="number" min="0" max="9999" value="0"></td><td><input name="score_{i}" type="number" min="0" max="999999" value="0"></td></tr>'''
    body+='''</table></div><button type="submit">💾 Save Result</button></form></section>
    <h2>Published Scoreboards</h2><div class="tablewrap"><table><tr><th>Position</th><th>Player</th><th>Team</th><th>Tournament</th><th>Kills</th><th>Score</th></tr>'''
    for x in saved:
        medal=medals.get(x['position'],f"{x['position']}th")
        body+=f'''<tr><td><b>{medal}</b></td><td>{html.escape(x['player_name'])}</td><td>{html.escape(x['team_name'] or '—')}</td><td>{html.escape(x['title'])}<br><small>{html.escape(x['game'])}</small></td><td>{x['kills']}</td><td>{x['score']}</td></tr>'''
    if not saved: body+='<tr><td colspan="6" class="muted">अभी कोई scoreboard publish नहीं हुआ। ऊपर Add Result से जोड़ें।</td></tr>'
    body+='</table></div><h2>Verified Registration Winners & Payouts</h2><div class="tablewrap"><table><tr><th>Player</th><th>Tournament</th><th>Reward</th><th>Winner</th><th>Payout</th><th>Actions</th></tr>'
    for x in rows:body+=f'''<tr><td>{html.escape(x['username'] or 'Player')}<br><small>{html.escape(x['email'])}</small></td><td>{html.escape(x['title'])}<br><small>{html.escape(x['game'])}</small></td><td>₹{x['prize_pool']}</td><td>{html.escape(x['winner_status'] or 'Not set')}</td><td>{html.escape(x['payout_status'])}</td><td><div class="row"><form method="post"><input type="hidden" name="registration_id" value="{x['id']}"><input type="hidden" name="action" value="winner"><button>Set Winner</button></form><form method="post" onsubmit="return confirm('Mark payout paid only after transfer?')"><input type="hidden" name="registration_id" value="{x['id']}"><input type="hidden" name="action" value="payout"><button class="secondary">Mark Paid</button></form></div></td></tr>'''
    body+='</table></div>'
    return shell('Results','results',body)

@app.route('/banners',methods=['GET','POST'])
def banners():
    r=need_login()
    if r:return r
    c=db()
    if request.method=='POST':
        action=request.form.get('action','save')
        try:
            if action=='delete':
                c.execute('DELETE FROM banners WHERE id=?',(int(request.form.get('id','0')),)); c.commit(); flash('Banner हटाया गया।')
            else:
                title=request.form.get('title','').strip()[:120]
                link=request.form.get('link_url','').strip()[:500]
                img=request.form.get('image_url','').strip()
                f=request.files.get('banner_file')
                if f and f.filename:
                    ext=Path(f.filename).suffix.lower()
                    if ext not in ('.png','.jpg','.jpeg','.webp'): raise ValueError('Banner PNG/JPG/WEBP होना चाहिए।')
                    name='banner_'+secrets.token_hex(10)+ext; f.save(UPLOADS/name); img='/uploads/'+name
                if not img: raise ValueError('Banner URL डालें या image upload करें।')
                c.execute('INSERT INTO banners(title,image_url,link_url,active) VALUES(?,?,?,1)',(title,img,link or '/tournaments')); c.commit(); flash('Banner save हो गया। Home page पर दिखेगा।')
        except (ValueError,sqlite3.Error) as e: c.rollback(); flash('Banner save नहीं हुआ: '+str(e))
        return redirect(url_for('banners'))
    rows=c.execute('SELECT * FROM banners ORDER BY id DESC').fetchall()
    table=''.join(f"<tr><td>{html.escape(x['title'] or 'Banner')}</td><td><img src='{html.escape(x['image_url'])}' alt='banner' style='width:140px;height:70px;object-fit:cover;border-radius:8px'></td><td>{'Active' if x['active'] else 'Hidden'}</td><td><form method='post'><input type='hidden' name='action' value='delete'><input type='hidden' name='id' value='{x['id']}'><button class='danger'>Delete</button></form></td></tr>" for x in rows) or '<tr><td colspan="4">अभी कोई banner नहीं है।</td></tr>'
    body=f'''<h1>Banners</h1><p class="muted">यहाँ upload किए गए banners Home page के अंदर fit होकर दिखेंगे।</p><section class="card"><h2>Add Banner</h2><form method="post" enctype="multipart/form-data"><label>Banner title</label><input name="title" maxlength="120" placeholder="Tournament announcement"><label>Image URL (optional)</label><input name="image_url" placeholder="https://.../banner.jpg"><label>Or upload banner</label><input type="file" name="banner_file" accept="image/png,image/jpeg,image/webp"><label>Link URL (optional)</label><input name="link_url" placeholder="/tournaments"><button>Save Banner</button></form></section><h2>Saved Banners</h2><div class="tablewrap"><table><tr><th>Title</th><th>Preview</th><th>Status</th><th>Action</th></tr>{table}</table></div>'''
    return shell('Banners','banners',body)

@app.route('/support-chat',methods=['GET','POST'])
def support_chat():
    r=need_login()
    if r:return r
    c=db()
    if request.method=='POST':
        uid=request.form.get('user_id','').strip(); msg=request.form.get('message','').strip()[:2000]
        try:
            uid=int(uid)
            user=c.execute('SELECT id,username,email FROM users WHERE id=?',(uid,)).fetchone()
            if user and msg:
                c.execute("INSERT INTO support_messages(user_id,sender_role,sender_id,message) VALUES(?,'admin',?,?)",(uid,session.get('admin_id'),msg))
                c.execute('INSERT INTO user_notifications(user_id,message) VALUES(?,?)',(uid,'Vortex Arena Admin ने आपके support chat का जवाब दिया।'))
                c.commit(); flash('Admin reply भेज दिया गया।')
            else: flash('Player और message चुनें।')
        except (ValueError,sqlite3.Error): c.rollback(); flash('Message भेजा नहीं जा सका।')
        return redirect(url_for('support_chat',user_id=uid))
    users=c.execute("SELECT u.id,u.username,u.email,MAX(m.id) last_id,SUM(CASE WHEN m.sender_role='user' AND m.seen=0 THEN 1 ELSE 0 END) unread FROM users u LEFT JOIN support_messages m ON m.user_id=u.id GROUP BY u.id ORDER BY COALESCE(MAX(m.id),0) DESC,u.id DESC").fetchall()
    selected=request.args.get('user_id','')
    if not selected and users: selected=str(users[0]['id'])
    try: selected_id=int(selected)
    except (ValueError,TypeError): selected_id=0
    chosen=c.execute('SELECT id,username,email FROM users WHERE id=?',(selected_id,)).fetchone() if selected_id else None
    msgs=[]
    if chosen:
        c.execute("UPDATE support_messages SET seen=1 WHERE user_id=? AND sender_role='user'",(selected_id,)); c.commit()
        msgs=c.execute('SELECT * FROM support_messages WHERE user_id=? ORDER BY id DESC LIMIT 100',(selected_id,)).fetchall()
    listing=''.join(f"<a class='card' style='display:block;margin:8px 0' href='{url_for('support_chat',user_id=x['id'])}'><b>{html.escape(x['username'] or 'Player')}</b><br><small>{html.escape(x['email'])}</small><br><span class='pill'>{int(x['unread'] or 0)} unread</span></a>" for x in users) or '<p class="muted">अभी कोई player नहीं है।</p>'
    chat=''
    if chosen:
        chat=f"<h2>Chat with {html.escape(chosen['username'] or chosen['email'])}</h2><div class='card' style='max-height:55vh;overflow:auto'>"+''.join(f"<div style='padding:10px;margin:8px 0;border-radius:10px;background:{'#10294b' if m['sender_role']=='admin' else '#19143b'}'><b>{'Admin' if m['sender_role']=='admin' else 'Player'}</b><p>{html.escape(m['message'])}</p><small>{html.escape(m['created_at'])}</small></div>" for m in reversed(msgs))+"</div>"+f"<form method='post'><input type='hidden' name='user_id' value='{selected_id}'><label>Reply</label><textarea name='message' required maxlength='2000' placeholder='Write a reply to this player'></textarea><button>Send Reply</button></form>"
    empty_chat="<div class='card'>किसी player को चुनें।</div>"
    body=f"<h1>Admin Chat</h1><p class='muted'>Player messages from User Panel appear here. Replies are shown in the same player chat.</p><div class='two'><section><h2>Players</h2>{listing}</section><section>{chat or empty_chat}</section></div>"
    return shell('Admin Chat','support_chat',body)

@app.route('/settings',methods=['GET','POST'])
def settings():
    r=need_login()
    if r:return r
    if request.method=='POST':
        old=request.form.get('old_password',''); new=request.form.get('new_password',''); confirm=request.form.get('confirm_password',''); row=db().execute('SELECT * FROM admin_accounts WHERE id=?',(session['admin_id'],)).fetchone()
        if not check_password_hash(row['password_hash'],old):flash('Current password सही नहीं है।')
        elif len(new)<10:flash('नया पासवर्ड कम से कम 10 characters का रखें।')
        elif new!=confirm:flash('नए पासवर्ड match नहीं हुए।')
        else:db().execute('UPDATE admin_accounts SET password_hash=? WHERE id=?',(generate_password_hash(new),session['admin_id']));db().commit();flash('Admin password बदल गया।')
        return redirect(url_for('settings'))
    body='''<h1>Settings & Security</h1><div class="two"><section class="card"><h2>Change Admin Password</h2><form method="post"><label>Current password</label><input type="password" name="old_password" required><label>New password (10+ characters)</label><input type="password" name="new_password" minlength="10" required><label>Confirm new password</label><input type="password" name="confirm_password" minlength="10" required><button>Update Password</button></form></section><section class="card"><h2>Shared Database</h2><p class="muted">Database file:</p><code>vortex_arena_users.db</code><p class="muted">इस Python file को user app के उसी folder में रखें। दोनों apps को एक ही SQLite database दिखेगा। पहले backup लें और public internet पर बिना production security के expose न करें।</p><p class="muted">First-run login: <b>admin</b> / <b>ChangeMe-123!</b>. तुरंत password बदलें।</p></section></div>'''
    return shell('Settings','settings',body)


@app.route('/pops-reports', methods=['GET','POST'])
def pops_reports_admin():
    r=need_login()
    if r:return r
    with connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS pops_reports(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,category TEXT NOT NULL,details TEXT NOT NULL,evidence_url TEXT DEFAULT '',status TEXT DEFAULT 'Sent to Host',created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        cols=[x['name'] for x in c.execute('PRAGMA table_info(pops_reports)').fetchall()]
        for col,definition in [('reporter_uid',"TEXT DEFAULT ''"),('reported_uid',"TEXT DEFAULT ''"),('reported_name',"TEXT DEFAULT ''"),('video_path',"TEXT DEFAULT ''"),('admin_note',"TEXT DEFAULT ''")]:
            if col not in cols: c.execute(f'ALTER TABLE pops_reports ADD COLUMN {col} {definition}')
        if request.method=='POST':
            rid=request.form.get('report_id','').strip(); action=request.form.get('action','status')
            if rid.isdigit() and action=='mark_hacker':
                report=c.execute('SELECT * FROM pops_reports WHERE id=?',(int(rid),)).fetchone()
                if report:
                    uid_value=(report['reported_uid'] or '').strip()
                    target=c.execute("""SELECT * FROM users WHERE lower(COALESCE(game_uid,''))=lower(?)
                        OR lower(COALESCE(player_uid,''))=lower(?) OR lower(COALESCE(arena_uid,''))=lower(?) LIMIT 1""",(uid_value,uid_value,uid_value)).fetchone()
                    if target:
                        name=(report['reported_name'] or target['username'] or 'Player')
                        reason=(report['details'] or report['category'] or 'Admin reviewed report')[:500]
                        c.execute("""INSERT INTO hacker_records(user_id,status,reason,marked_by,player_name,reported_uid,video_path,evidence_url,public_visible)
                            VALUES(?,'Flagged',?,?,?,?,?,?,0)
                            ON CONFLICT(user_id) DO UPDATE SET status='Flagged',reason=excluded.reason,marked_by=excluded.marked_by,
                            player_name=excluded.player_name,reported_uid=excluded.reported_uid,
                            video_path=CASE WHEN excluded.video_path!='' THEN excluded.video_path ELSE hacker_records.video_path END,
                            evidence_url=excluded.evidence_url,updated_at=CURRENT_TIMESTAMP""",
                            (target['id'],reason,session.get('admin_name','Admin'),name,uid_value,report['video_path'] or '',report['evidence_url'] or ''))
                        c.execute("UPDATE pops_reports SET status='Under review' WHERE id=?",(int(rid),))
                        c.execute('INSERT INTO admin_audit(admin_name,action,details) VALUES(?,?,?)',(session.get('admin_name','Admin'),'POPS → Hacker Record',f'report_id={rid}; user_id={target["id"]}; uid={uid_value}'))
                        c.commit(); flash('Hacker Record बनाया गया और matched account auto-banned है। Public दिखाने के लिए Hacker Records में Publish करें।')
                    else:
                        flash('यह UID किसी registered account से match नहीं हुआ। Report evidence सुरक्षित है; auto-ban नहीं लगाया गया।')
                return redirect(url_for('pops_reports_admin'))
            status=request.form.get('status','Under review'); note=request.form.get('admin_note','').strip()[:1000]
            if rid.isdigit() and status in ('Sent to Host','Under review','Resolved','Rejected with evidence'):
                c.execute('UPDATE pops_reports SET status=?,admin_note=? WHERE id=?',(status,note,int(rid))); c.commit(); flash('POPS report status updated.')
                return redirect(url_for('pops_reports_admin'))
        rows=c.execute('SELECT p.*,u.username,u.email FROM pops_reports p LEFT JOIN users u ON u.id=p.user_id ORDER BY p.id DESC').fetchall()
    body='<h1>POPS Reports / Host Review</h1><p>Review submitted name, UID and video before creating a Hacker Record. A report is not automatically a confirmed finding.</p>'
    for x in rows:
        video=(f'<video controls preload="metadata" style="width:100%;max-height:340px;border-radius:10px;background:#020611"><source src="{html.escape(x["video_path"])}"></video><p><a class="btn secondary" href="{html.escape(x["video_path"])}" target="_blank">Open video evidence</a></p>' if x["video_path"] else '<p class="muted">No uploaded video</p>')
        mark_form=f"<form method='post'><input type='hidden' name='report_id' value='{x['id']}'><button class='danger' name='action' value='mark_hacker'>Create Hacker Record + Ban matched UID</button></form>"
        body+=f'<section class="card"><b>Report #{x["id"]} · {html.escape(x["category"])}</b><p>Submitted by: {html.escape(x["username"] or x["email"] or str(x["user_id"]))}</p><p>Reporter UID: <b>{html.escape(x["reporter_uid"] or "—")}</b></p><p>Reported player: <b>{html.escape(x["reported_name"] or "Name not supplied")}</b> · Reported UID: <b>{html.escape(x["reported_uid"] or "—")}</b></p><p>Details: {html.escape(x["details"])}</p>{video}<p>Evidence link: {html.escape(x["evidence_url"] or "Not supplied")}</p><p>Status: <span class="pill">{html.escape(x["status"])}</span></p>{mark_form}<form method="post"><input type="hidden" name="report_id" value="{x["id"]}"><input type="hidden" name="action" value="status"><label>Review status</label><select name="status"><option>Sent to Host</option><option>Under review</option><option>Resolved</option><option>Rejected with evidence</option></select><label>Admin / Host review note</label><textarea name="admin_note" maxlength="1000" placeholder="क्या verify हुआ, कारण और अगला कदम लिखें">{html.escape(x["admin_note"] or "")}</textarea><button>Save review</button></form></section>'
    return shell('POPS Reports','pops_reports',body)

@app.route('/challenges', methods=['GET','POST'])
def manage_challenges():
    r=need_login()
    if r:return r
    with connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS arena_challenges(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL,description TEXT DEFAULT '',game TEXT DEFAULT 'All games',starts_at TEXT DEFAULT '',ends_at TEXT DEFAULT '',active INTEGER DEFAULT 1,created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        if request.method=='POST':
            action=request.form.get('action','create')
            if action=='toggle':
                cid=request.form.get('id','')
                if cid.isdigit(): c.execute('UPDATE arena_challenges SET active=CASE active WHEN 1 THEN 0 ELSE 1 END WHERE id=?',(int(cid),)); c.commit()
            else:
                title=request.form.get('title','').strip()[:120]; desc=request.form.get('description','').strip()[:1000]; game=request.form.get('game','All games')[:80]
                if title: c.execute('INSERT INTO arena_challenges(title,description,game) VALUES(?,?,?)',(title,desc,game)); c.commit(); flash('Challenge created.')
            return redirect(url_for('manage_challenges'))
        c.execute("CREATE TABLE IF NOT EXISTS challenge_entries(id INTEGER PRIMARY KEY AUTOINCREMENT,challenge_id INTEGER NOT NULL,user_id INTEGER NOT NULL,player_name TEXT NOT NULL,game_uid TEXT NOT NULL,player_card_id TEXT DEFAULT '',created_at TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(challenge_id,user_id))")
        rows=c.execute('SELECT * FROM arena_challenges ORDER BY id DESC').fetchall()
        participants=c.execute('SELECT e.*,u.username,u.email,ch.title challenge_title FROM challenge_entries e LEFT JOIN users u ON u.id=e.user_id LEFT JOIN arena_challenges ch ON ch.id=e.challenge_id ORDER BY e.id DESC').fetchall()
    active_count=sum(1 for x in rows if int(x['active'] or 0)); inactive_count=len(rows)-active_count
    body=f'<h1>Challenge Management</h1><section class="grid"><div class="stat">Total Challenges<strong>{len(rows)}</strong></div><div class="stat">Active<strong>{active_count}</strong></div><div class="stat">Inactive<strong>{inactive_count}</strong></div></section><section class="card"><b>Challenge Status Graph</b><div style="display:flex;gap:8px;align-items:end;height:90px;margin-top:14px"><div title="Active" style="width:45%;height:{max(8,active_count*20)}px;background:linear-gradient(#29d6ff,#3b54ff);border-radius:8px 8px 0 0"></div><div title="Inactive" style="width:45%;height:{max(8,inactive_count*20)}px;background:linear-gradient(#a56aff,#6520c9);border-radius:8px 8px 0 0"></div></div><small>Active: {active_count} · Inactive: {inactive_count}</small></section><section class="card"><form method="post"><label>Challenge title</label><input name="title" required maxlength="120"><label>Description</label><textarea name="description" maxlength="1000"></textarea><label>Game</label><select name="game"><option>All games</option><option>Free Fire</option><option>BGMI</option><option>Roblox</option><option>Minecraft</option><option>Call of Duty Mobile</option></select><button>Create Challenge</button></form></section>' 
    for x in rows: body+=f'<section class="card"><b>{html.escape(x["title"])}</b><p>{html.escape(x["description"] or "")}</p><p>{html.escape(x["game"])} · {"Active" if x["active"] else "Inactive"}</p><form method="post"><input type="hidden" name="action" value="toggle"><input type="hidden" name="id" value="{x["id"]}"><button>Toggle active</button></form></section>'
    body+='<h2>Challenge Participants</h2><p class="muted">Users join directly; entries are visible here without manual approval.</p>'
    if participants:
        body+='<div class="tablewrap"><table><tr><th>Challenge</th><th>Player</th><th>Game UID</th><th>Player Card</th><th>Joined</th></tr>'
        for e in participants:
            body+=f'<tr><td>{html.escape(e["challenge_title"] or "Challenge removed")}</td><td>{html.escape(e["player_name"])}<br><small>{html.escape(e["username"] or e["email"] or "")}</small></td><td>{html.escape(e["game_uid"])}</td><td>{html.escape(e["player_card_id"] or "—")}</td><td>{html.escape(e["created_at"])}</td></tr>'
        body+='</table></div>'
    else: body+='<section class="card">अभी किसी user ने challenge join नहीं किया।</section>'
    return shell('Challenges','manage_challenges',body)

init_db()
def open_browser():time.sleep(1.2);webbrowser.open('http://127.0.0.1:8083')

@app.route('/visitors')
def visitors():
    r=need_login()
    if r:return r
    c=db()
    total=c.execute('SELECT COUNT(*) FROM site_visits').fetchone()[0]
    unique=c.execute('SELECT COUNT(DISTINCT visitor_key) FROM site_visits').fetchone()[0]
    recent=c.execute('SELECT path,visited_at FROM site_visits ORDER BY id DESC LIMIT 100').fetchall()
    rows=''.join(f"<tr><td>{html.escape(x['path'])}</td><td>{html.escape(x['visited_at'] or '')}</td></tr>" for x in recent) or '<tr><td colspan=2>No visits recorded yet</td></tr>'
    body=f"<section class='hero'><h1>Website Visitors</h1><p class='muted'>Page visits are counted without requiring sign-up. Counts begin after this update is deployed.</p></section><div class='grid'><div class='stat'>Total page visits<strong>{total}</strong></div><div class='stat'>Unique browser keys<strong>{unique}</strong></div></div><div class='tablewrap'><table><tr><th>Page</th><th>Time (server)</th></tr>{rows}</table></div>"
    return shell('Website Visitors','visitors',body)

@app.route('/shop-manager', methods=['GET','POST'])
def shop_manager():
    r=need_login()
    if r: return r
    with connect() as c:
        # Additive tables/columns only; never delete existing user or tournament data.
        cols=[x[1] for x in c.execute('PRAGMA table_info(users)').fetchall()]
        for col,definition in [('coins','INTEGER DEFAULT 0'),('diamonds','INTEGER DEFAULT 0')]:
            if cols and col not in cols: c.execute(f'ALTER TABLE users ADD COLUMN {col} {definition}')
        c.execute("CREATE TABLE IF NOT EXISTS spin_rewards(id INTEGER PRIMARY KEY AUTOINCREMENT,label TEXT NOT NULL,reward_type TEXT NOT NULL,amount INTEGER DEFAULT 0,weight INTEGER DEFAULT 1,active INTEGER DEFAULT 1)")
        c.execute("CREATE TABLE IF NOT EXISTS shop_items(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,item_type TEXT DEFAULT 'Cosmetic',description TEXT DEFAULT '',image_url TEXT DEFAULT '',price INTEGER DEFAULT 0,currency TEXT DEFAULT 'Points',duration_days INTEGER DEFAULT 0,stock INTEGER DEFAULT -1,active INTEGER DEFAULT 1,created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        if c.execute('SELECT COUNT(*) FROM spin_rewards').fetchone()[0]==0:
            c.executemany('INSERT INTO spin_rewards(label,reward_type,amount,weight,active) VALUES(?,?,?,?,1)', [('10 Diamonds','diamonds',10,25),('25 Diamonds','diamonds',25,10),('100 Diamonds','diamonds',100,3),('1,000 Points','points',1000,8),('50 Coins','coins',50,20),('Better luck next time','nothing',0,29)])
        if request.method=='POST':
            action=request.form.get('action','')
            if action=='add_reward':
                label=request.form.get('label','').strip(); typ=request.form.get('reward_type','coins'); amount=max(0,int(request.form.get('amount',0) or 0)); weight=max(1,int(request.form.get('weight',1) or 1))
                if label and typ in ('coins','diamonds','points','nothing'):
                    c.execute('INSERT INTO spin_rewards(label,reward_type,amount,weight,active) VALUES(?,?,?,?,1)',(label,typ,amount,weight)); flash('Spin reward जोड़ा गया।')
                else: flash('इनाम का नाम और प्रकार सही भरें।')
            elif action=='toggle_reward':
                rid=int(request.form.get('id',0)); c.execute('UPDATE spin_rewards SET active=CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?',(rid,)); flash('Reward की स्थिति सेव हो गई।')
            elif action=='delete_reward':
                rid=int(request.form.get('id',0)); c.execute('UPDATE spin_rewards SET active=0 WHERE id=?',(rid,)); flash('Reward हटाया नहीं गया; उसे Hidden कर दिया गया है।')
            elif action=='add_item':
                name=request.form.get('name','').strip(); typ=request.form.get('item_type','Player Card'); desc=request.form.get('description','').strip(); image=request.form.get('image_url','').strip(); price=max(0,int(request.form.get('price',0) or 0)); currency=request.form.get('currency','Points'); stock=int(request.form.get('stock',-1) or -1)
                if name and currency in ('Points','Coins','Diamonds'):
                    c.execute('INSERT INTO shop_items(name,item_type,description,image_url,price,currency,stock,active) VALUES(?,?,?,?,?,?,?,1)',(name,typ,desc,image,price,currency,stock)); flash('Shop item जोड़ा गया।')
                else: flash('Item का नाम और currency सही भरें।')
            elif action=='toggle_item':
                c.execute('UPDATE shop_items SET active=CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?',(int(request.form.get('id',0)),)); flash('Shop item की स्थिति सेव हो गई।')
        rewards=c.execute('SELECT * FROM spin_rewards ORDER BY id DESC').fetchall()
        items=c.execute('SELECT * FROM shop_items ORDER BY id DESC').fetchall()
    body="""<section class="panel"><h2>Lucky Spin Rewards</h2><p>नाम, reward type, amount और weight सेट करें। Weight जितना बड़ा होगा, chance उतना ज्यादा होगा।</p><form method="post" class="form"><input type="hidden" name="action" value="add_reward"><input name="label" placeholder="Reward name (जैसे 100 Diamonds)" required><select name="reward_type"><option value="coins">Coins</option><option value="diamonds">Diamonds</option><option value="points">Points</option><option value="nothing">No reward</option></select><input type="number" name="amount" min="0" value="10" placeholder="Amount"><input type="number" name="weight" min="1" value="10" placeholder="Weight"><button>Add Reward</button></form><div class="tablewrap"><table><tr><th>Name</th><th>Type</th><th>Amount</th><th>Weight</th><th>Status</th><th>Action</th></tr>{% for x in rewards %}<tr><td>{{x['label']}}</td><td>{{x['reward_type']}}</td><td>{{x['amount']}}</td><td>{{x['weight']}}</td><td>{{'Active' if x['active'] else 'Hidden'}}</td><td><form method="post"><input type="hidden" name="id" value="{{x['id']}}"><button name="action" value="toggle_reward">Show / Hide</button> <button name="action" value="delete_reward" onclick="return confirm('Hide this reward? It will be saved.')">Hide (Keep Saved)</button></form></td></tr>{% endfor %}</table></div></section><section class="panel"><h2>Shop Items</h2><form method="post" class="form"><input type="hidden" name="action" value="add_item"><input name="name" placeholder="Item name" required><input name="item_type" placeholder="Type (Player Card, Frame, Banner)"><input name="description" placeholder="Description"><input name="image_url" placeholder="Image URL"><input type="number" name="price" min="0" value="0"><select name="currency"><option>Points</option><option>Coins</option><option>Diamonds</option></select><input type="number" name="stock" value="-1" placeholder="Stock (-1 unlimited)"><button>Add Shop Item</button></form><div class="tablewrap"><table><tr><th>Name</th><th>Type</th><th>Price</th><th>Currency</th><th>Stock</th><th>Status</th><th>Action</th></tr>{% for x in items %}<tr><td>{{x['name']}}</td><td>{{x['item_type']}}</td><td>{{x['price']}}</td><td>{{x['currency']}}</td><td>{{x['stock']}}</td><td>{{'Active' if x['active'] else 'Hidden'}}</td><td><form method="post"><input type="hidden" name="id" value="{{x['id']}}"><button name="action" value="toggle_item">Toggle</button></form></td></tr>{% endfor %}</table></div></section>"""
    return shell('Shop & Lucky Spin Manager','shop-manager',render_template_string(body,rewards=rewards,items=items))

if __name__=='__main__':
    print('\nVORTEX ARENA ADMIN PANEL')
    print('Open: http://127.0.0.1:8083')
    print('First login: admin / ChangeMe-123!  (change password in Settings immediately)')
    print('Database:',DB)
    threading.Thread(target=open_browser,daemon=True).start()
    app.run(host='127.0.0.1',port=8083,debug=False)
