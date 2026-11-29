import os
import sqlite3
import secrets
import datetime
import json
import urllib.request
from urllib.parse import urlencode
import re
import threading
import time
 
from functools import wraps
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from flask import (
    Flask, request, render_template, redirect,
    session, abort, flash, jsonify, send_from_directory
)
from pathlib import Path
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
 
ROOT = Path(__file__).resolve().parent
PRODUCTION = bool(os.getenv('RAILWAY_ENVIRONMENT') or os.getenv('RAILWAY_PROJECT_ID'))
if PRODUCTION and not os.getenv('RAILWAY_VOLUME_MOUNT_PATH'):
    raise RuntimeError('Adjunta un volumen persistente antes de iniciar.')
DATA = Path(os.getenv('RAILWAY_VOLUME_MOUNT_PATH') or os.getenv('DATA_DIR') or ROOT)
DATA.mkdir(parents=True, exist_ok=True)
load_dotenv(ROOT / '.env')
if DATA != ROOT:
    load_dotenv(DATA / '.env')
if PRODUCTION and (len(os.getenv('SECRET_KEY', '')) < 32 or len(os.getenv('ADMIN_PASSWORD', '')) < 12):
    raise RuntimeError('Configura SECRET_KEY (32+ caracteres) y ADMIN_PASSWORD (12+ caracteres).')
# CONFIGURACIÓN DE LA APLICACIÓN
 
app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY') or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=PRODUCTION)
app.config['MAX_CONTENT_LENGTH'] = 32 * 1024 * 1024
 
# ZONA HORARIA DE CHILE
 
try:
    CHILE_TZ = ZoneInfo('America/Santiago')
except ZoneInfoNotFoundError:
    raise SystemExit(
        "Falta instalar tzdata. Ejecuta: python -m pip install tzdata"
    )
 
# SERVICIOS Y PRECIOS
 
SERVICES = {
    'Semipermanentes': 10000,
    'Builder Gel': 17000,
    'Manicura': 8000,
    'Base Rubber': 15000,
    'Softgel': 20000,
    'Polygel': 22000,
    'Retiro + servicio propio': 3000,
    'Retiro Softgel/Polygel': 6000,
    'Retiro permanente': 4000
}
 
# HORARIOS DE ATENCIÓN
 
HOURS = [
    h.strip()
    for h in os.getenv(
        'HOURS',
        '09:00,11:00,13:00,15:00,17:00,19:00'
    ).split(',')
    if h.strip()
]
 
# BASE DE DATOS
 
def db():
    connection = sqlite3.connect(DATA / 'agenda.db', timeout=20)
    connection.row_factory = sqlite3.Row
    return connection
 
 
with db() as c:
    c.executescript("""
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY,
            day TEXT,
            hour TEXT,
            name TEXT,
            phone TEXT,
            email TEXT,
            service TEXT,
            notes TEXT,
            UNIQUE(day, hour)
        );
 
        CREATE TABLE IF NOT EXISTS photos (
            id INTEGER PRIMARY KEY,
            file TEXT
        );
 
        CREATE TABLE IF NOT EXISTS blocked (
            day TEXT,
            hour TEXT,
            UNIQUE(day, hour)
        );
    """)
 
with db() as c:
    columns = {r[1] for r in c.execute('PRAGMA table_info(bookings)')}
    for name, definition in [('status', "TEXT DEFAULT 'pending'"), ('consent', 'INTEGER DEFAULT 0'), ('receipt', 'TEXT'), ('references_json', "TEXT DEFAULT '[]'")]:
        if name not in columns:
            c.execute(f'ALTER TABLE bookings ADD COLUMN {name} {definition}')
    c.execute("""CREATE TABLE IF NOT EXISTS notification_queue (
        id INTEGER PRIMARY KEY, booking_id INTEGER, event TEXT, channel TEXT,
        recipient TEXT, body TEXT, calendar TEXT, due REAL, state TEXT DEFAULT 'pending',
        attempts INTEGER DEFAULT 0, UNIQUE(booking_id,event,channel,recipient))""")

