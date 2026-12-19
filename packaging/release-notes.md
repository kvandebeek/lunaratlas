LunarAtlas puts official lunar feature names on your own photos of the Moon.

**[Full manual](https://github.com/kvandebeek/lunaratlas/wiki)** · [Your first photo](https://github.com/kvandebeek/lunaratlas/wiki/Your-first-photo) · [Troubleshooting](https://github.com/kvandebeek/lunaratlas/wiki/Troubleshooting)

## What's new in {VERSION}

- Explore lunar features with **K** and place cited fact cards on your photo. Exports include a sources file when needed.
- Receive TIFFs from compatible LunarMosaic builds with capture time and image scale when available.
- Protect edits during photo switches and conflicting saves, preserve changed export files and stop batches during copying.
- Check manual landmark fits and warn early when a mosaic exceeds processing limits.

**Keep photos with fact cards in LunarAtlas {VERSION} or later.** Earlier releases can erase cards when saving other edits.
The desktop downloads below contain LunarAtlas only.

## Which file

| Your computer | Download |
|---|---|
| **macOS**, Apple silicon (M1 and later) | `LunarAtlas-{VERSION}-macos-arm64.dmg` |
| **macOS**, Intel | `LunarAtlas-{VERSION}-macos-x64.dmg` |
| **Windows**, 64-bit | `LunarAtlas-{VERSION}-windows-setup.exe` |
| **Linux**, 64-bit | `LunarAtlas-{VERSION}-linux-x64.tar.gz` |

Not sure which Mac you have? Apple menu → **About This Mac**. "Apple M1" or later is `arm64`, "Intel" is `x64`.

## Install and verify

- **macOS** — Open the disk image and drag LunarAtlas to Applications.
- **Windows** — Run the per-user installer.
- **Linux** — Extract the archive and run `./LunarAtlas` inside the extracted folder.

The macOS apps are ad hoc signed. The Windows installer has no publisher certificate.
Your operating system may show a warning. Check the source of the download and compare
its SHA-256 checksum with `SHA256SUMS.txt` from this release. If they differ, discard the download.

[Installation and checksum instructions](https://github.com/kvandebeek/lunaratlas/wiki/Installing)

## First run

The first full-disk photo downloads about 145 MB of lunar maps and names. The first close-up needs
about 530 MB more. The default photo folder is `Pictures/LunarAtlas`. Images sent by a compatible
LunarMosaic build stay in the project’s LunarAtlas folder. Keep the TIFF and its adjacent files together.

[Source code for {VERSION}](https://github.com/kvandebeek/lunaratlas/tree/{TAG})
