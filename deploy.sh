#!/bin/sh
# Installa o aggiorna l'AI sul Pi. Da Git Bash:  ./deploy.sh
# DEPLOY_HOST = alias SSH del Pi (in ~/.ssh/config), DEPLOY_DIR = cartella sul Pi.
set -eu
cd "$(dirname "$0")"
HOST="${DEPLOY_HOST:-raspberrypi}"
DIR="${DEPLOY_DIR:-ai-colloqui}"

echo "== 1/4 Carico i file"
ssh "$HOST" "mkdir -p $DIR/data"
scp -q app.py prova.py valuta.py schede.md domande_test.txt requirements.txt \
  Dockerfile docker-compose.yml .dockerignore "$HOST:$DIR/"
[ -f limiti.txt ] && scp -q limiti.txt "$HOST:$DIR/"
ssh "$HOST" "cd $DIR && { [ -f .env ] || { umask 077; echo API_TOKEN=\$(openssl rand -hex 32) > .env; }; }"

echo "== 2/4 Build (la prima volta scarica il modello: alcuni minuti)"
ssh "$HOST" "cd $DIR && docker compose build"

echo "== 3/4 Prova con le domande di test"
ssh "$HOST" "cd $DIR && docker compose run --rm --no-deps app python valuta.py"

echo "== 4/4 Avvio"
ssh "$HOST" "cd $DIR && docker compose up -d && for i in \$(seq 1 40); do
  curl -fs http://127.0.0.1:8020/salute && echo && exit 0; sleep 3; done;
  docker compose logs --tail 40; exit 1"
echo "Fatto."
