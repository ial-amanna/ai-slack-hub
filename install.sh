#!/bin/sh
# Sets up the virtualenv, the `hub` command and the user service. Safe to run again.
set -eu
umask 077
dir=$(dirname "$(readlink -f "$0")")
command -v systemd-creds >/dev/null || { echo "systemd-creds is missing, you need a recent systemd"; exit 1; }
[ -x "$dir/venv/bin/python" ] || python3 -m venv "$dir/venv"
"$dir/venv/bin/pip" install -q --disable-pip-version-check -r "$dir/requirements.txt"
mkdir -p "$HOME/.local/bin" "$HOME/.config/systemd/user"
ln -sf "$dir/hub" "$HOME/.local/bin/hub"
sed "s|@DIR@|$dir|g" "$dir/hub.service" > "$HOME/.config/systemd/user/hub.service"
systemctl --user daemon-reload
systemctl --user enable hub
systemctl --user restart hub
loginctl enable-linger || echo "Could not enable lingering, the hub will stop when you log out."
echo "Installed. Next: hub setup"
