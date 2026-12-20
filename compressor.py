"""
Core logic: recompress the images inside a comic archive and write a CBZ.

Only depends on Qt (QImage) and, for RAR/7z input, calibre.extract, so it can
run inside calibre's job thread.
"""

import os
import posixpath
import shutil
import tempfile
import zipfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor

try:
    from qt.core import QBuffer, QByteArray, QImage, QImageWriter, QIODevice, QPainter, Qt
except ImportError:
    from PyQt5.Qt import QBuffer, QByteArray, QImage, QImageWriter, QIODevice, QPainter, Qt

IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff'}
INCOMPATIBLE_EXTS = {'.webp', '.bmp', '.tif', '.tiff'}
EXT_FOR = {'jpeg': '.jpg', 'webp': '.webp', 'png': '.png'}


def writable_formats():
    return {bytes(f).decode('ascii', 'ignore').lower() for f in QImageWriter.supportedImageFormats()}


class Options:

    def __init__(self, output_format='jpeg', quality=80, max_width=0, max_height=0,
                 auto_grayscale=True, threads=0):
        self.output_format = output_format
        self.quality = int(quality)
        self.max_width = int(max_width)
        self.max_height = int(max_height)
        self.auto_grayscale = bool(auto_grayscale)
        self.threads = int(threads) or max(1, min(8, os.cpu_count() or 2))

    @classmethod
    def from_prefs(cls, prefs):
        return cls(prefs['output_format'], prefs['quality'], prefs['max_width'],
                   prefs['max_height'], prefs['auto_grayscale'], prefs['threads'])


# ---------------------------------------------------------------- images ---

def _looks_grayscale(img, tolerance=12):
    """True if every pixel of a small thumbnail is (nearly) neutral gray."""
    if img.isGrayscale():
        return True
    thumb = img.scaled(96, 96, Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.FastTransformation)
    thumb = thumb.convertToFormat(QImage.Format.Format_RGB32)
    ptr = thumb.constBits()
    nbytes = thumb.sizeInBytes() if hasattr(thumb, 'sizeInBytes') else thumb.byteCount()
    ptr.setsize(nbytes)
    data = bytes(ptr)
    # Format_RGB32 is stored as B, G, R, 0xFF in memory (little endian)
    for i in range(0, len(data), 4):
        b, g, r = data[i], data[i + 1], data[i + 2]
        if max(r, g, b) - min(r, g, b) > tolerance:
            return False
    return True


def _encode(img, fmt, quality):
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    w = QImageWriter(buf, fmt.encode('ascii'))
    if fmt == 'png':
        w.setQuality(0)            # 0 = strongest PNG compression in Qt
    else:
        w.setQuality(quality)
    if fmt == 'jpeg':
        if hasattr(w, 'setOptimizedWrite'):
            w.setOptimizedWrite(True)
        if hasattr(w, 'setProgressiveScanWrite'):
            w.setProgressiveScanWrite(True)
    ok = w.write(img)
    buf.close()
    return bytes(ba.data()) if ok else None


def _flatten_alpha(img):
    out = QImage(img.size(), QImage.Format.Format_RGB32)
    out.fill(Qt.GlobalColor.white)
    p = QPainter(out)
    p.drawImage(0, 0, img)
    p.end()
    return out


