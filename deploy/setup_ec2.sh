#!/usr/bin/env bash
# Preparación de una instancia EC2 Ubuntu 22.04/24.04 (usuario "ubuntu").
# Uso (desde la carpeta del repo en la instancia):  bash deploy/setup_ec2.sh
set -euo pipefail

REPO_DIR="$HOME/migra-clusters"
DB_NAME="migra"
DB_USER="migra"

echo "== 1. Paquetes del sistema =="
sudo apt-get update -y
sudo apt-get install -y python3-venv python3-pip postgresql postgresql-contrib libpq-dev

echo "== 2. Base de datos PostgreSQL =="
read -rsp "Elige una contraseña para el usuario de la base de datos: " DB_PASS; echo
sudo -u postgres psql -tc "SELECT 1 FROM pg_roles WHERE rolname='${DB_USER}'" | grep -q 1 \
  || sudo -u postgres psql -c "CREATE USER ${DB_USER} WITH PASSWORD '${DB_PASS}';"
sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME}'" | grep -q 1 \
  || sudo -u postgres createdb -O "${DB_USER}" "${DB_NAME}"

echo "== 3. Entorno virtual y dependencias =="
cd "$REPO_DIR"
python3 -m venv venv
./venv/bin/pip install --upgrade pip
./venv/bin/pip install -r requirements.txt

echo "== 4. Archivo .env =="
if [ ! -f .env ]; then
  cp .env.example .env
  sed -i "s|CAMBIA_ESTA_CLAVE|${DB_PASS}|" .env
  echo "Se creó .env. Edítalo para agregar ANTHROPIC_API_KEY y S3_BUCKET si los usarás."
fi

echo "== 5. Pipeline: ETL -> modelo -> base de datos =="
chmod 600 .env
set -a; source .env; set +a
if [[ "${DATABASE_URL:-}" != postgresql* ]]; then
  echo "Configura DATABASE_URL para PostgreSQL en el .env de EC2 antes de cargar los datos." >&2
  exit 1
fi
./venv/bin/python -m etl.etl --input data/raw
./venv/bin/python -m ml.train --train-end 2024
./venv/bin/python -m api.load_data

echo "== 6. Servicios systemd =="
sudo cp deploy/migra-api.service /etc/systemd/system/
sudo cp deploy/migra-app.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now migra-api migra-app

echo
echo "Listo. Revisa:  sudo systemctl status migra-api migra-app"
echo "API:      http://<IP-PUBLICA>:8000/docs"
echo "Tablero:  http://<IP-PUBLICA>:8501"
echo "(Recuerda abrir los puertos 8000 y 8501 en el Security Group.)"
