import os
import threading
bind = '0.0.0.0:' + os.getenv('PORT', '8000')
workers = 1
threads = 4
timeout = 120
# No registrar URLs privadas de gestión de reservas.
accesslog = None
errorlog = '-'
def post_worker_init(worker):
    from app import notification_worker
    threading.Thread(target=notification_worker, daemon=True).start()