GALLERY = DATA / 'gallery_uploads'
GALLERY.mkdir(exist_ok=True)
PRIVATE = DATA / 'private_uploads'
# Seed only public gallery metadata, never reservations.
with db() as c:
    c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY)')
    if not c.execute("SELECT 1 FROM settings WHERE key='gallery_seeded'").fetchone():
        if not c.execute('SELECT 1 FROM photos LIMIT 1').fetchone():
            for filename in json.loads((ROOT / 'gallery_seed.json').read_text()):
                c.execute('INSERT INTO photos(file) VALUES(?)', (filename,))
        c.execute("INSERT INTO settings VALUES('gallery_seeded')")

@app.get('/gallery/<filename>')
def gallery_file(filename):
    if (GALLERY / filename).is_file() and Path(filename).name == filename:
        return send_from_directory(GALLERY, filename)
    return send_from_directory(ROOT / 'static' / 'uploads', filename)

@app.get('/health')
def health():
    with db() as c:
        c.execute('SELECT 1').fetchone()
    return 'ok', 200
PRIVATE.mkdir(exist_ok=True)
with db() as c:
    c.execute("UPDATE notification_queue SET state='skipped' WHERE channel='email' AND state='pending'")
 
# FECHAS Y DISPONIBILIDAD
 
def today():
    return datetime.datetime.now(CHILE_TZ).date()
 
 
def valid_day(d):
    try:
        return (
            today()
<= datetime.date.fromisoformat(d)
<= today() + datetime.timedelta(days=90)
        )
    except ValueError:
        return False
 
 
def available(d):
    if not valid_day(d):
        return []
 
    with db() as c:
        used = {
            r[0]
            for r in c.execute(
                """
                SELECT hour FROM bookings WHERE day=?
                UNION
                SELECT hour FROM blocked WHERE day=?
                """,
                (d, d)
            )
        }
 
    now = datetime.datetime.now(CHILE_TZ)
 
    return [
        h for h in HOURS
        if h not in used
        and (
            d != today().isoformat()
            or h > now.strftime('%H:%M')
        )
    ]
 
# SEGURIDAD DE FORMULARIOS
 
def csrf():
    if not session.get('csrf'):
        session['csrf'] = secrets.token_hex(24)
 
    return session['csrf']
 
 
app.jinja_env.globals['csrf'] = csrf
 
 
@app.before_request
def protect():
    if request.method == 'POST':
        if not secrets.compare_digest(
            request.form.get('csrf', ''),
            csrf()
        ):
            abort(400)
 
# NOTIFICACIONES AUTOMÁTICAS
 
