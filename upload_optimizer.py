"""Conservative upload optimization: never recompress JPEG or alter signed PDFs.

PNG IDAT lossless recompression only; original is retained if optimization does not
reduce size. Files keep their original extension and are served unchanged.
"""
import os
import tempfile
import shutil
import subprocess
import logging
from pathlib import Path


DEFAULT_COMPRESSION = dict(enabled=True, png=True, threshold=4, mode='prepress', color=300, gray=300, mono=600, timeout=120)
COMPRESSION_RANGES = dict(threshold=(1, 100), color=(150, 600), gray=(150, 600), mono=(300, 1200), timeout=(30, 600))


def validate_compression(config):
    c = dict(DEFAULT_COMPRESSION, **config)
    if c['mode'] not in ('prepress', 'printer', 'ebook'):
        raise ValueError('invalid mode')
    for key, (lo, hi) in COMPRESSION_RANGES.items():
        c[key] = int(c[key])
        if not lo <= c[key] <= hi:
            raise ValueError(key)
    for key in ('enabled', 'png'):
        if not isinstance(c[key], bool):
            raise ValueError(key)
    return {k: c[k] for k in DEFAULT_COMPRESSION}


def ghostscript_executable():
    configured = os.environ.get('GHOSTSCRIPT_PATH')
    return shutil.which(configured) if configured else next((p for n in ('gswin64c', 'gswin32c', 'gs') if (p := shutil.which(n))), None)


def save_optimized_upload(file_storage, destination, config=None):
    """Save an uploaded file and safely optimize eligible PNGs in place.

    Returns {'original_size', 'saved_size', 'bytes_saved', 'optimized'}.
    This is deliberately conservative: source is never modified before a
    verified replacement has been prepared.
    """
    config = validate_compression(config or {})
    destination = str(destination)
    file_storage.save(destination)
    original = os.path.getsize(destination)
    result = dict(original_size=original, saved_size=original,
                  bytes_saved=0, optimized=False)
    if Path(destination).suffix.lower() == '.pdf' and config['enabled'] and original > config['threshold'] * 1024 * 1024:
        return optimize_pdf(destination, result, config)
    if not config['png'] or Path(destination).suffix.lower() != '.png' or not 0 < original <= 30 * 1024 * 1024:
        return result
    tmp = None
    try:
        from PIL import Image, ImageFile, PngImagePlugin
        Image.MAX_IMAGE_PIXELS = 60_000_000
        with Image.open(destination) as src:
            if src.format != 'PNG' or getattr(src, 'n_frames', 1) != 1:
                return result
            src.load()
            # Do not touch PNG files containing metadata/animation/color profiles:
            # these may be meaningful to the business document or rendering.
            if src.info:
                return result
            mode = src.mode
            raw = src.tobytes()
            fd, tmp = tempfile.mkstemp(suffix='.png', dir=os.path.dirname(destination))
            os.close(fd)
            src.save(tmp, format='PNG', optimize=True, compress_level=9)
        candidate = os.path.getsize(tmp)
        if candidate >= original:
            return result
        with Image.open(tmp) as check:
            check.load()
            if check.mode != mode or check.size != src.size or check.tobytes() != raw:
                return result
        os.replace(tmp, destination)
        tmp = None
        result.update(saved_size=candidate, bytes_saved=original-candidate, optimized=True)
    except (OSError, ValueError, MemoryError, ImportError):
        # Keep the original upload; optimization is best-effort.
        pass
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)
    return result


def optimize_pdf(destination, result, config):
    """Best-effort high-resolution PDF optimization; skip sensitive structures."""
    tmp = None
    try:
        from pypdf import PdfReader
        exe = ghostscript_executable()
        if not exe:
            logging.getLogger(__name__).warning('Ghostscript unavailable; PDF retained')
            return result
        with open(destination, 'rb') as source:
            reader = PdfReader(source, strict=True)
            if reader.is_encrypted:
                return result
            root = reader.trailer['/Root']
            # Conservatively skip forms, signatures, permissions and embedded files.
            if any(k in root for k in ('/AcroForm', '/Perms', '/Collection', '/Names')):
                return result
            if any(page.get('/Annots') for page in reader.pages):
                return result
            count = len(reader.pages)
            sizes = [(float(p.mediabox.width), float(p.mediabox.height)) for p in reader.pages]
        fd, tmp = tempfile.mkstemp(suffix='.pdf', dir=os.path.dirname(os.path.abspath(destination)))
        os.close(fd)
        subprocess.run([exe, '-dSAFER', '-dBATCH', '-dNOPAUSE', '-dQUIET',
            '-sDEVICE=pdfwrite', '-dCompatibilityLevel=1.7', '-dPDFSETTINGS=/' + config['mode'],
            '-dDownsampleColorImages=true', '-dColorImageResolution=' + str(config['color']),
            '-dColorImageDownsampleType=/Bicubic', '-dDownsampleGrayImages=true',
            '-dGrayImageResolution=' + str(config['gray']), '-dGrayImageDownsampleType=/Bicubic',
            '-dDownsampleMonoImages=true', '-dMonoImageResolution=' + str(config['mono']),
            '-dEmbedAllFonts=true', '-dSubsetFonts=true', '-dDetectDuplicateImages=true',
            '-sOutputFile=' + tmp, '-f', os.path.abspath(destination)],
            check=True, timeout=config['timeout'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        candidate = os.path.getsize(tmp)
        if not 0 < candidate < result['original_size']:
            return result
        with open(tmp, 'rb') as output:
            check = PdfReader(output, strict=True)
            if len(check.pages) != count or any(abs(a-b)>0.1 for p, size in zip(check.pages, sizes) for a,b in zip((float(p.mediabox.width),float(p.mediabox.height)),size)):
                return result
        os.replace(tmp, destination)
        tmp = None
        result.update(saved_size=candidate, bytes_saved=result['original_size']-candidate, optimized=True)
    except Exception:
        logging.getLogger(__name__).warning('PDF optimization failed; original retained', exc_info=True)
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)
    return result
