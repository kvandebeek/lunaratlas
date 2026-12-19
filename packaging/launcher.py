"""Entry point of the packaged LunarAtlas: without arguments the browser launcher (`lunaratlas.py app`), with a
lunaratlas.py subcommand that command (the launcher runs locate and export this way, in their own process)."""
import os
import sys


def log_to_file():
    """A windowed app has no terminal: its output goes to lunaratlas.log in the app's data folder."""
    from atlas_paths import user_dir
    d = user_dir('data')
    os.makedirs(d, exist_ok=True)
    f = open(os.path.join(d, 'lunaratlas.log'), 'a', encoding='utf-8', buffering=1)
    sys.stdout = sys.stderr = f


def certificates():
    """HTTPS for the first-use downloads: the bundled Python would look for the build machine's certificate file."""
    try:
        import certifi
    except ImportError:
        return
    os.environ['SSL_CERT_FILE'] = certifi.where()          # not setdefault: an inherited variable must not swap the trust store
    os.environ.pop('SSL_CERT_DIR', None)


def system_libraries():
    """Programs LunarAtlas starts get the user's own library path, not the bundle's (issue #3).

    On Linux the PyInstaller bootloader points LD_LIBRARY_PATH at _internal/, and every child inherits it: the
    browser opened through xdg-open, kde-open or gio, and the file manager. A desktop's own programs then load
    the bundled libstdc++.so.6, older than the one they were built for, and fail ("GLIBCXX_3.4.32 not found").
    The bootloader keeps the original value in LD_LIBRARY_PATH_ORIG. Undoing it here does not affect this
    process: the dynamic loader read the variable once, at start. An export job is the packaged executable
    again, so it goes through the bootloader and gets the bundle's path back."""
    bundle = getattr(sys, '_MEIPASS', None)
    if not getattr(sys, 'frozen', False) or not bundle:
        return
    for var in ('LD_LIBRARY_PATH', 'LIBPATH'):           # LIBPATH: the same thing on AIX
        orig = os.environ.pop(var + '_ORIG', None)
        if orig is not None:
            os.environ[var] = orig
        elif bundle in os.environ.get(var, ''):          # set by the bootloader, there was nothing before it
            del os.environ[var]                          # (never a user's own path, where it did not touch it)


def main():
    system_libraries()
    certificates()
    args = [a for a in sys.argv[1:] if not a.startswith('-psn_')]      # macOS Finder's process serial number
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except AttributeError:                                          # None (windowed) or not a text stream
            pass
    import lunaratlas                                    # COMMANDS: lunaratlas.py's own sub-commands, the single
    if args[:1] == ['--version']:                        # asked by another program (LunarMosaic): answer, start nothing
        return lunaratlas.main(args)
    if not args or args[0] not in lunaratlas.COMMANDS:   # source of truth, so a new one is never missed here
        if sys.stdout is None or not sys.stdout.isatty():
            log_to_file()
        # an app window when pywebview is built in; else the browser, and then the launcher stops by itself
        # three minutes after its last page was closed
        args = ['app', '--idle-exit', '180'] + args
    lunaratlas.main(args)


if __name__ == '__main__':
    main()
