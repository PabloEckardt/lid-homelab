#!/bin/sh
# Install lid-homelab on this machine: sudo ./install.sh [--owner <account>] [--name <name>] [--yes]
# or, as another machine of a lab, with the command that `lid-homelab machine invite` prints on the main one.
# It makes sure Python is there and hands over to `lid-homelab install`. Design: docs/intent/install/install-design.md
# @spec INSTALL-001, INSTALL-003
set -eu

fail() {
    echo "install: $1" >&2
    exit 1
}

[ "$(id -u)" = 0 ] || fail "this needs root: sudo ./install.sh"
here=$(cd "$(dirname "$0")" && pwd)

if [ ! -x /usr/bin/python3 ]; then
    system=$(. /etc/os-release && echo "${ID:-}")
    echo "Installing python3, which the installer needs."
    case $system in
    debian) apt-get -qq update && DEBIAN_FRONTEND=noninteractive apt-get -qq install -y python3 >/dev/null ;;
    fedora) dnf -qy install python3 >/dev/null ;;
    *) fail "this supports Debian 12 or later and Fedora 43 or later" ;;
    esac
fi
exec /usr/bin/python3 -I "$here/bin/lid-homelab" install "$@"
