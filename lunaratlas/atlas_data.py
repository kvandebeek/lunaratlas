"""The reference data on this computer: what is there, how big, which version; and the three things a user may want
to do about it (lunaratlas.py data, and the app's Settings page): fetch the list of names again (USGS updates it),
empty the cache of tile pyramids and thumbnails, and remove the optional data (the close-up elevation model, the mare
outlines) to reclaim the space. Nothing here downloads on its own account except refresh_names()."""
import datetime
import os
import shutil

from atlas_paths import CACHE

def _size(path):
    """Bytes of a file, or of everything in a folder; 0 when it is not there."""
    if os.path.isfile(path):
        return os.path.getsize(path)
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def _when(path):
    try:
        return datetime.datetime.fromtimestamp(os.path.getmtime(path)).strftime('%Y-%m-%d')
    except OSError:
        return None


def datasets():
    """One dict per data set: key, name, what it is used for, present, bytes, version text, removable (optional)."""
    import atlas_closeup as ac
    import atlas_geo as ag
    import atlas_maria as am
    import atlas_names as an
    out = []
    names = None
    if os.path.exists(an.GAZ_JSON):
        try:
            names = len(an.load_features(lambda *a: None, sites=False))
        except (OSError, ValueError, SystemExit):
            names = None
    out.append(dict(key='names', name='IAU names', use='every name, its position and size',
                    present=os.path.exists(an.GAZ_DBF), bytes=_size(an.GAZ_DIR),
                    version=(f'{names} features, ' if names else '') + f'from USGS, {_when(an.GAZ_DBF) or "not yet"}',
                    removable=False, refreshable=True))
    wac = [os.path.join(ag.DATA, 'wac_emp_643', f'WAC_EMP_643NM_{t}_064P.TIF') for t in ag.REF_TILES]
    near = os.path.join(ag.DATA, 'wac_emp_643_nearside.png')
    out.append(dict(key='albedo', name='LROC WAC albedo mosaic', use='positioning every photo',
                    present=all(os.path.exists(p) for p in wac) or os.path.exists(near),
                    bytes=sum(_size(p) for p in wac) + _size(near), version='LROC PDS, fixed (checked by sha256)',
                    removable=False, refreshable=False))
    for ppd, use, optional in ((16, 'the lit relief for full disks; elevation profiles', False),
                               (64, 'close-ups; finer elevation profiles', True)):
        p = os.path.join(ag.DATA, 'lola', f'ldem_{ppd}.img')
        out.append(dict(key=f'lola{ppd}', name=f'LOLA elevation, {ppd} px/°', use=use, present=os.path.exists(p),
                        bytes=_size(p), version='LOLA PDS, fixed (checked by sha256)', removable=optional,
                        refreshable=False))
    out.append(dict(key='maria', name='LROC mare outlines', use='the outlines of maria, lakes and marshes',
                    present=os.path.exists(am.ZIP) or os.path.exists(am.CACHE), bytes=_size(am.FOLDER),
                    version='Nelson et al. 2014, fixed (checked by sha256)', removable=True, refreshable=False))
    out.append(dict(key='cache', name='Cache', use='tile pyramids and thumbnails: rebuilt when needed',
                    present=os.path.isdir(CACHE), bytes=_size(CACHE), version=None, removable=True, refreshable=False))
    return out


def remove(key, keep=()):
    """Remove an optional data set, or empty the cache (except keep: the tiles of a photo that is open). Returns the
    bytes freed. It comes back, downloaded or rebuilt, the next time something needs it."""
    import atlas_geo as ag
    import atlas_maria as am
    if key == 'cache':
        from atlas_view import evict_cache
        before = _size(CACHE)
        evict_cache(limit=0, keep=keep)
        return max(0, before - _size(CACHE))
    paths = {'lola64': os.path.join(ag.DATA, 'lola', 'ldem_64.img'), 'maria': am.FOLDER}
    if key not in paths:
        raise ValueError(f'{key} cannot be removed (use one of cache, {", ".join(paths)})')
    p, freed = paths[key], _size(paths[key])
    if os.path.isdir(p):
        shutil.rmtree(p, ignore_errors=True)
    elif os.path.exists(p):
        os.remove(p)
    return freed


def refresh_names(log=print):
    """Fetch the IAU list again and rebuild the names from it. The list in use stays until the new one is complete
    and readable. Returns (features before, after)."""
    import atlas_names as an
    before = None
    try:
        before = len(an.load_features(lambda *a: None, sites=False))
    except (OSError, ValueError, SystemExit):
        pass
    an._download(log)                                     # through a temporary file: the old list stays until then
    if os.path.exists(an.GAZ_JSON):
        os.remove(an.GAZ_JSON)                            # rebuilt from the new table on the next read
    after = len(an.load_features(log, sites=False))
    return before, after


def human(n):
    return f'{n / 1e9:.2f} GB' if n >= 1e9 else f'{n / 1e6:.0f} MB' if n >= 1e6 else f'{n / 1e3:.0f} kB' if n else '—'
