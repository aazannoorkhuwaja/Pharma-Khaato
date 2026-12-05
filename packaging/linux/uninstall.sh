#!/usr/bin/env sh
set -eu

INSTALL_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/pharma-khaato/app"
BIN_LINK="$HOME/.local/bin/pharma-khaato"
DESKTOP_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/applications/pharma-khaato.desktop"
ICON_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/pharma-khaato.svg"

rm -rf "$INSTALL_DIR"
rm -f "$BIN_LINK" "$DESKTOP_FILE" "$ICON_FILE"
printf '%s\n' "Application binaries removed. User data/backups were intentionally preserved."
