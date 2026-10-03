#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 24.04 EC2 instance for the Aba API.
# Run as a sudo-capable user:  bash bootstrap-ec2.sh git@github.com:OWNER/aba-platform.git
set -euo pipefail
REPO="${1:?Pass the git clone URL}"

sudo apt-get update
sudo apt-get install -y python3.12-venv python3-pip postgresql nginx certbot python3-certbot-nginx git

# System user that owns the app; files are private to it (drwx------).
sudo useradd --system --create-home --home-dir /srv/aba --shell /usr/sbin/nologin aba || true
sudo chmod 700 /srv/aba

# Database (local Postgres for the MVP; move to RDS when it goes to Aba's account)
DB_PASS=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))")
sudo -u postgres psql -c "CREATE USER aba WITH PASSWORD '${DB_PASS}';" || true
sudo -u postgres psql -c "CREATE DATABASE aba OWNER aba;" || true

# Deploy key for the private repo lives in /srv/aba/.ssh (add its .pub to the GitHub repo as a read-only deploy key)
sudo -u aba -H mkdir -p /srv/aba/.ssh && sudo chmod 700 /srv/aba/.ssh
sudo -u aba -H test -f /srv/aba/.ssh/id_ed25519 || sudo -u aba -H ssh-keygen -t ed25519 -N "" -f /srv/aba/.ssh/id_ed25519 -C aba-deploy
echo "Add this deploy key to the GitHub repo (Settings → Deploy keys, read-only):"
sudo cat /srv/aba/.ssh/id_ed25519.pub
read -rp "Press Enter once the deploy key is added… "
sudo -u aba -H ssh-keyscan github.com | sudo -u aba -H tee -a /srv/aba/.ssh/known_hosts >/dev/null

sudo -u aba -H git clone "$REPO" /srv/aba/app
sudo -u aba -H python3 -m venv /srv/aba/venv
sudo -u aba -H /srv/aba/venv/bin/pip install -r /srv/aba/app/backend/requirements.txt

sudo cp /srv/aba/app/deploy/aba.env.example /srv/aba/aba.env
sudo sed -i "s#aba:CHANGE_ME@#aba:${DB_PASS}@#" /srv/aba/aba.env
sudo sed -i "s#ABA_CODE_PEPPER=CHANGE_ME#ABA_CODE_PEPPER=$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')#" /srv/aba/aba.env
sudo chown aba:aba /srv/aba/aba.env && sudo chmod 600 /srv/aba/aba.env
echo "Edit /srv/aba/aba.env now: Cognito pool/client ids, Google key, CORS origin."

sudo cp /srv/aba/app/deploy/aba-api.service /etc/systemd/system/
sudo cp /srv/aba/app/deploy/nginx-aba-api.conf /etc/nginx/sites-available/aba-api
sudo ln -sf /etc/nginx/sites-available/aba-api /etc/nginx/sites-enabled/aba-api
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
sudo systemctl daemon-reload && sudo systemctl enable aba-api
echo "Next: edit /srv/aba/aba.env, run deploy/deploy.sh, then: sudo certbot --nginx -d api.abatransport.app"
