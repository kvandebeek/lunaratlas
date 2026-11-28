#!/bin/sh
# Installs LunarAtlas for this user: the folder into ~/.local/share/lunaratlas/app, a menu entry and a
# `lunaratlas` command in ~/.local/bin. Run it from the unpacked folder: ./install.sh
#
# Running it again from the installed folder only refreshes the menu entry, the command and the icons: that
# folder is the install, and deleting it first (as this used to) deleted the app (review LNX-04). An update
# from a newly unpacked folder is copied beside the install and swapped in only once the copy is complete,
# so a failed copy leaves the previous install as it was.
set -e
src=$(cd "$(dirname "$0")" && pwd -P)
share="${XDG_DATA_HOME:-$HOME/.local/share}"
mkdir -p "$share/lunaratlas" "$HOME/.local/bin" "$share/applications" "$share/icons"
dest="$(cd "$share/lunaratlas" && pwd -P)/app"

if [ "$src" = "$dest" ]; then
  echo "LunarAtlas is already installed here: refreshing the menu entry and the 'lunaratlas' command."
else
  case "$src/" in "$dest/"*) echo "install.sh: run it from the unpacked folder, not from inside $dest" >&2; exit 1;; esac
  case "$dest/" in "$src/"*) echo "install.sh: cannot install into a folder inside the one it is run from ($src)" >&2; exit 1;; esac
  new="$dest.new.$$"
  old="$dest.old.$$"
  trap 'rm -rf "$new"' EXIT
  rm -rf "$new"
  mkdir -p "$new"
  cp -R "$src"/. "$new"/
  if [ -e "$dest" ]; then mv "$dest" "$old"; fi
  if mv "$new" "$dest"; then
    rm -rf "$old"
  else
    if [ -e "$old" ]; then mv "$old" "$dest"; fi
    echo "install.sh: could not put the new version in place; the previous install is kept" >&2
    exit 1
  fi
  trap - EXIT
fi

ln -sf "$dest/LunarAtlas" "$HOME/.local/bin/lunaratlas"
cp -R "$dest/icons/hicolor" "$share/icons/"             # every size, and the SVG

# The Exec line, quoted as the Desktop Entry spec asks (review LNX-01): the path in double quotes with ", `, $ and \
# backslash-escaped, then every backslash doubled (the value is also an escaped string) and % written as %%.
# awk reads it from the environment, which (unlike sed replacement text or awk -v) takes it as it is.
exec_path=$(printf '%s' "$dest/LunarAtlas" | sed -e 's/[\\"`$]/\\&/g' -e 's/\\/\\\\/g' -e 's/%/%%/g')
entry="$share/applications/lunaratlas.desktop"
LUNARATLAS_EXEC="\"$exec_path\"" awk '/^Exec=/ { print "Exec=" ENVIRON["LUNARATLAS_EXEC"]; next } { print }' \
  "$dest/lunaratlas.desktop" > "$entry"

# Optional desktop tools (review LNX-08): a check of the entry, and the menu and icon caches refreshed, when installed.
if command -v desktop-file-validate >/dev/null 2>&1; then
  desktop-file-validate "$entry" || echo "warning: desktop-file-validate found problems in $entry" >&2
fi
if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database -q "$share/applications" || true; fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then gtk-update-icon-cache -q -t "$share/icons/hicolor" || true; fi
echo "LunarAtlas is installed: find it in the applications menu, or run 'lunaratlas'."
