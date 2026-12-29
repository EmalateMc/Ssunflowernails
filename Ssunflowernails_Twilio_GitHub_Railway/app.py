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
 
NORMAL_HOURS = [
 '09:00',
 '11:00',
 '13:00',
 '15:00',
 '17:00',
 '19:00'
]

WEEKLY_HOURS = {
 0: NORMAL_HOURS,  #Lunes
 1: NORMAL_HOURS,  #Martes
 2: ['17:30', '19:30'],  #Miercoles
 3: ['17:30', '19:30'],  #Jueves
 4: ['17:30', '19:30'],  #Viernes
 5: ['10:00', '13:00'],  #Sabado
 6: []             # Domingo: cerrado
}

HOURS = sorted({
 hour
 for hours in WEEKLY_HOURS.values()
 for hour in hours
})
 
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
    for name, definition in [('status', "TEXT DEFAULT 'pending'"), ('consent', 'INTEGER DEFAULT 0'), ('receipt', 'TEXT'), ('references_json', "TEXT DEFAULT '[]'"), ('manage_token', 'TEXT')]:
        if name not in columns:
            c.execute(f'ALTER TABLE bookings ADD COLUMN {name} {definition}')
    c.execute("""CREATE TABLE IF NOT EXISTS notification_queue (
        id INTEGER PRIMARY KEY, booking_id INTEGER, event TEXT, channel TEXT,
        recipient TEXT, body TEXT, calendar TEXT, due REAL, state TEXT DEFAULT 'pending',
        attempts INTEGER DEFAULT 0, UNIQUE(booking_id,event,channel,recipient))""")

with db() as c:
    if 'provider_sid' not in {r[1] for r in c.execute('PRAGMA table_info(notification_queue)')}:
        c.execute('ALTER TABLE notification_queue ADD COLUMN provider_sid TEXT')
    for row in c.execute('SELECT id FROM bookings WHERE manage_token IS NULL').fetchall():
        c.execute('UPDATE bookings SET manage_token=? WHERE id=?',(secrets.token_urlsafe(32),row['id']))
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS booking_manage_token ON bookings(manage_token)')
    c.execute("""CREATE TABLE IF NOT EXISTS change_requests (
        id INTEGER PRIMARY KEY, booking_id INTEGER NOT NULL, kind TEXT NOT NULL,
        day TEXT, hour TEXT, reason TEXT, status TEXT DEFAULT 'pending',
        decision TEXT DEFAULT '', created REAL NOT NULL)""")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_open_request ON change_requests(booking_id) WHERE status='pending'")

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

WEEKLY = DATA / 'weekly_uploads'
WEEKLY.mkdir(exist_ok=True)
with db() as c:
    c.execute('CREATE TABLE IF NOT EXISTS weekly_photos (id INTEGER PRIMARY KEY, file TEXT UNIQUE NOT NULL, week TEXT NOT NULL)')

def current_week():
    d = datetime.datetime.now(CHILE_TZ).date()
    return (d - datetime.timedelta(days=d.weekday())).isoformat()

def cleanup_weekly():
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        for row in c.execute('SELECT id, file FROM weekly_photos WHERE week < ?', (current_week(),)).fetchall():
            (WEEKLY / row['file']).unlink(missing_ok=True)
            c.execute('DELETE FROM weekly_photos WHERE id=?', (row['id'],))

@app.get('/weekly-gallery/<filename>')
def weekly_file(filename):
    with db() as c:
        if not c.execute('SELECT 1 FROM weekly_photos WHERE file=? AND week=?', (filename, current_week())).fetchone():
            abort(404)
    response = send_from_directory(WEEKLY, filename, max_age=0)
    response.headers['Cache-Control'] = 'no-store'
    return response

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
 
 
# Anticipación por días calendario, según la fecha local de Chile.
BOOKING_NOTICE_DAYS = 2


def booking_min_day():
    return today() + datetime.timedelta(days=BOOKING_NOTICE_DAYS)


