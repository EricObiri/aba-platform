#!/usr/bin/env bash
# Deploy the latest main to this server:  git pull → pip install → alembic upgrade head → systemctl restart
# Run on the server:  sudo bash /srv/aba/app/deploy/deploy.sh
set -euo pipefail
as_aba() { sudo -u aba -H bash -c "set -a; source /srv/aba/aba.env; set +a; cd /srv/aba/app/backend; $*"; }

sudo -u aba -H git -C /srv/aba/app pull --ff-only
sudo -u aba -H /srv/aba/venv/bin/pip install -q -r /srv/aba/app/backend/requirements.txt
as_aba "/srv/aba/venv/bin/alembic upgrade head"
sudo systemctl restart aba-api
sleep 2
curl -fsS http://127.0.0.1:8000/api/health && echo " — deployed $(sudo -u aba -H git -C /srv/aba/app rev-parse --short HEAD)"
