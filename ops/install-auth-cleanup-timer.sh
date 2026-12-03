#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
unit_dir="/etc/systemd/system"

if [[ "${EUID}" -ne 0 ]]; then
  echo 'Run this installer with sudo.' >&2
  exit 2
fi
if [[ ! -x /opt/telemedicine/backend/.venv/bin/python ]]; then
  echo 'Backend environment missing at /opt/telemedicine/backend.' >&2
  exit 2
fi
if [[ ! -r /etc/telemedicine/backend.env ]]; then
  echo 'Provision /etc/telemedicine/backend.env with restricted permissions first.' >&2
  exit 2
fi

install -o root -g root -m 0644 "$repo_root/ops/telemedicine-auth-cleanup.service" \
  "$unit_dir/telemedicine-auth-cleanup.service"
install -o root -g root -m 0644 "$repo_root/ops/telemedicine-auth-cleanup.timer" \
  "$unit_dir/telemedicine-auth-cleanup.timer"
systemctl daemon-reload
systemctl enable --now telemedicine-auth-cleanup.timer
systemctl list-timers --all telemedicine-auth-cleanup.timer
