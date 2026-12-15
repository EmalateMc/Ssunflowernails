import datetime
import time
import sqlite3
from flask import request, session, abort, redirect, render_template, flash, jsonify


def install_changes(app, db, csrf, cutoff, start_time, available, valid_day, today, enqueue, calendar_url, management_url, tz, hours, booking_min_day=None):
    def allowed(b, c):
        return b['status'] in ('pending','confirmed') and start_time(b) > time.time() and start_time(b)-time.time() >= cutoff(c)*3600

    @app.after_request
    def privacy(response):
        if request.path.startswith('/mi-reserva/'):
            response.headers['Cache-Control'] = 'no-store'
            response.headers['Referrer-Policy'] = 'no-referrer'
            response.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return response

    @app.route('/mi-reserva/<token>', methods=['GET','POST'])
    def customer_manage(token):
        with db() as c:
            if request.method == 'POST': c.execute('BEGIN IMMEDIATE')
            b = c.execute('SELECT * FROM bookings WHERE manage_token=?',(token,)).fetchone()
            if not b: abort(404)
            pending = c.execute("SELECT * FROM change_requests WHERE booking_id=? AND status='pending'",(b['id'],)).fetchone()
            if request.method == 'POST':
                if not allowed(b,c) or pending:
                    flash('No se puede enviar otra solicitud en este momento.')
                    return redirect('/mi-reserva/'+token)
                kind=request.form.get('kind'); day=request.form.get('day',''); hour=request.form.get('hour',''); reason=request.form.get('reason','').strip()[:180]
                if kind not in ('change','cancel'): abort(400)
                if kind=='change' and hour not in available(day, connection=c):
                    flash('El horario solicitado no está disponible o no cumple la anticipación mínima de dos días calendario.'); return redirect('/mi-reserva/'+token)
                if kind=='cancel': day=hour=None
                rid=c.execute('INSERT INTO change_requests(booking_id,kind,day,hour,reason,created) VALUES(?,?,?,?,?,?)',(b['id'],kind,day,hour,reason,time.time())).lastrowid
                extra=('Nuevo horario solicitado: '+day+' '+hour+'. ' if kind=='change' else '')+reason
                enqueue(c,b,kind+'_requested',request_id=rid,extra=extra)
                flash('Solicitud enviada. Tu cita original se mantiene hasta que la administradora responda.')
                return redirect('/mi-reserva/'+token)
            last=c.execute('SELECT * FROM change_requests WHERE booking_id=? ORDER BY id DESC LIMIT 1',(b['id'],)).fetchone()
            return render_template('mi_reserva.html',b=b,pending=pending,last=last,allowed=allowed(b,c),cutoff_hours=cutoff(c),today=(booking_min_day() if booking_min_day else today()).isoformat(),maximum=(today()+datetime.timedelta(days=90)).isoformat())

    @app.post('/gestion-admin/solicitudes')
    def decide_request():
        if not session.get('admin'): abort(403)
        action=request.form.get('action')
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            if action=='policy':
                try: value=int(request.form.get('hours',''))
                except ValueError: abort(400)
                if not 0<=value<=168: abort(400)
                c.execute("DELETE FROM settings WHERE key LIKE 'cutoff:%'")
                c.execute('INSERT INTO settings(key) VALUES(?)',('cutoff:'+str(value),))
                flash('Política actualizada.'); return redirect('/gestion-admin')
            if action not in ('approve','reject'): abort(400)
            r=c.execute("SELECT * FROM change_requests WHERE id=? AND status='pending'",(request.form.get('id'),)).fetchone()
            if not r: abort(404)
            b=c.execute('SELECT * FROM bookings WHERE id=?',(r['booking_id'],)).fetchone()
            if not b: abort(404)
            reason=request.form.get('reason','').strip()[:180]
            if action=='reject':
                c.execute("UPDATE change_requests SET status='rejected',decision=? WHERE id=?",(reason,r['id']))
                enqueue(c,b,'request_rejected',request_id=r['id'],extra=reason)
            elif r['kind']=='change':
                if start_time(b)<=time.time() or r['hour'] not in available(r['day'], connection=c):
                    flash('El horario ya no está disponible, no cumple la anticipación mínima de dos días calendario o la cita ya pasó. Rechaza la solicitud para mantener la reserva.'); return redirect('/gestion-admin')
                c.execute('UPDATE bookings SET day=?,hour=? WHERE id=?',(r['day'],r['hour'],b['id']))
                updated=c.execute('SELECT * FROM bookings WHERE id=?',(b['id'],)).fetchone()
                c.execute("UPDATE notification_queue SET state='skipped' WHERE booking_id=? AND state='pending' AND (event='reminder' OR event LIKE 'reminder:%' OR event='new' OR event='confirmed')",(b['id'],))
                enqueue(c,updated,'change_approved',request_id=r['id'],extra=reason)
                if updated['status']=='confirmed' and start_time(updated)-time.time()>=86400:
                    enqueue(c,updated,'reminder',owner=False,due=start_time(updated)-86400,request_id=r['id'])
                c.execute("UPDATE change_requests SET status='approved',decision=? WHERE id=?",(reason,r['id']))
            else:
                c.execute("UPDATE notification_queue SET state='skipped' WHERE booking_id=? AND state='pending'",(b['id'],))
                enqueue(c,b,'cancelled',request_id=r['id'],extra=reason)
                c.execute("UPDATE change_requests SET status='approved',decision=? WHERE id=?",(reason,r['id']))
                c.execute('DELETE FROM bookings WHERE id=?',(b['id'],))
            flash('Solicitud procesada. Notificación de WhatsApp en cola.')
        return redirect('/gestion-admin')
