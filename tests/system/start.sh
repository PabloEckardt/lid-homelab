#!/bin/sh
# Inside a fresh container: make the owner and a checkout, start install.sh once, then run one story of inside.py.
set -e
useradd --create-home --comment "Alex Doe,,," alex
mkdir /home/alex/lid-homelab
cp -r /src/. /home/alex/lid-homelab/
chown -R alex: /home/alex/lid-homelab
cd /home/alex/lid-homelab
command -v python3 >/dev/null && had=yes || had=no
# With no terminal and no --yes this stops after its checks. It proves that install.sh brings python3 itself.
if sh install.sh --owner alex </dev/null >/tmp/first.log 2>&1; then echo "went ahead without a yes"; exit 1; fi
cat /tmp/first.log
grep -q -- --yes /tmp/first.log
command -v python3 >/dev/null  # @spec INSTALL-003
echo "python3 was there before: $had"
exec python3 -B tests/system/inside.py -v "$1"
