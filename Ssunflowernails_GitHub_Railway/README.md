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
6. Para WhatsApp completar en Variables los datos oficiales de Meta y plantillas (ver .env.example y CONECTAR_CUENTAS.txt). Si se usa Embedded Signup, registrar el dominio HTTPS en Meta. Los tokens obtenidos en el panel se guardan en el volumen; no definir los mismos tokens como Variables si se quiere que el panel gestione su renovación. La autorización real sigue siendo necesaria.
7. Probar una reserva, adjuntos, panel privado, calendario, notificaciones y persistencia tras redesplegar. Panel: `/gestion-admin`.

## Local Windows
Ejecutar INICIAR.bat. No se incluye venv. Configurar contraseña privada mediante el asistente. La URL local es http://127.0.0.1:5000.

## Datos
En producción: `/data/agenda.db`, `/data/private_uploads`, `/data/gallery_uploads` y `/data/.env` (si se conecta Meta desde el panel). Mantener los datos fuera del repositorio. No se incluye la base original. Revisar autorización para publicar imágenes y datos bancarios incluidos en la web.