def process_image(name, data, opts, can_write):
    """Return (new_name, new_bytes, changed). Never returns a bigger file
    unless the page was resized."""
    ext = posixpath.splitext(name)[1].lower()
    img = QImage()
    if not img.loadFromData(data) or img.isNull():
        return name, data, False

    src_fmt = {'.jpg': 'jpeg', '.jpeg': 'jpeg', '.png': 'png', '.webp': 'webp',
               '.bmp': 'bmp', '.tif': 'tiff', '.tiff': 'tiff'}.get(ext, 'jpeg')
    target = opts.output_format
    if target == 'keep':
        target = src_fmt if src_fmt in ('jpeg', 'png') else 'jpeg'
    if target not in can_write:
        target = 'jpeg'

    resized = False
    w, h = img.width(), img.height()
    mw = opts.max_width or w
    mh = opts.max_height or h
    if w > mw or h > mh:
        img = img.scaled(mw, mh, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
        resized = True

    if opts.auto_grayscale and not img.hasAlphaChannel() and _looks_grayscale(img):
        img = img.convertToFormat(QImage.Format.Format_Grayscale8)
    elif target == 'jpeg' and img.hasAlphaChannel():
        img = _flatten_alpha(img)

    out = _encode(img, target, opts.quality)
    if out is None:
        return name, data, False
    # Pages in a format many readers (e.g. Kobo) cannot open must be converted
    # even if the result is bigger
    must_convert = src_fmt != target and ext not in ('.jpg', '.jpeg', '.png')
    if not resized and not must_convert and len(out) >= len(data):
        return name, data, False      # already well compressed, keep it

    new_ext = EXT_FOR[target]
    if ext == '.jpeg' and new_ext == '.jpg':
        new_ext = '.jpeg'
    new_name = name[:len(name) - len(ext)] + new_ext if ext != new_ext else name
    return new_name, out, True


# -------------------------------------------------------------- archives ---

def _read_entries(path, workdir):
    """Yield (archive_name, loader) in archive order, plus archive comment."""
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        zf = None

    if zf is not None:
        names = [i.filename for i in zf.infolist() if not i.is_dir()]
        return names, (lambda n: zf.read(n)), zf.comment, zf.close

    # RAR / 7z (or a misnamed archive): let calibre unpack it
    from calibre import extract
    extract(path, workdir)
    names = []
    for root, dirs, files in os.walk(workdir):
        dirs.sort()
        for f in sorted(files):
            full = os.path.join(root, f)
            names.append(os.path.relpath(full, workdir).replace(os.sep, '/'))
    comment = b''
    try:
        with open(path, 'rb') as f:
            is_rar = f.read(3) == b'Rar'
        if is_rar:
            from calibre.utils.unrar import comment as rar_comment
            comment = (rar_comment(path) or '').encode('utf-8')
    except Exception:
        pass

    def load(n):
        with open(os.path.join(workdir, *n.split('/')), 'rb') as f:
            return f.read()
    return names, load, comment, (lambda: None)


def compress_archive(src_path, dest_path, opts, abort=None, progress=None, log=None):
    """Compress src_path (CBZ/CBR/CB7) into dest_path (CBZ).

    Returns dict(pages, changed, old_size, new_size)."""
    can_write = writable_formats()
    if opts.output_format == 'webp' and 'webp' not in can_write and log:
        log.warn('This calibre build cannot write WebP, using JPEG instead')

    workdir = tempfile.mkdtemp(prefix='comic_compress_')
    try:
        names, load, comment, close = _read_entries(src_path, workdir)
        try:
            taken = set(n.lower() for n in names)
            image_names = [n for n in names
                           if posixpath.splitext(n)[1].lower() in IMAGE_EXTS
                           and not posixpath.basename(n).startswith('.')
                           and '__MACOSX/' not in n]
            results = {}
            total = len(image_names)
            window = opts.threads * 3      # bounds how many pages sit in memory
            with ThreadPoolExecutor(max_workers=opts.threads) as pool:
                pending = deque()
                done = 0
                for n in image_names:
                    if abort is not None and abort.is_set():
                        raise KeyboardInterrupt('Aborted')
                    # archive reads stay on this thread (zipfile is not thread safe)
                    pending.append((n, pool.submit(_safe, process_image, n, load(n), opts, can_write, log)))
                    while len(pending) >= window:
                        pn, fut = pending.popleft()
                        results[pn] = _shrink_result(fut.result())
                        done += 1
                        if progress:
                            progress(done, total)
                while pending:
                    pn, fut = pending.popleft()
                    results[pn] = _shrink_result(fut.result())
                    done += 1
                    if progress:
                        progress(done, total)

            changed = 0
            converted = 0      # pages turned from WebP/BMP/TIFF into JPEG/PNG
            with zipfile.ZipFile(dest_path, 'w', allowZip64=True) as out:
                if comment:
                    out.comment = comment
                for n in names:
                    if n in results:
                        new_name, data, was_changed = results[n]
                        if data is None:
                            data = load(n)
                        if was_changed and new_name != n:
                            if new_name.lower() in taken:   # name clash, keep the original page
                                new_name, data = n, load(n)
                            else:
                                taken.add(new_name.lower())
                        changed += was_changed
                        if (was_changed and posixpath.splitext(n)[1].lower() in INCOMPATIBLE_EXTS
                                and posixpath.splitext(new_name)[1].lower() in ('.jpg', '.jpeg', '.png')):
                            converted += 1
                        out.writestr(_zinfo(new_name), data, compress_type=zipfile.ZIP_STORED)
                    else:
                        data = load(n)
                        ext = posixpath.splitext(n)[1].lower()
                        ctype = zipfile.ZIP_STORED if ext in IMAGE_EXTS or ext == '.gif' else zipfile.ZIP_DEFLATED
                        out.writestr(_zinfo(n), data, compress_type=ctype)
        finally:
            close()
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    return {'pages': len(image_names), 'changed': changed, 'converted': converted,
            'old_size': os.path.getsize(src_path), 'new_size': os.path.getsize(dest_path)}


def _safe(func, n, data, opts, can_write, log):
    try:
        return func(n, data, opts, can_write)
    except Exception as e:
        if log:
            log.warn('Could not process page %s: %s' % (n, e))
        return n, data, False


def _shrink_result(r):
    # Unchanged pages: drop the bytes, they are re-read when writing
    name, data, changed = r
    return (name, data, True) if changed else (name, None, False)


def _zinfo(name):
    zi = zipfile.ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))
    zi.external_attr = 0o644 << 16
    return zi
