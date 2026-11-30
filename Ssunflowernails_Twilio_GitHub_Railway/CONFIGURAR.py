from pathlib import Path
from getpass import getpass
from secrets import token_urlsafe
from dotenv import dotenv_values, set_key
import webbrowser

p = Path(__file__).resolve().parent / '.env'
if not p.exists():
    p.write_bytes(p.with_name('.env.example').read_bytes())

def put(key, value):
    set_key(str(p), key, value, quote_mode='always')

def ask(key, label, default='', secret=False):
    old = dotenv_values(p).get(key) or ''
    if old:
        return
    value = (getpass(label + ': ') if secret else input(label + (f' [{default}]' if default else '') + ': ')).strip() or default
    if value:
        put(key, value.replace(' ', '') if key == 'SMTP_PASSWORD' else value)

print('Configuracion de Ssunflowernails. Enter para omitir un dato pendiente.')
put('OWNER_WA', '56994691277')
if not dotenv_values(p).get('SECRET_KEY'):
    put('SECRET_KEY', token_urlsafe(48))
ask('ADMIN_PASSWORD', 'Crea una clave de administrador', secret=True)
print('Configura Twilio en Railway o en .env. Consulta CONFIGURAR_NOTIFICACIONES.txt.')