def calendar_url(b):
    start = datetime.datetime.fromisoformat(b['day'] + 'T' + b['hour']).replace(tzinfo=CHILE_TZ)
    end = start + datetime.timedelta(hours=2)
    fmt = lambda d: d.astimezone(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    return 'https://calendar.google.com/calendar/render?' + urlencode({
        'action': 'TEMPLATE', 'text': 'Ssunflowernails - ' + b['service'],
        'dates': fmt(start) + '/' + fmt(end), 'ctz': 'America/Santiago',
        'details': 'Reserva #' + str(b['id']) + ' - ' + b['name'],
    })

app.jinja_env.globals['calendar_url'] = calendar_url


def normalize_phone(value):
    n = re.sub(r'[\s()+-]', '', value)
    if re.fullmatch(r'9[0-9]{8}', n):
        n = '56' + n
    return n if re.fullmatch(r'569[0-9]{8}', n) else ''


def enqueue(c, b, event, owner=True, client=True, due=None):
    labels = {'new': 'Solicitud recibida (pendiente de confirmación)',
              'confirmed': 'Reserva confirmada', 'cancelled': 'Reserva cancelada',
              'reminder': 'Recordatorio de tu cita'}
    body = (f"{labels[event]} - Ssunflowernails. Reserva #{b['id']}. "
            f"Clienta: {b['name']}. Servicio: {b['service']}. "
            f"Fecha: {b['day']}. Hora: {b['hour']} (Chile).")
    calendar = calendar_url(b) if event != 'cancelled' else 'https://calendar.google.com/'
    if event == 'cancelled':
        body += ' Si guardaste la cita en tu calendario, elimínala manualmente.'
    targets = []
    if owner:
        targets += [('wa', normalize_phone(os.getenv('OWNER_WA','')))]
    if client and b['consent']:
        targets += [('wa', b['phone'])]
    for channel, recipient in targets:
        if recipient:
            c.execute("""INSERT OR IGNORE INTO notification_queue
                (booking_id,event,channel,recipient,body,calendar,due) VALUES (?,?,?,?,?,?,?)""",
                (b['id'],event,channel,recipient,body,calendar,due if due is not None else time.time()))


def deliver(j):
    if j['channel'] != 'wa':
        return False
    template = os.getenv('WA_TEMPLATE_' + j['event'].upper())
    if not template or not all(os.getenv(k) for k in ('WA_API_VERSION','WA_PHONE_ID','WA_TOKEN')):
        return False
    payload = {'messaging_product':'whatsapp','to':j['recipient'],'type':'template',
        'template':{'name':template,'language':{'code':os.getenv('WA_LANGUAGE','es')},
        'components':[{'type':'body','parameters':[{'type':'text','text':' '.join(j['body'].split())[:700]},
        {'type':'text','text':j['calendar']}]}]}}
    url = 'https://graph.facebook.com/' + os.environ['WA_API_VERSION'] + '/' + os.environ['WA_PHONE_ID'] + '/messages'
    req = urllib.request.Request(url,data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+os.environ['WA_TOKEN'],'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=12):
        pass
    return True


def notification_worker():
    while True:
        try:
            with db() as c:
                c.execute("UPDATE notification_queue SET state='skipped' WHERE event='reminder' AND state='pending' AND booking_id NOT IN (SELECT id FROM bookings WHERE status='confirmed')")
                jobs = c.execute("SELECT * FROM notification_queue WHERE channel='wa' AND state='pending' AND due<=? ORDER BY id LIMIT 30",(time.time(),)).fetchall()
            for j in jobs:
                with db() as c:
                    if j['event']=='reminder':
                        b=c.execute('SELECT * FROM bookings WHERE id=? AND status=?',(j['booking_id'],'confirmed')).fetchone()
                        if not b or datetime.datetime.fromisoformat(b['day']+'T'+b['hour']).replace(tzinfo=CHILE_TZ).timestamp() <= time.time():
                            c.execute("UPDATE notification_queue SET state='skipped' WHERE id=?",(j['id'],)); continue
                    if not c.execute("SELECT 1 FROM notification_queue WHERE id=? AND state='pending'",(j['id'],)).fetchone(): continue
                try:
                    ok=deliver(j)
                    with db() as c:
                        c.execute("UPDATE notification_queue SET state=?,due=? WHERE id=?",('sent' if ok else 'pending',time.time()+300,j['id']))
                except Exception:
                    app.logger.exception('Error de notificación %s',j['id'])
                    with db() as c:
                        c.execute("UPDATE notification_queue SET attempts=attempts+1,due=?,state=? WHERE id=?",(time.time()+300,'failed' if j['attempts']>=4 else 'pending',j['id']))
        except Exception:
            app.logger.exception('Error del trabajador de notificaciones')
        time.sleep(3)

# PÁGINA PRINCIPAL
 
@app.get('/')
def home():
    with db() as c:
        photos = c.execute(
            'SELECT * FROM photos'
        ).fetchall()
 
    return render_template(
        'home.html',
        services=SERVICES,
        photos=photos,
        today=today().isoformat(),
 
        name=os.getenv(
            'STUDIO_NAME',
            'Ssunflowernails'
        ),
 
        about=os.getenv(
            'ABOUT',
            'Soy Belén Alejandra, tengo 21 años, '
            'amo el iced coffee, soy cristiana y amo '
            'el invierno y el otoño. Me encantan los '
            'diseños, los relieves y las uñas french. '
            'Mi sistema favorito es Builder Gel. '
            'Soy perseverante y muy detallista. '
            'Atiendo en Maipú, Santiago.'
        ),
 
        mapurl=os.getenv(
            'MAP_EMBED_URL',
            'https://maps.google.com/maps?q=Rosita%20402'
            '%2C%20Maip%C3%BA%2C%20Santiago%2C%20Chile'
            '&output=embed'
        ),
 
        wa=os.getenv('OWNER_WA', '56994691277'),
        instagram='ssunflowernails',
 
        location=os.getenv(
            'PUBLIC_LOCATION',
            'Rosita 402, Maipú, Santiago'
        ),
 
        hours_configured=bool(HOURS),
        booking_calendar=session.pop("booking_calendar", None)
    )
 
# CONSULTAR HORARIOS
 
@app.get('/slots')
def slots():
    return jsonify(
        available(request.args.get('day', ''))
    )
 
# REGISTRAR RESERVAS
 
def store_attachment(f, allow_pdf=False):
    from PIL import Image
    import io
    if not f or not f.filename:
        raise ValueError('Debes adjuntar el comprobante de abono.')
    data = f.stream.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        raise ValueError('Cada archivo debe pesar como máximo 8 MB.')
    name = secrets.token_hex(24)
    if allow_pdf and data.startswith(b'%PDF-'):
        name += '.pdf'
        (PRIVATE / name).write_bytes(data)
        return name
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ('JPEG', 'PNG', 'WEBP') or im.width * im.height > 25000000:
                raise ValueError()
            im.thumbnail((2000, 2000))
            name += '.webp'
            im.convert('RGB').save(PRIVATE / name, 'WEBP', quality=90)
        return name
    except Exception:
        raise ValueError('Archivo inválido. Usa JPG, PNG, WEBP o PDF para el comprobante.')

@app.errorhandler(413)
def too_large(e):
    flash('Los archivos superan el límite total de 32 MB.')
    return redirect('/#agenda')

@app.get('/gestion-admin/adjuntos/<filename>')
def attachment(filename):
    if not session.get('admin'):
        abort(403)
    if not re.fullmatch(r'[a-f0-9]{48}\.(webp|pdf)', filename):
        abort(404)
    response = send_from_directory(PRIVATE, filename, as_attachment=filename.endswith('.pdf'))
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response

app.jinja_env.filters['decode_refs'] = lambda value: json.loads(value or '[]')

@app.post('/book')
def book():
    b = {
        k: request.form.get(k, '').strip()[:500]
        for k in (
            'day',
            'hour',
            'name',
            'phone',
            'email',
            'service',
            'notes'
        )
    }
 
    if not re.fullmatch(r'[0-9]{8}', b['phone']):
        flash('Ingresa los 8 dígitos de tu celular chileno después de +56 9.')
        return redirect('/#agenda')
    b['phone'] = normalize_phone('569' + b['phone'])
    b['consent'] = int(request.form.get('consent') == 'yes')
    if (
        not all(b[k] for k in ('name', 'phone'))
        or b['service'] not in SERVICES
        or b['hour'] not in available(b['day'])
    ):
        flash('Horario no disponible o datos incompletos.')
        return redirect('/#agenda')
 
    saved = []
    try:
        receipt = store_attachment(request.files.get('receipt'), allow_pdf=True)
        saved.append(receipt)
        refs = [f for f in request.files.getlist('references') if f.filename]
        if len(refs) > 5:
            raise ValueError('Máximo 5 imágenes de referencia.')
        for f in refs:
            saved.append(store_attachment(f))
        b['receipt'] = receipt
        b['references_json'] = json.dumps(saved[1:])
    except ValueError as e:
        for f in saved: (PRIVATE / f).unlink(missing_ok=True)
        flash(str(e))
        return redirect('/#agenda')
    try:
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
 
            blocked = c.execute(
                """
                SELECT 1 FROM blocked
                WHERE day=? AND hour=?
                """,
                (b['day'], b['hour'])
            ).fetchone()
 
            if blocked:
                raise sqlite3.IntegrityError()
 
            b['id'] = c.execute(
                """
                INSERT INTO bookings (
                    id, day, hour, name, phone,
                    email, service, notes, consent, receipt, references_json
                )
                VALUES (
                    (SELECT MAX(COALESCE((SELECT MAX(id) FROM bookings),0), COALESCE((SELECT MAX(booking_id) FROM notification_queue),0))+1), :day, :hour, :name, :phone,
                    :email, :service, :notes, :consent, :receipt, :references_json
                )
                """,
                b
            ).lastrowid
            enqueue(c, b, "new")
 
    except sqlite3.IntegrityError:
        for f in saved: (PRIVATE / f).unlink(missing_ok=True)
        flash('Ese horario ya está ocupado.')
        return redirect('/#agenda')
 
    session['booking_calendar'] = calendar_url(b)
    flash(
        '¡Solicitud registrada, pendiente de confirmación! Tu número de reserva es '
        + str(b['id'])
    )
 
    return redirect('/#agenda')
 
# PANEL DE ADMINISTRACIÓN
 
@app.route('/gestion-admin', methods=['GET', 'POST'])
def admin():
    if request.method == 'POST':
 
        if (
            os.getenv('ADMIN_PASSWORD')
            and secrets.compare_digest(
                request.form.get('password', ''),
                os.environ['ADMIN_PASSWORD']
            )
        ):
            session.clear()
            session['admin'] = True
            return redirect('/gestion-admin')
 
        flash('Acceso incorrecto')
 
    if not session.get('admin'):
        return render_template(
            'admin.html',
            login=True
        )
 
    with db() as c:
        return render_template(
            'admin.html',
 
            bookings=c.execute(
                'SELECT * FROM bookings ORDER BY day, hour'
            ).fetchall(),
 
            photos=c.execute(
                'SELECT * FROM photos'
            ).fetchall(),
 
            blocks=c.execute(
                'SELECT * FROM blocked ORDER BY day, hour'
            ).fetchall(),
 
            hours=HOURS
        )
 
# ADMINISTRAR RESERVAS Y FOTOGRAFÍAS
 
@app.post('/manage')
def manage():
 
    if not session.get('admin'):
        abort(403)
 
    action = request.form.get('action')
 
    with db() as c:
 
        # SUBIR FOTOGRAFÍAS
 
        if action == 'upload':
 
            f = request.files.get('photo')
 
            if not f or not f.filename:
                flash('Selecciona una fotografía.')
                return redirect('/gestion-admin')
 
            ext = secure_filename(
                f.filename
            ).rsplit('.', 1)[-1].lower()
 
            if ext not in ('jpg', 'jpeg', 'png', 'webp'):
                abort(400)
 
            from PIL import Image
 
            try:
                im = Image.open(f.stream)
                im.thumbnail((1600, 1600))
 
                filename = secrets.token_hex(12) + '.webp'
 
                im.convert('RGB').save(
                    GALLERY / filename,
                    'WEBP'
                )
 
                c.execute(
                    'INSERT INTO photos(file) VALUES(?)',
                    (filename,)
                )
 
            except Exception:
                abort(400)
 
        # CANCELAR RESERVA
 
        elif action in ('confirm', 'cancel'):
            c.execute('BEGIN IMMEDIATE')
            b = c.execute('SELECT * FROM bookings WHERE id=?',(request.form['id'],)).fetchone()
            if b:
                if action == 'confirm' and b['status'] == 'pending':
                    start = datetime.datetime.fromisoformat(b['day']+'T'+b['hour']).replace(tzinfo=CHILE_TZ).timestamp()
                    if start > time.time():
                        c.execute("UPDATE bookings SET status='confirmed' WHERE id=?",(b['id'],))
                        enqueue(c,b,'confirmed',owner=False)
                        if start-time.time() >= 86400:
                            enqueue(c,b,'reminder',owner=False,due=start-86400)
                elif action == 'cancel':
                    c.execute("UPDATE notification_queue SET state='skipped' WHERE booking_id=? AND state='pending' AND event!='cancelled'",(b['id'],))
                    enqueue(c,b,'cancelled')
                    c.execute('DELETE FROM bookings WHERE id=?',(b['id'],))

        # BLOQUEAR HORARIO
 
        elif action == 'block':
 
            if (
                valid_day(request.form['day'])
                and request.form['hour'] in HOURS
            ):
                c.execute(
                    'INSERT OR IGNORE INTO blocked VALUES(?,?)',
                    (
                        request.form['day'],
                        request.form['hour']
                    )
                )
 
        # DESBLOQUEAR HORARIO
 
        elif action == 'unblock':
            c.execute(
                'DELETE FROM blocked WHERE day=? AND hour=?',
                (
                    request.form['day'],
                    request.form['hour']
                )
            )
 
        # ELIMINAR FOTOGRAFÍA DE LA GALERÍA
 
        elif action == 'deletephoto':
            c.execute(
                'DELETE FROM photos WHERE id=?',
                (request.form['id'],)
            )
 
        # CERRAR SESIÓN
 
        elif action == 'logout':
            session.clear()
 
    return redirect('/gestion-admin')
 
# INICIAR SERVIDOR
 
from conexiones import install
install(app)

if __name__ == '__main__':
    threading.Thread(target=notification_worker, daemon=True).start()
    app.run(
        host='127.0.0.1',
        port=5000,
        debug=False
    )