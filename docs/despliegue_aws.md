# Desplegar SIMA en el laboratorio AWS

Esta ruta usa una instancia Ubuntu 24.04, PostgreSQL en la misma instancia, un bucket privado y los servicios systemd del repositorio. Ejecuta los pasos en orden. La instalación manual siguiente es una alternativa al script `deploy/setup_ec2.sh`.

## 1. Preparar Gemini y los recursos

1. En [Google AI Studio](https://aistudio.google.com/apikey), crea una clave para la API de Gemini. En el archivo local `.env`, completa `GEMINI_API_KEY` y conserva `GEMINI_MODEL=gemini-3.5-flash-lite` o escribe el identificador habilitado en tu proyecto. Reinicia FastAPI. En Streamlit abre **Asistente de interpretación**, elige el grupo y pulsa **Explicar este grupo**. La respuesta de `POST /explain` debe indicar `fuente=llm`; `plantilla` indica que se utilizó la explicación local. [Referencia de Google](https://ai.google.dev/api/generate-content)
2. Inicia tu laboratorio. En **S3 → Create bucket**, selecciona la región permitida, crea un bucket de propósito general con nombre único y conserva activado **Block all public access**. Anota su nombre y región.
3. En **EC2 → Launch instance**, elige Ubuntu Server 24.04 LTS x86_64, un tamaño permitido por el laboratorio (preferentemente 4 GiB de RAM para entrenar), un par de claves y una subred con IPv4 pública y salida a Internet. En **Advanced details → IAM instance profile** elige el perfil autorizado por el laboratorio. Para esta guía necesita `s3:ListBucket` en el bucket y `s3:PutObject` y `s3:GetObject` en sus objetos. Si el laboratorio restringe IAM, solicita el perfil disponible al instructor. [Roles de EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/iam-roles-for-amazon-ec2.html)
4. Permite TCP **22** desde **My IP** en el grupo de seguridad. Para demostrar con URL directa, habilita **8501** para el tablero y, si mostrarás Swagger, **8000** para la API, limitados a las IP de la demostración. Conserva PostgreSQL **5432** accesible únicamente desde la propia instancia. Para usar solo SSH, consulta el túnel del paso 6.

## 2. Conectarse e instalar

Desde PowerShell en tu equipo, sustituye la ruta y la IP:

```powershell
ssh -i "C:\ruta\laboratorio.pem" ubuntu@IP_PUBLICA
```

A partir de aquí ejecuta los bloques en **la terminal Ubuntu de EC2**. La ruta del clon coincide con las unidades systemd.

```bash
sudo apt-get update
sudo apt-get install -y git python3-venv postgresql libpq-dev
git clone https://github.com/AlexaEspiLo/SIMA.git /home/ubuntu/SIMA
cd /home/ubuntu/SIMA
python3 -m venv venv
venv/bin/python -m pip install --upgrade pip
venv/bin/python -m pip install -r requirements.txt
sudo systemctl enable --now postgresql
```

Si GitHub solicita autenticación, usa una cuenta con acceso al repositorio. Si ya tienes el clon, entra en esa carpeta y actualiza con `git pull --ff-only` antes de instalar.

## 3. Configurar PostgreSQL y el entorno

Ejecuta una vez en una instancia nueva. El primer comando pide la contraseña de la aplicación. Puedes usar una contraseña larga generada con letras y números para introducirla directamente en la URL.

```bash
sudo -u postgres createuser --pwprompt migra
sudo -u postgres createdb --owner=migra migra
psql -h 127.0.0.1 -U migra -d migra -W -c 'SELECT current_database(), current_user;'
umask 077
test -f .env || cp .env.example .env
chmod 600 .env
nano .env
```

Completa estos valores en el editor. En RESULTS_URL sustituye IP_PUBLICA por la dirección que abrirá el navegador del evaluador. Autoriza el puerto 8000 desde la red de la demostración. Sustituye la contraseña, la clave y el nombre del bucket. Usa la región real. Si la contraseña incluye caracteres reservados en una URL, codifícalos en la cadena de conexión.

```dotenv
DATABASE_URL=postgresql+psycopg2://migra:TU_PASSWORD@127.0.0.1:5432/migra
API_URL=http://127.0.0.1:8000
RESULTS_URL=http://IP_PUBLICA:8000/resultados
GEMINI_API_KEY=TU_CLAVE
GEMINI_MODEL=gemini-3.5-flash-lite
AWS_REGION=us-east-1
S3_BUCKET=TU_BUCKET
```

## 4. Generar, cargar y subir datos y modelo

Desde la raíz del clon, ejecuta cada comando después de que termine correctamente el anterior. Los archivos del repositorio incluyen los cuadros oficiales. Entrenar en EC2 genera un modelo compatible con las bibliotecas instaladas allí. El siguiente bloque deja el mismo modelo en el disco de EC2 y en S3.

```bash
set -a
source .env
set +a
venv/bin/python -m etl.etl --input data/raw --s3-bucket "$S3_BUCKET" &&
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 venv/bin/python -m ml.train --train-end 2024 --k 4 --s3-bucket "$S3_BUCKET" &&
venv/bin/python -m api.load_data
```

El ETL sube `raw/` y `processed/`. El entrenamiento sube `models/`, incluido `models/model.joblib`. La última operación carga las tablas de resultados en PostgreSQL y conserva la bitácora. Si ya tienes una ejecución validada en esta misma instancia y solo quieres subir sus archivos, usa lo siguiente en vez de repetir el entrenamiento:

```bash
venv/bin/python - <<'PY'
import os
from etl.s3_utils import subir_directorio
for carpeta, prefijo in [("data/raw", "raw"), ("data/processed", "processed"), ("ml/artifacts", "models")]:
    subir_directorio(os.environ["S3_BUCKET"], carpeta, prefijo)
PY
```

Comprueba que puedes leer el modelo remoto y que sus bytes coinciden con los del servicio:

```bash
venv/bin/python - <<'PY'
import os
from pathlib import Path
import boto3
s3 = boto3.client("s3", region_name=os.environ["AWS_REGION"])
bucket = os.environ["S3_BUCKET"]
for key in ["raw/cuadro32/cuadro_3_2_2023.csv", "processed/eventos.csv", "processed/municipios.csv", "models/summary.json"]:
    print(key, s3.head_object(Bucket=bucket, Key=key)["ContentLength"])
modelo = s3.get_object(Bucket=bucket, Key="models/model.joblib")["Body"].read()
assert modelo == Path("ml/artifacts/model.joblib").read_bytes()
print("Modelo local y modelo de S3 coinciden")
PY
psql -h 127.0.0.1 -U migra -d migra -W -c "SELECT anio, cluster, eventos_anio FROM cluster_assignments WHERE entidad='Puebla' ORDER BY anio;"
```

## 5. Iniciar FastAPI y Streamlit

Si además quieres conservar **exactamente el modelo validado en Windows**, puedes subir una instantánea desde PowerShell. Usa las credenciales temporales vigentes del laboratorio en un perfil de AWS llamado `lab` (incluido el token de sesión). Desde la carpeta MigraFlow ejecuta:

```powershell
$env:AWS_PROFILE = "lab"
$env:AWS_REGION = "us-east-1"
$env:S3_BUCKET = "TU_BUCKET"
@'
import os
from etl.s3_utils import subir_directorio
for carpeta, prefijo in [("data/raw", "raw"), ("data/processed", "processed"), ("ml/artifacts", "models")]:
    subir_directorio(os.environ["S3_BUCKET"], carpeta, "respaldo-windows/" + prefijo)
'@ | .\venv\Scripts\python.exe -
```

La copia queda en `respaldo-windows/`. Los servicios de EC2 usan el archivo que verificaste en el paso 4. Continúa en **la terminal Ubuntu**:

```bash
sudo install -m 644 deploy/migra-api.service deploy/migra-app.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable migra-api migra-app
sudo systemctl restart migra-api migra-app
systemctl is-active migra-api migra-app
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/clusters/Puebla
curl -fsS http://127.0.0.1:8501/_stcore/health
```

Espera a que arranque la API. Busca `"modelo_cargado":true`, `"origen_datos":"real"`, cuatro filas de Puebla y `ok` en Streamlit. Comprueba Gemini con un grupo existente:

```bash
curl -fsS http://127.0.0.1:8000/explain -H 'Content-Type: application/json' -d '{"cluster":2}'
```

Busca `"fuente":"llm"` y contrasta la explicación con `/perfiles`. Si obtienes `plantilla`, verifica la clave, el modelo habilitado, la cuota y la salida HTTPS hacia Google. Tras editar `.env` ejecuta `sudo systemctl restart migra-api migra-app`. Para un fallo de arranque consulta `sudo journalctl -u migra-api -u migra-app -n 80 --no-pager`.

## 6. Abrir la demostración desde tu equipo

Con las reglas de la demostración, visita `http://IP_PUBLICA:8501` y `http://IP_PUBLICA:8000/docs`. Si solo tienes abierto SSH, ejecuta en una segunda terminal de PowerShell:

```powershell
ssh -i "C:\ruta\laboratorio.pem" -N -L 18501:127.0.0.1:8501 -L 18000:127.0.0.1:8000 ubuntu@IP_PUBLICA
```

Con esa sesión abierta, visita `http://localhost:18501` y `http://localhost:18000/docs`. Para la rúbrica guarda la URL accesible al docente y evidencia de los objetos de S3, de los servicios activos, de la consulta PostgreSQL y del tablero con Puebla. El túnel permite comprobar el sistema desde tu equipo; para la evaluación remota, habilita la IP del docente o usa el acceso que establezca el laboratorio.