def has_booking_notice(day):
    try:
        return datetime.date.fromisoformat(day) >= booking_min_day()
    except (ValueError, TypeError):
        return False


def available(d, connection=None):
    if not valid_day(d) or not has_booking_notice(d):
        return []

 # Identificar el día de la semana
    date = datetime.date.fromisoformat(d)
    weekday = date.weekday()
 
 # Obtener horarios según el día
    daily_hours = WEEKLY_HOURS.get(weekday, [])

    # Reutilizar la transacción de escritura cuando se confirma una cita.
    if connection is None:
        c = db()
    else:
        c = connection
    try:
        used = {r[0] for r in c.execute(
            'SELECT hour FROM bookings WHERE day=? UNION SELECT hour FROM blocked WHERE day=?', (d, d))}
        existing = c.execute('SELECT hour FROM bookings WHERE day=?', (d,)).fetchall()
    finally:
        if connection is None:
            c.close()

    # Evitar superposición con reservas anteriores
    def overlaps(hour):

        start = datetime.datetime.fromisoformat(
            d + 'T' + hour
        )

        end = start + datetime.timedelta(hours=2)

        for booking in existing:

            other_start = datetime.datetime.fromisoformat(
                d + 'T' + booking['hour']
            )

            other_end = other_start + datetime.timedelta(
                hours=2
            )

            if start < other_end and other_start < end:
                return True

        return False

    # Mostrar horarios disponibles
    return [
        h for h in daily_hours

        if h not in used

        and not overlaps(h)

        and has_booking_notice(d)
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

def management_url(b):
    domain = os.getenv('PUBLIC_BASE_URL') or ('https://' + os.environ['RAILWAY_PUBLIC_DOMAIN'] if os.getenv('RAILWAY_PUBLIC_DOMAIN') else 'http://127.0.0.1:5000')
    return domain.rstrip('/') + '/mi-reserva/' + b['manage_token']

app.jinja_env.globals['management_url'] = management_url

def cutoff(c):
    row = c.execute("SELECT key FROM settings WHERE key LIKE 'cutoff:%'").fetchone()
    return int(row[0].split(':')[1]) if row else 24

def start_time(b):
    return datetime.datetime.fromisoformat(b['day']+'T'+b['hour']).replace(tzinfo=CHILE_TZ).timestamp()



def normalize_phone(value):
    n = re.sub(r'[\s()+-]', '', value)
    if re.fullmatch(r'9[0-9]{8}', n):
        n = '56' + n
    return n if re.fullmatch(r'569[0-9]{8}', n) else ''


def enqueue(c, b, event, owner=True, client=True, due=None, request_id=None, extra=""):
    kind = event.split(":")[0]
    labels = {'new': 'Solicitud recibida (pendiente de confirmación)',
              'confirmed': 'Reserva confirmada', 'cancelled': 'Reserva cancelada',
              'reminder': 'Recordatorio de tu cita', 'change_requested': 'Solicitud de cambio de horario', 'cancel_requested': 'Solicitud de cancelación', 'change_approved': 'Cambio de horario aprobado', 'request_rejected': 'Solicitud rechazada; se conserva tu cita'}
    body = (f"{labels[kind]} - Ssunflowernails. Reserva #{b['id']}. "
            f"Clienta: {b['name'][:80]}. Servicio: {b['service']}. "
            f"Fecha: {b['day']}. Hora: {b['hour']} (Chile).")
    body += ' ' + extra[:100] if extra else ''
    calendar = calendar_url(b) if kind not in ('cancelled','cancel_requested') else 'https://calendar.google.com/'
    if kind == 'cancelled':
        body += ' Si guardaste la cita en tu calendario, elimínala manualmente.'
    if kind == 'change_approved':
        body += ' Actualiza o elimina la cita anterior de tu calendario.'
    if kind not in ('cancelled',):
        body = body[:max(0, 670-len(management_url(b)))] + ' Gestiona tu reserva: ' + management_url(b)
    if request_id is not None:
        event = kind + ':' + str(request_id)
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


from twilio_whatsapp import deliver, NotReady, SendError

def notification_worker():
    next_cleanup = 0
    while True:
        if time.monotonic() >= next_cleanup:
            try:
                cleanup_weekly()
            except Exception:
                app.logger.exception('Error al limpiar diseños semanales')
            next_cleanup = time.monotonic() + 60
        try:
            with db() as c:
                c.execute("UPDATE notification_queue SET state='skipped' WHERE (event='reminder' OR event LIKE 'reminder:%') AND state='pending' AND booking_id NOT IN (SELECT id FROM bookings WHERE status='confirmed')")
                jobs = c.execute("SELECT * FROM notification_queue WHERE channel='wa' AND state='pending' AND due<=? ORDER BY id LIMIT 30",(time.time(),)).fetchall()
            for j in jobs:
                with db() as c:
                    if j['event'].split(':')[0]=='reminder':
                        b=c.execute('SELECT * FROM bookings WHERE id=? AND status=?',(j['booking_id'],'confirmed')).fetchone()
                        if not b or datetime.datetime.fromisoformat(b['day']+'T'+b['hour']).replace(tzinfo=CHILE_TZ).timestamp() <= time.time():
                            c.execute("UPDATE notification_queue SET state='skipped' WHERE id=?",(j['id'],)); continue
                    if not c.execute("SELECT 1 FROM notification_queue WHERE id=? AND state='pending'",(j['id'],)).fetchone(): continue
                try:
                    message_sid=deliver(j)
                    with db() as c:
                        c.execute("UPDATE notification_queue SET state=?,due=?,provider_sid=? WHERE id=?",('sent',time.time()+300,message_sid,j['id']))
                except NotReady:
                    with db() as c:
                        c.execute("UPDATE notification_queue SET due=? WHERE id=?",(time.time()+300,j['id']))
                except Exception as exc:
                    app.logger.warning('Error de notificación %s: %s',j['id'],str(exc) if isinstance(exc,SendError) else type(exc).__name__)
                    with db() as c:
                        c.execute("UPDATE notification_queue SET attempts=attempts+1,due=?,state=? WHERE id=?",(time.time()+300,'failed' if j['attempts']>=4 else 'pending',j['id']))
        except Exception:
            app.logger.exception('Error del trabajador de notificaciones')
        time.sleep(3)

with db() as c:
    c.execute("""CREATE TABLE IF NOT EXISTS reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
        comment TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','published','hidden')),
        created REAL NOT NULL
    )""")
    c.execute('CREATE INDEX IF NOT EXISTS reviews_status_created ON reviews(status, created)')

# OPINIONES DE CLIENTAS

@app.post('/reviews')
def submit_review():
    def finish(message):
        session['review_message'] = message
        return redirect('/#opiniones')

    if request.form.get('website', '').strip():
        return finish('No se pudo enviar la opinión.')
    name = request.form.get('review_name', '').strip()
    comment = request.form.get('review_comment', '').strip()
    rating = request.form.get('rating', '')
    if not (1 <= len(name) <= 60 and 10 <= len(comment) <= 800 and rating in ('1','2','3','4','5')):
        return finish('Completa el nombre, la calificación y un comentario de 10 a 800 caracteres.')
    if request.form.get('publish_consent') != 'yes':
        return finish('Debes autorizar la publicación de tu nombre y opinión.')
    now = time.time()
    if now - session.get('last_review', 0) < 120:
        return finish('Espera dos minutos antes de enviar otra opinión.')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM reviews WHERE name=? AND comment=? AND created>?', (name, comment, now-86400)).fetchone():
            return finish('Esta opinión ya fue recibida.')
        c.execute('INSERT INTO reviews(name,rating,comment,created) VALUES(?,?,?,?)', (name,int(rating),comment,now))
    session['last_review'] = now
    return finish('¡Gracias por tu opinión! Belén la revisará antes de publicarla.')

@app.post('/gestion-admin/opiniones')
def moderate_review():
    if not session.get('admin'):
        abort(403)
    action = request.form.get('action', '')
    review_id = request.form.get('id', type=int)
    if not review_id or action not in ('publish','hide','delete'):
        abort(400)
    with db() as c:
        if action == 'delete':
            result = c.execute('DELETE FROM reviews WHERE id=?', (review_id,))
        else:
            result = c.execute('UPDATE reviews SET status=? WHERE id=?', ('published' if action == 'publish' else 'hidden', review_id))
        if not result.rowcount:
            abort(404)
    flash('Opinión actualizada correctamente.')
    return redirect('/gestion-admin#admin-opiniones')

# PÁGINA PRINCIPAL
 
@app.get('/')
def home():
    with db() as c:
        weekly = c.execute('SELECT * FROM weekly_photos WHERE week=? ORDER BY id DESC', (current_week(),)).fetchall()
        reviews = c.execute("SELECT name, rating, comment FROM reviews WHERE status='published' ORDER BY created DESC, id DESC").fetchall()
        photos = c.execute(
            'SELECT * FROM photos'
        ).fetchall()
 
    return render_template(
        'home.html',
        services=SERVICES,
        photos=photos, weekly=weekly,
        reviews=reviews, review_message=session.pop('review_message', None),
        today=today().isoformat(),
        booking_min_day=booking_min_day().isoformat(),
        booking_max_day=(today() + datetime.timedelta(days=90)).isoformat(),
 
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
        booking_calendar=session.pop("booking_calendar", None), booking_manage=session.pop("booking_manage", None)
    )
 
# CONSULTAR HORARIOS
 
@app.get('/slots')
def slots():
    response = jsonify(available(request.args.get('day', '')))
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Booking-Min-Day'] = booking_min_day().isoformat()
    response.headers['X-Booking-Max-Day'] = (today() + datetime.timedelta(days=90)).isoformat()
    return response
 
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
    return redirect('/gestion-admin#admin-fotos' if request.path == '/manage' and session.get('admin') else '/#agenda')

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
    b['manage_token'] = secrets.token_urlsafe(32)
    b['consent'] = int(request.form.get('consent') == 'yes')
    if not has_booking_notice(b['day']):
        flash('Debes reservar con al menos dos días calendario de anticipación.')
        return redirect('/#agenda')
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
 
            # Revalidar bajo el bloqueo de escritura, después de cargar archivos.
            if b['hour'] not in available(b['day'], connection=c):
                raise sqlite3.IntegrityError()

            b['id'] = c.execute(
                """
                INSERT INTO bookings (
                    id, day, hour, name, phone,
                    email, service, notes, consent, receipt, references_json, manage_token
                )
                VALUES (
                    (SELECT MAX(COALESCE((SELECT MAX(id) FROM bookings),0), COALESCE((SELECT MAX(booking_id) FROM notification_queue),0))+1), :day, :hour, :name, :phone,
                    :email, :service, :notes, :consent, :receipt, :references_json, :manage_token
                )
                """,
                b
            ).lastrowid
            enqueue(c, b, "new")
 
    except sqlite3.IntegrityError:
        for f in saved: (PRIVATE / f).unlink(missing_ok=True)
        flash('El horario ya no está disponible o no cumple la anticipación mínima de dos días calendario.')
        return redirect('/#agenda')
 
    session['booking_calendar'] = calendar_url(b)
    session['booking_manage'] = management_url(b)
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
 
            reviews=c.execute("SELECT * FROM reviews ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'published' THEN 1 ELSE 2 END, created DESC, id DESC").fetchall(),
            bookings=c.execute(
                'SELECT * FROM bookings ORDER BY day, hour'
            ).fetchall(),
 
            photos=c.execute(
                'SELECT * FROM photos ORDER BY id DESC'
            ).fetchall(),
            weekly=c.execute('SELECT * FROM weekly_photos WHERE week=? ORDER BY id DESC', (current_week(),)).fetchall(),
 
            blocks=c.execute(
                'SELECT * FROM blocked ORDER BY day, hour'
            ).fetchall(),
 
            hours=HOURS, cutoff_hours=cutoff(c), requests=c.execute("SELECT r.*, b.name, b.day AS old_day, b.hour AS old_hour FROM change_requests r LEFT JOIN bookings b ON b.id=r.booking_id WHERE r.status='pending' ORDER BY r.created").fetchall()
        )
 
