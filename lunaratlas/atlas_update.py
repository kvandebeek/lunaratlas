"""The update notice, off unless asked for (Settings): at most once a day the launcher asks GitHub which release is
the latest, and the page says so when it is newer than this one. Nothing about the user is sent: a plain request
for the public release list, from a host this program already downloads from (api.github.com)."""
import json
import os
import re
import time

from atlas_paths import app_version, user_dir

RELEASES = 'https://api.github.com/repos/kvandebeek/lunaratlas/releases/latest'
PAGE = 'https://github.com/kvandebeek/lunaratlas/releases/latest'
EVERY = 24 * 3600


def prefs_path():
    return os.path.join(user_dir('data'), 'prefs.json')


def prefs():
    try:
        with open(prefs_path(), encoding='utf-8') as fh:
            p = json.load(fh)
        return p if isinstance(p, dict) else {}
    except (OSError, ValueError):
        return {}


def save_prefs(p):
    from atlas_geo import write_json_atomic
    os.makedirs(os.path.dirname(prefs_path()), exist_ok=True)
    write_json_atomic(prefs_path(), p, indent=1)


def version_tuple(text):
    """'v1.2.3-Langrenus' or '1.2.3' -> (1, 2, 3); None for anything else."""
    m = re.match(r'v?(\d+)\.(\d+)\.(\d+)', str(text or '').strip())
    return tuple(int(v) for v in m.groups()) if m else None


def latest(fetch=None):
    """The latest release's tag from GitHub, or None (offline, refused, not understood)."""
    from atlas_geo import https_open
    try:
        with (fetch or https_open)(RELEASES, 8, headers={'User-Agent': 'LunarAtlas', 'Accept': 'application/vnd.github+json'}) as r:
            tag = json.loads(r.read(200_000).decode('utf-8')).get('tag_name')
        return tag if isinstance(tag, str) else None
    except Exception:                                # noqa: BLE001  (a notice that cannot be checked is simply not shown)
        return None


def status(now=None, fetch=None):
    """What the launcher page shows: dict(enabled, version, latest, newer, url). Asks GitHub only when enabled, with a
    version to compare (the packaged app), and not in the last day."""
    p, now = prefs(), now or time.time()
    version = app_version()
    out = dict(enabled=bool(p.get('check_updates')), version=version, latest=p.get('latest'), newer=False, url=PAGE)
    last = p.get('checked')
    if out['enabled'] and version and (not isinstance(last, (int, float)) or now - last > EVERY):
        tag = latest(fetch)
        p['checked'] = now
        if tag:
            p['latest'] = out['latest'] = tag
        save_prefs(p)
    a, b = version_tuple(out['latest']), version_tuple(version)
    out['newer'] = bool(out['enabled'] and a and b and a > b)
    return out


def set_enabled(on):
    p = prefs()
    p['check_updates'] = bool(on)
    if not on:
        p.pop('latest', None); p.pop('checked', None)
    save_prefs(p)
    return status()
