# Installing

LunarAtlas comes as an ordinary app. You do not need Python, a terminal, or any other software.

[Download the latest release](https://github.com/kvandebeek/lunaratlas/releases/latest). For LunarAtlas **1.2.1 – Copernicus**, choose the file for your computer.

| Your computer | Download | What to do |
|---|---|---|
| **macOS**, Apple silicon | `LunarAtlas-1.2.1-macos-arm64.dmg` | Open it, drag **LunarAtlas** to Applications. |
| **macOS**, Intel | `LunarAtlas-1.2.1-macos-x64.dmg` | The same. |
| **Windows** | `LunarAtlas-1.2.1-windows-setup.exe` | Run it. It installs for you alone and needs no administrator rights. |
| **Linux**, 64-bit | `LunarAtlas-1.2.1-linux-x64.tar.gz` | Unpack it, then run `./LunarAtlas`, or `./install.sh` to get a menu entry. |

Not sure which Mac you have? Apple menu → **About This Mac**. "Apple M1" or later means `arm64`;
"Intel" means `x64`.

## Before you open the app

The macOS builds are ad hoc signed and the Windows installer has no publisher certificate.
Your computer may display a warning. Check that the download came from the project’s GitHub release
and compare its SHA-256 checksum with the release file. If the checksum differs or the system reports
a damaged file, discard that copy and download it again.

Download `SHA256SUMS.txt` from the same release into the same folder as the installer.
In a terminal in that folder, use the command for your system.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS.txt      # macOS
sha256sum --ignore-missing -c SHA256SUMS.txt          # Linux
```

```powershell
Get-FileHash LunarAtlas-1.2.1-windows-setup.exe     # Windows; compare with the line in SHA256SUMS.txt
```

On macOS or Linux, look for `OK` next to the file you downloaded. On Windows, compare the hash
with the matching line in `SHA256SUMS.txt`.

## Linux desktop setup

Use the x86-64 archive on an Intel or AMD computer. The application includes Python. Extract the archive
in a new folder. From the directory containing the download, you can run these commands.

```sh
tar -xzf LunarAtlas-1.2.1-linux-x64.tar.gz
cd LunarAtlas
./LunarAtlas
```

The viewer opens in your browser. The app processes the photo locally. If no tab opens, leave the
app running and open **Open LunarAtlas.html** in the work folder (normally `~/Pictures/LunarAtlas`).
This also works for browsers installed as Ubuntu Snaps.

For a menu entry, quit the app and run `./install.sh` in the extracted folder as your normal user.
The installer uses `$XDG_DATA_HOME`, normally `~/.local/share`. It installs the app under
`lunaratlas/app`, adds the menu entry and icons, and creates `~/.local/bin/lunaratlas`.
Use the applications menu or that full path if `~/.local/bin` is outside your PATH.
To upgrade, close the app and run the installer from a freshly unpacked copy of the new version.

On KDE, use Shift-drag for box selection if Alt-drag moves windows.

## What happens on the first photo

LunarAtlas downloads its reference data the first time it needs it, and never again:

| | Size | When |
|---|---|---|
| The IAU list of names | ≈ 24 MB | first photo |
| LROC WAC albedo map | ≈ 88 MB (4 parts) | first photo |
| LOLA elevation model, 16 px/degree | ≈ 33 MB | first photo |
| LOLA elevation model, 64 px/degree | ≈ 530 MB | first **close-up** only |

So the first full-disk photo needs about 145 MB and an internet connection. After that you can work
offline, until the first close-up asks for the detailed elevation model.

[Files and folders](Files-and-folders) says where all of this is kept, and how to remove it again.

## Running it from the source instead

If you would rather not use the packaged app, a checkout works the same way. You need Python 3.14 with
numpy, OpenCV and Pillow:

```sh
git clone https://github.com/kvandebeek/lunaratlas
cd lunaratlas
python3 -m pip install -r requirements.txt
python3 lunaratlas/lunaratlas.py app          # the same window the app opens
```

Everything in this manual applies either way. See [The command line](The-command-line) for what else a
checkout gives you, and [`packaging/`](https://github.com/kvandebeek/lunaratlas/tree/main/packaging) if
you want to build the app yourself.

## Uninstalling

Delete the app (macOS: drag it from Applications to the Bin; Windows: Add or remove programs; Linux:
delete the unpacked folder). If you used the Linux installer, also remove the application folder
`lunaratlas/app` and the menu entry `applications/lunaratlas.desktop` under your data home, plus the
launcher link `~/.local/bin/lunaratlas`. That leaves your photos, exports and the downloaded maps alone —
[Files and folders](Files-and-folders) lists them so you can remove those too if you want the space back.