# ADMINISTRAR RESERVAS Y FOTOGRAFÍAS
 
@app.post('/manage')
def manage():
 
    if not session.get('admin'):
        abort(403)
 
    action = request.form.get('action')
 
    with db() as c:
 
        # SUBIR FOTOGRAFÍAS
 
        if action in ('upload', 'upload_weekly'):
            from PIL import Image, ImageOps
            files = [f for f in request.files.getlist('photo') if f.filename]
            if not 1 <= len(files) <= 5:
                flash('Selecciona entre 1 y 5 fotografías.')
                return redirect('/gestion-admin#admin-fotos')
            weekly_upload = action == 'upload_weekly'
            folder = WEEKLY if weekly_upload else GALLERY
            week = current_week()
            saved = []
            try:
                c.execute('BEGIN IMMEDIATE')
                for f in files:
                    f.stream.seek(0, 2)
                    if f.stream.tell() > 8 * 1024 * 1024:
                        raise ValueError('Archivo demasiado grande')
                    f.stream.seek(0)
                    with Image.open(f.stream) as im:
                        if im.format not in ('JPEG', 'PNG', 'WEBP') or im.width * im.height > 25_000_000:
                            raise ValueError('Formato o resolución inválidos')
                        im = ImageOps.exif_transpose(im)
                        im.thumbnail((1600, 1600))
                        filename = secrets.token_hex(16) + '.webp'
                        saved.append(filename)
                        im.convert('RGB').save(folder / filename, 'WEBP', quality=85)
                    if weekly_upload:
                        c.execute('INSERT INTO weekly_photos(file,week) VALUES(?,?)', (filename, week))
                    else:
                        c.execute('INSERT INTO photos(file) VALUES(?)', (filename,))
                c.commit()
                flash('Fotografías publicadas correctamente.')
            except Exception:
                c.rollback()
                for filename in saved:
                    (folder / filename).unlink(missing_ok=True)
                flash('No se pudieron subir las fotografías. Usa JPG, PNG o WEBP de hasta 8 MB cada una; máximo 32 MB por solicitud.')
            return redirect('/gestion-admin#admin-fotos')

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
                    c.execute("UPDATE change_requests SET status='closed' WHERE booking_id=? AND status='pending'",(b['id'],))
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
 
        elif action in ('deletephoto', 'deleteweekly'):
            table = 'weekly_photos' if action == 'deleteweekly' else 'photos'
            folder = WEEKLY if action == 'deleteweekly' else GALLERY
            c.execute('BEGIN IMMEDIATE')
            row = c.execute(f'SELECT file FROM {table} WHERE id=?', (request.form['id'],)).fetchone()
            if row:
                (folder / row['file']).unlink(missing_ok=True)
                c.execute(f'DELETE FROM {table} WHERE id=?', (request.form['id'],))
            c.commit()
            return redirect('/gestion-admin#admin-fotos')
 
        # CERRAR SESIÓN
 
        elif action == 'logout':
            session.clear()
 
    return redirect('/gestion-admin')
 
# INICIAR SERVIDOR
 
from booking_changes import install_changes
install_changes(app, db, csrf, cutoff, start_time, available, valid_day, today, enqueue, calendar_url, management_url, CHILE_TZ, HOURS, booking_min_day=booking_min_day)
from conexiones import install
install(app, db)

if __name__ == '__main__':
    threading.Thread(target=notification_worker, daemon=True).start()
    app.run(
        host='127.0.0.1',
        port=5000,
        debug=False
    )
