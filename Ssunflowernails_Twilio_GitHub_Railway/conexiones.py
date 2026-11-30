import os
from flask import session, abort, redirect, render_template, flash
from twilio_whatsapp import settings, test_send, NotReady, SendError

def install(app, db):
    @app.get('/gestion-admin/conexiones')
    def connections():
        if not session.get('admin'): abort(403)
        try: settings(); ready=True
        except NotReady: ready=False
        with db() as c:
            counts=dict(c.execute('SELECT state, COUNT(*) FROM notification_queue WHERE channel=\'wa\' GROUP BY state').fetchall())
        return render_template('conexiones.html', ready=ready, mode=os.getenv('TWILIO_MODE','trial'), counts=counts)
    @app.post('/gestion-admin/conexiones/prueba')
    def connection_test():
        if not session.get('admin'): abort(403)
        try:
            sid=test_send(); flash('Twilio aceptó el mensaje de prueba. Confirma recepción en el celular y en Messaging Logs.')
        except (NotReady,SendError) as e: flash(str(e))
        return redirect('/gestion-admin/conexiones')
