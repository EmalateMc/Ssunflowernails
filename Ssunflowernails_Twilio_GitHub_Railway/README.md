# Ssunflowernails
Aplicación Flask de reservas, abonos, fotos de referencia, WhatsApp y Google Calendar.

## GitHub
Crear repositorio privado vacío. Desde CMD en esta carpeta:

```cmd
git init
git add .
git status
git commit -m "Version inicial Ssunflowernails"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/ssunflowernails.git
git push -u origin main
```
No subir `.env`, base de datos ni archivos de clientas. El ZIP inicia una base vacía con la galería pública original. Si tienes reservas previas, migra la base y archivos privados por un canal seguro antes de abrir el sitio a clientas.

## Railway
1. New Project > Deploy from GitHub repo. Seleccionar el repositorio privado.
2. Adjuntar un Volume al servicio, montado en `/data`. La app utiliza `RAILWAY_VOLUME_MOUNT_PATH` automáticamente. Sin volumen no inicia en Railway.
3. En Variables definir `ADMIN_PASSWORD` (contraseña única de 12 o más caracteres) y `SECRET_KEY` (aleatoria de al menos 32 caracteres). Para generar una clave local: `python -c "import secrets; print(secrets.token_hex(32))"`. No compartirla ni subirla a GitHub.
4. Generar dominio público HTTPS en Settings > Networking. Mantener una sola réplica y desactivar suspensión/serverless para los recordatorios. El comando Gunicorn y healthcheck están en railway.json.
5. Configurar backups del volumen y probar recuperación. Mantener cuenta y facturación activas.
6. Para WhatsApp configurar Twilio según CONFIGURAR_NOTIFICACIONES.txt. El modo trial solo permite prueba manual.
7. Probar una reserva, adjuntos, panel privado, calendario, notificaciones y persistencia tras redesplegar. Panel: `/gestion-admin`.

## Local Windows
Ejecutar INICIAR.bat. No se incluye venv. Configurar contraseña privada mediante el asistente. La URL local es http://127.0.0.1:5000.

## Datos
En producción: `/data/agenda.db`, `/data/private_uploads`, `/data/gallery_uploads` y `/data/.env` (configuración local si existe). Mantener los datos fuera del repositorio. No se incluye la base original. Revisar autorización para publicar imágenes y datos bancarios incluidos en la web.

## Cambios y cancelaciones por la clienta
- Configurar `PUBLIC_BASE_URL` con el dominio HTTPS público de Railway (sin barra final). Se usa para los enlaces privados de gestión. No usar localhost en mensajes de producción.
- Configurar las ocho plantillas aprobadas y sus Content SID según CONFIGURAR_NOTIFICACIONES.txt.
- En el panel administrativo se puede modificar el plazo mínimo (24 horas iniciales), aceptar o rechazar solicitudes y dejar un motivo. El horario original y el abono se conservan hasta aceptar el cambio. El nuevo horario no se bloquea mientras espera aprobación y se comprueba nuevamente al aprobar. Una cancelación aprobada libera el horario. No se devuelven abonos automáticamente.
- La URL privada se muestra al reservar y en el panel. No compartirla públicamente. Las reservas antiguas reciben un enlace al migrar la base de datos, pero no se reenvían automáticamente las notificaciones antiguas.
- Al cambiar fecha/hora el nuevo enlace de Google Calendar crea un evento nuevo; eliminar o editar manualmente el anterior. Tras cancelar, el enlace privado deja de funcionar.
- Antes de actualizar, hacer backup del volumen. No sustituir la base existente. La migración añade columnas y tablas automáticamente.
