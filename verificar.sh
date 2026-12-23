#!/usr/bin/env bash
# Levanta la PoC, corre las pruebas y la demo. Deja la salida en verificacion.log
# En un Mac sin Docker, lo instala antes con Homebrew (Colima, sin Docker Desktop).
cd "$(dirname "$0")" || exit 1
set -o pipefail

instalar_docker() {
  brew install colima docker docker-compose docker-buildx
  mkdir -p ~/.docker/cli-plugins
  for plugin in docker-compose docker-buildx; do
    ln -sfn "$(brew --prefix)/opt/$plugin/bin/$plugin" ~/.docker/cli-plugins/"$plugin"
  done
}

{
  set -ex
  if ! command -v docker >/dev/null; then
    command -v brew >/dev/null || { echo "Falta Docker y no hay Homebrew para instalarlo"; exit 1; }
    instalar_docker
  fi
  if ! docker info >/dev/null 2>&1; then
    command -v colima >/dev/null || { echo "Docker está instalado pero apagado: ábrelo"; exit 1; }
    colima start
  fi
  docker compose --profile tools build  # incluye `app`, la que corre las pruebas
  docker compose up -d
  docker compose run --rm app python -m pytest -q -p no:cacheprovider
  docker compose run --rm app python -m ejemplo.demo
  sleep 10
  docker compose run --rm app python -m ejemplo history 1 1
  docker compose run --rm app python -m ejemplo history 1 3
  docker compose logs --no-color --tail 30 worker
  docker compose ps -a
  curl -fsS "http://localhost:${WEB_PORT:-8000}/" | grep -o "[0-9]* envíos"
  echo "TODO OK. Simulador: http://localhost:${WEB_PORT:-8000}/enviar"
} 2>&1 | tee verificacion.log
