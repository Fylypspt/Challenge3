#!/usr/bin/env bash
# Installs Tailscale and adds this Raspberry Pi to your account. Run with:  sudo bash ~/Challenge3/backend/deploy/setup-tailscale.sh
set -euo pipefail
echo "1/2 Installing Tailscale"
curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg -o /usr/share/keyrings/tailscale-archive-keyring.gpg
curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.tailscale-keyring.list -o /etc/apt/sources.list.d/tailscale.list
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq tailscale >/dev/null
systemctl enable -q --now tailscaled
echo "2/2 Log in: open the link below in your browser and log in with GitHub"
tailscale up --hostname=greenfactory
echo
tailscale status | head -5
echo "Done. You can close this window."
