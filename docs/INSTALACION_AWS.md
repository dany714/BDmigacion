# Guía de instalación en AWS EC2 con Cloudflare (desde cero)

**Objetivo:** piloto privado controlado y accesible por HTTPS. Se usa una sola EC2 para frontend + backend + Caddy en contenedores separados. La edición local v22 permanece sin cambios.

## 1. Preparar AWS y limitar costos

1. Activa MFA en la cuenta AWS y crea un **AWS Budget** con alertas de gasto. EC2, EBS, IP pública y transferencia pueden generar cargos incluso con poco uso.
2. Revisa el precio actual de tu región y la disponibilidad; **t3.large (2 vCPU, 8 GiB)** y **50 GB gp3 cifrados** son hipótesis de capacidad, no una contratación ni una garantía.
3. Crea una EC2 Ubuntu Server 24.04 LTS x86_64. Utiliza un par de claves SSH protegido, o AWS Systems Manager Session Manager si está configurado.
4. En el Security Group, abre TCP 80 y 443, y **TCP 22 solamente desde tu IP pública**, nunca desde `0.0.0.0/0`. No abras puertos 8000/8080 ni otros del backend. Si cambias IP, actualiza el SG.
5. Asocia IP pública estable si la necesitas y revisa sus cargos. Conserva control del DNS en Cloudflare; Hostinger no participa en el procesamiento.

## 2. Instalar Docker en Ubuntu

Conéctate a la instancia desde PowerShell (sustituye las rutas y direcciones de ejemplo):

```powershell
ssh -i "$HOME\.ssh\tu-clave.pem" ubuntu@IP_PUBLICA_REAL
```

En Ubuntu:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y ca-certificates curl unzip
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
. /etc/os-release
printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu %s stable\n' "$(dpkg --print-architecture)" "$VERSION_CODENAME" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker compose version
```

Usa `sudo docker` en vez de añadir indiscriminadamente usuarios al grupo `docker`, que equivale a privilegios de root.

## 3. Transferir el ZIP y configurar el dominio

Copia el ZIP desde tu PC Windows:

```powershell
scp -i "$HOME\.ssh\tu-clave.pem" .\DataBridge_AWS_v23_Preparacion.zip ubuntu@IP_PUBLICA_REAL:~/
```

En EC2:

```bash
mkdir -p ~/migracion
unzip -q ~/DataBridge_AWS_v23_Preparacion.zip -d ~/migracion
cd ~/migracion/DataBridge_AWS_v23
cp .env.aws.example .env
nano .env
chmod 600 .env
```

En Cloudflare crea un registro **A** del subdominio que elegiste apuntando a la IP real de EC2, inicialmente **DNS only** (nube gris), para facilitar la primera emisión del certificado. **No hay un dominio inventado o contratado dentro del paquete.**

En `.env` sustituye como mínimo:

- `SITE_HOST`: tu subdominio real, **sin** `https://` ni barras.
- `BASIC_AUTH_USER`: un usuario simple (letras, números o guion bajo).
- `BASIC_AUTH_HASH`: hash bcrypt generado abajo, entre comillas simples.

Genera un hash bcrypt interactivo sin escribir la contraseña en un argumento de shell:

```bash
sudo docker run --rm -it caddy:2-alpine caddy hash-password
```

La aplicación te pedirá el texto de la contraseña y mostrará un hash. Copia el hash en `.env` así: `BASIC_AUTH_HASH='$2a$...hash_real...'`. **No compartas la contraseña ni la subas a Git/ChatGPT.** El ZIP no trae contraseñas reales.

## 4. Validar, construir y arrancar

```bash
cd ~/migracion/DataBridge_AWS_v23
sudo docker compose config --quiet
sudo docker compose up -d --build
sudo docker compose ps
sudo docker compose logs --tail=50 backend frontend caddy
```

Accede a `https://TU_SUBDOMINIO_REAL` y proporciona el usuario y contraseña creados. Para comprobar el estado desde la EC2 sin pasar por el acceso externo:

```bash
sudo docker compose exec backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/health').read().decode())"
```

**Nunca expongas directamente** `backend:8000`; sólo Caddy publica HTTP/HTTPS. Para entrar desde navegador debe funcionar el DNS y el certificado de Caddy.

## 5. Cloudflare

Cuando HTTPS funcione con DNS only, puedes activar **Proxied** (nube naranja), y en SSL/TLS usa **Full (strict)**. No uses Flexible. Comprueba de nuevo el acceso y subidas pequeñas.

Si Cloudflare es Free/Pro, el máximo de cuerpo por solicitud proxied es normalmente **100 MB**, incluido un multipart que suma varios archivos. Por ello esta edición usa `MAX_TOTAL_UPLOAD_MB=80`, `MAX_UPLOAD_MB=70` y Nginx `client_max_body_size 85m` para dejar margen. No subas 100 MB exactos esperando que pasen: cabeceras/multipart añaden bytes. Para aumentar los límites, cambia **todos** los controles y revisa el plan de Cloudflare, memoria y pruebas de carga. La opción DNS only permite evitar ese límite del proxy, pero elimina las protecciones proxy de Cloudflare.

Documentación oficial: https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-413/

## 6. Pruebas de aceptación

Usa primero un CSV de prueba sin datos personales. Recorrido completo: importar, revisar, organizar tablas, aprobar claves y relaciones expresamente, simular, generar, descargar y comprobar `verification.json`. Deben coincidir los recuentos y SHA-256. Prueba además: expiración, límite de tamaño, cancelación, URL no autorizada y acceso sin contraseña (debe responder 401).

No cambies reglas semánticas automáticamente. En el dataset de F1 revisado, `results.resultid` era único pero terminó sin aprobarse como clave primaria; debes elegirlo manualmente si representa el ID real de cada resultado.

## 7. Operación, actualizaciones y costos

```bash
sudo docker compose ps
sudo docker compose logs --tail=100
sudo docker stats
sudo df -h
sudo docker compose down
```

- `docker compose down` **conserva** volúmenes; no uses `down -v` salvo que busques borrar las sesiones y certificados, y sepas las consecuencias.
- El backend limpia sesiones caducadas aproximadamente cada 15 minutos. La sesión se conserva de forma temporal en el volumen Docker, no en una base externa.
- Para actualizar, respalda el código y la configuración **sin compartir `.env`**, prueba primero fuera de producción y reconstruye. Actualiza imágenes y dependencias periódicamente con control de versiones, y revisa los cambios de comportamiento.
- Revisa almacenamiento EBS y alertas de AWS. Detener la instancia no necesariamente detiene cargos de EBS, IP y otros recursos.
- Para un servicio abierto al público se requieren controles adicionales: identidad por usuario, cuotas por identidad/IP, escaneo de archivos, observabilidad, gestión de incidentes, análisis de dependencias y pruebas de carga reales. **No retires Basic Auth para lanzar esta edición abiertamente.**
