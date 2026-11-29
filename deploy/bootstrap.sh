#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 git ca-certificates curl unattended-upgrades
id homewatch >/dev/null 2>&1 || useradd --system --home-dir /var/lib/home-watch --create-home --shell /usr/sbin/nologin homewatch
getent group agentjobs >/dev/null || groupadd --system agentjobs
usermod -aG agentjobs homewatch
install -d -m 0770 -o root -g agentjobs /var/lib/personal-agents
touch /var/lib/personal-agents/shared.lock
chown root:agentjobs /var/lib/personal-agents/shared.lock
chmod 0660 /var/lib/personal-agents/shared.lock
install -d -m 0750 -o root -g homewatch /etc/home-watch
install -d -m 0755 -o root -g root /opt/home-watch
install -d -m 0700 -o homewatch -g homewatch /var/lib/home-watch
install -d -m 0700 -o homewatch -g homewatch /var/lib/home-watch/.ssh
if [ ! -e /swapfile ]; then
  fallocate -l 1G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  swapon /swapfile
  printf '/swapfile none swap sw 0 0\n' >> /etc/fstab
fi
install -m 0644 /opt/home-watch/deploy/home-watch@.service /etc/systemd/system/
install -m 0644 /opt/home-watch/deploy/home-watch-daily.timer /opt/home-watch/deploy/home-watch-weekly.timer /etc/systemd/system/
systemctl daemon-reload
# Deliberately do not enable timers until real API, mail and deployment checks pass.
echo 'Base host prepared. Timers remain disabled until verified.'
