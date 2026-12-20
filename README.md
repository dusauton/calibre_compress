# Comic Compressor (Calibre plugin)

Version 1.1.0

A Calibre plugin that shrinks CBZ, CBR and CB7 comics and manga, and can remove duplicate formats from your library.

## Features

- Recompresses page images, optionally scales down very tall pages, and stores black-and-white pages as grayscale (great for manga).
- Always saves the result as CBZ. ComicInfo.xml, other non-image files and Calibre metadata are kept.
- Kobo friendly: JPEG output by default, and WebP, BMP and TIFF pages are always converted to JPEG.
- Only replaces a book when the new file is meaningfully smaller (5% by default) or had pages converted.
- Optionally removes the old CBR/CB7 format after the CBZ is created, or keeps the original as a backup.
- "Delete a duplicate format" tool (for example, the EPUB of a manga that also exists as CBZ). It shows a preview, asks for confirmation, and uses Calibre's trash.
- Runs in the background so Calibre stays responsive.

## Install

1. Get `Comic_Compressor.zip`, or build it from this repository with the command below (the files must be at the top level of the zip, not inside a folder).
2. In Calibre, open **Preferences > Plugins > Load plugin from file** and pick the zip.
3. Restart Calibre.
4. Add the **Comic Compressor** button to a toolbar via **Preferences > Toolbars & menus** if it doesn't appear automatically.

To build the zip from a clone:

```sh
zip -r Comic_Compressor.zip __init__.py ui.py config.py compressor.py remove_formats.py plugin-import-name-comic_compressor.txt images
```

## Use

Select some comics, click **Comic Compressor** and choose **Compress selected comics**. Settings (format, quality, max page size, minimum saving) are under the button's **Settings...** menu entry.

Requires Calibre 5.0 or newer.
