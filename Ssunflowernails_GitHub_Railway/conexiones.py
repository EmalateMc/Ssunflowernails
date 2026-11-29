import os, json, secrets, base64, urllib.request, urllib.parse, time
from pathlib import Path
from flask import request, session, abort, redirect, render_template, flash
from dotenv import set_key

ROOT=Path(__file__).resolve().parent
ENV=Path(os.getenv('RAILWAY_VOLUME_MOUNT_PATH') or os.getenv('DATA_DIR') or ROOT)/'.env'
def api(url, data=None, token=None, form=False):
    headers={}
    if token: headers['Authorization']='Bearer '+token
    if data is not None:
        headers['Content-Type']='application/x-www-form-urlencoded' if form else 'application/json'
        data=(urllib.parse.urlencode(data) if form else json.dumps(data)).encode()
    with urllib.request.urlopen(urllib.request.Request(url,data=data,headers=headers),timeout=20) as r:
        return json.load(r)
def save(**values):
    for k,v in values.items():
        set_key(str(ENV),k,str(v)); os.chmod(ENV, 0o600); os.environ[k]=str(v)
def install(app):
    @app.before_request
    def private_connections():
        if request.path.startswith('/gestion-admin/conexiones') and not session.get('admin'): abort(403)
    @app.get('/gestion-admin/conexiones')
    def connections():
        return render_template('conexiones.html',meta_ready=all(os.getenv(k) for k in ('META_APP_ID','META_APP_SECRET','META_CONFIG_ID','WA_API_VERSION')),meta_connected=bool(os.getenv('WA_TOKEN') and os.getenv('WA_PHONE_ID')),app_id=os.getenv('META_APP_ID',''),config_id=os.getenv('META_CONFIG_ID',''),version=os.getenv('WA_API_VERSION',''))
    @app.post('/gestion-admin/conexiones/meta')
    def meta_callback():
        try:
            root='https://graph.facebook.com/'+os.environ['WA_API_VERSION']
            r=api(root+'/oauth/access_token?'+urllib.parse.urlencode(dict(client_id=os.environ['META_APP_ID'],client_secret=os.environ['META_APP_SECRET'],code=request.form['code'])))
            token=r['access_token']; phone=request.form['phone']; waba=request.form['waba']
            if not phone.isdigit() or not waba.isdigit(): raise ValueError()
            numbers=api(root+'/'+waba+'/phone_numbers',token=token)
            if not any(x['id']==phone for x in numbers['data']): raise ValueError()
            save(WA_TOKEN=token,WA_PHONE_ID=phone,WA_WABA_ID=waba); flash('Cuenta Meta vinculada. Verifica registro del número y plantillas antes de enviar.')
        except Exception: flash('No se completó la conexión Meta. Verifica permisos, número y configuración de Embedded Signup.')
        return redirect('/gestion-admin/conexiones')
