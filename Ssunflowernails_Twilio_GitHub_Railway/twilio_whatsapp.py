"""Twilio REST integration; no additional package required."""
import os, re, json, base64, urllib.request, urllib.error
from urllib.parse import urlencode

class NotReady(Exception): pass
class SendError(Exception): pass

def settings():
    sid=os.getenv('TWILIO_ACCOUNT_SID','').strip()
    token=os.getenv('TWILIO_AUTH_TOKEN','').strip()
    sender=os.getenv('TWILIO_WHATSAPP_FROM','').strip()
    if not re.fullmatch(r'AC[0-9a-fA-F]{32}',sid) or not token or not re.fullmatch(r'whatsapp:\+[1-9][0-9]{7,14}',sender):
        raise NotReady('Faltan credenciales o número emisor válido.')
    return sid,token,sender

def send(recipient, content_sid, variables=None):
    sid,token,sender=settings()
    if not re.fullmatch(r'HX[0-9a-fA-F]{32}',content_sid or ''):
        raise NotReady('Falta un Content SID válido de Twilio.')
    number='whatsapp:+'+recipient
    if not re.fullmatch(r'whatsapp:\+[1-9][0-9]{7,14}',number): raise SendError('Destinatario inválido.')
    if number==sender: raise SendError('El emisor y destinatario deben ser distintos.')
    fields={'To':number,'From':sender,'ContentSid':content_sid}
    if variables is not None: fields['ContentVariables']=json.dumps(variables,ensure_ascii=False)
    auth=base64.b64encode((sid+':'+token).encode()).decode()
    req=urllib.request.Request(f'https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json',data=urlencode(fields).encode(),headers={'Authorization':'Basic '+auth,'Content-Type':'application/x-www-form-urlencoded'})
    try:
        with urllib.request.urlopen(req,timeout=15) as response: result=json.load(response)
    except urllib.error.HTTPError as e:
        try: code=str(json.load(e).get('code',''))
        except Exception: code=''
        raise SendError(f'Twilio HTTP {e.code}, código {code}') from None
    except Exception: raise SendError('Error de conexión con Twilio.') from None
    if not result.get('sid') or result.get('status') in ('failed','undelivered','canceled'):
        raise SendError('Twilio rechazó el envío.')
    return result['sid']

def test_send():
    recipient=re.sub(r'\D','',os.getenv('TWILIO_TEST_TO',''))
    if not recipient: raise NotReady('Configura TWILIO_TEST_TO con el número verificado.')
    return send(recipient,os.getenv('TWILIO_TEST_CONTENT_SID',''))

def deliver(job):
    if os.getenv('TWILIO_MODE','trial') != 'production':
        raise NotReady('Modo prueba: las notificaciones reales quedan en espera.')
    kind=job['event'].split(':')[0].upper()
    content=os.getenv('TWILIO_CONTENT_'+kind,'')
    return send(job['recipient'],content,{'1':' '.join(job['body'].split()),'2':job['calendar']})
