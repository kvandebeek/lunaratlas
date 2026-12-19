# PyInstaller spec for LunarAtlas: `python3 packaging/build.py` runs it (from any folder).
# One folder with two executables sharing the same libraries: LunarAtlas (windowed, the launcher) and lunaratlas-cli
# (console: what the launcher runs locate/export with, so their output reaches the page on Windows too).
# On macOS the folder becomes LunarAtlas.app.
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, '..'))
SRC = os.path.join(ROOT, 'lunaratlas')
VERSION = os.environ.get('LUNARATLAS_VERSION', '0.1.0')
ICONS = os.path.join(SPECPATH, 'icon')                       # the icon set (icon/README.md)
with open(os.path.join(SRC, 'knowledge', 'knowledge_bundle.json'), encoding='utf-8') as fh:
    KNOWLEDGE_FILES = (*json.load(fh)['files'], 'knowledge_bundle.json')    # the layers the bundle file names, and itself
VERSION_FILE = os.path.join(ROOT, 'build', 'version.txt')    # what the running app knows of its own version
os.makedirs(os.path.dirname(VERSION_FILE), exist_ok=True)
with open(VERSION_FILE, 'w') as fh:
    fh.write(VERSION + '\n')

a = Analysis(
    [os.path.join(SPECPATH, 'launcher.py')],
    pathex=[SRC, ROOT],
    datas=[(os.path.join(SRC, 'viewer', f), 'viewer')          # the whole folder, so a page script never goes missing
           for f in os.listdir(os.path.join(SRC, 'viewer')) if os.path.isfile(os.path.join(SRC, 'viewer', f))]
          + [(os.path.join(SRC, 'fonts', fam, f), os.path.join('fonts', fam))          # bundled label fonts (OFL)
             for fam in sorted(os.listdir(os.path.join(SRC, 'fonts'))) if os.path.isdir(os.path.join(SRC, 'fonts', fam))
             for f in os.listdir(os.path.join(SRC, 'fonts', fam)) if f.endswith(('.ttf', '.txt'))]
          + [(os.path.join(SRC, 'quality_thresholds.json'), '.'),           # the calibrated quality limits
             (VERSION_FILE, '.')]
          # the feature knowledge bundle: its five layers and the version file that hashes them (atlas_knowledge)
          + [(os.path.join(SRC, 'knowledge', f), 'knowledge') for f in KNOWLEDGE_FILES],
    hiddenimports=['lunaratlas', 'atlas_app', 'atlas_view', 'atlas_closeup', 'atlas_ephem', 'atlas_geo', 'atlas_names',
                   'atlas_data', 'atlas_maria', 'atlas_meta', 'atlas_fits', 'atlas_update',
                   'atlas_quality', 'atlas_render', 'atlas_knowledge', 'atlas_paths', 'atlas_equipment', 'tool_settings', 'certifi'],
    excludes=['tkinter', 'matplotlib', 'scipy', 'pandas', 'IPython', 'pytest', 'unittest.mock'],
    noarchive=False,
)
pyz = PYZ(a.pure)
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name='LunarAtlas', console=False,
          argv_emulation=False, upx=False, icon=os.path.join(ICONS, 'windows', 'LunarAtlas.ico'))
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name='lunaratlas-cli', console=True, upx=False,
          icon=os.path.join(ICONS, 'windows', 'LunarAtlas.ico'))
coll = COLLECT(gui, cli, a.binaries, a.datas, name='LunarAtlas', upx=False)

if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='LunarAtlas.app',
        icon=os.path.join(ICONS, 'macos', 'LunarAtlas.icns'),
        bundle_identifier='io.github.kvandebeek.lunaratlas',
        version=VERSION,
        info_plist={
            'CFBundleDisplayName': 'LunarAtlas',
            'CFBundleShortVersionString': VERSION,
            'LSMinimumSystemVersion': '12.0',
            'NSHighResolutionCapable': True,
        },
    )
