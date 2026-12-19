"""What an export says about itself, inside the file: an XMP packet (and, in a TIFF, an ImageDescription), so a photo
library shows the capture time, a title and description and the names in the picture as keywords, and a script can
read where on the Moon the picture is. OpenCV writes the pixels; this adds the metadata to the file it wrote:

- JPEG: an APP1 segment ("http://ns.adobe.com/xap/1.0/"), after the JFIF header;
- PNG: an iTXt chunk with the keyword "XML:com.adobe.xmp", before the first IDAT;
- TIFF (classic, either byte order): a copy of the first IFD at the end of the file with tags 270 and 700 added,
  the header pointed at it. A BigTIFF is left as it is.

Nothing here is allowed to spoil an export: a file it does not understand is left untouched (embed() returns False).
"""
import struct
import zlib
from xml.sax.saxutils import escape

NS = 'https://github.com/kvandebeek/lunaratlas/ns/1.0/'      # our own fields: where on the Moon the picture is
MAX_KEYWORDS = 400                                          # a whole-disk export names thousands; the biggest first
MAX_FACTS = 40                                              # the fact cards in the picture (atlas_render.MAX_CARDS)


def xmp_packet(meta):
    """An XMP packet (bytes, UTF-8) from meta: title, description, keywords (list), created (ISO 8601 UTC),
    tool, 'moon' (a dict of numbers and short texts, written as lunaratlas:NAME), and 'facts': the fact cards in the
    picture, each one line with its sources' full addresses (lunaratlas:factCards, in order)."""
    def alt(v):
        return f'<rdf:Alt><rdf:li xml:lang="x-default">{escape(v)}</rdf:li></rdf:Alt>'
    props = []
    if meta.get('title'):
        props.append(f'<dc:title>{alt(meta["title"])}</dc:title>')
    if meta.get('description'):
        props.append(f'<dc:description>{alt(meta["description"])}</dc:description>')
    kw = [k for k in meta.get('keywords') or [] if isinstance(k, str) and k][:MAX_KEYWORDS]
    if kw:
        props.append('<dc:subject><rdf:Bag>' + ''.join(f'<rdf:li>{escape(k)}</rdf:li>' for k in kw) + '</rdf:Bag></dc:subject>')
    if meta.get('created'):
        props.append(f'<exif:DateTimeOriginal>{escape(meta["created"])}</exif:DateTimeOriginal>')
        props.append(f'<xmp:CreateDate>{escape(meta["created"])}</xmp:CreateDate>')
    if meta.get('tool'):
        props.append(f'<xmp:CreatorTool>{escape(meta["tool"])}</xmp:CreatorTool>')
    facts = [f for f in meta.get('facts') or [] if isinstance(f, str) and f][:MAX_FACTS]
    if facts:
        props.append('<lunaratlas:factCards><rdf:Seq>' + ''.join(f'<rdf:li>{escape(f)}</rdf:li>' for f in facts)
                     + '</rdf:Seq></lunaratlas:factCards>')
    for k, v in (meta.get('moon') or {}).items():
        if v is not None and k.isidentifier():
            props.append(f'<lunaratlas:{k}>{escape(str(v))}</lunaratlas:{k}>')
    body = ('<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>'
            '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:exif="http://ns.adobe.com/exif/1.0/" '
            f'xmlns:lunaratlas="{NS}">' + ''.join(props) + '</rdf:Description></rdf:RDF></x:xmpmeta>'
            '<?xpacket end="w"?>')
    return body.encode('utf-8')


# ---------------------------------------------------------------- per format
def _jpeg(data, xmp):
    if data[:2] != b'\xff\xd8':
        return None
    seg = b'http://ns.adobe.com/xap/1.0/\x00' + xmp
    if len(seg) + 2 > 0xFFFF:
        return None
    at = 2
    if data[2:4] == b'\xff\xe0':                              # after the JFIF APP0, where readers expect it
        at = 4 + struct.unpack('>H', data[4:6])[0]
    return data[:at] + b'\xff\xe1' + struct.pack('>H', len(seg) + 2) + seg + data[at:]


def _png(data, xmp):
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        return None
    at = 8
    while at + 8 <= len(data):                                # before the first IDAT
        n, kind = struct.unpack('>I4s', data[at:at + 8])
        if kind == b'IDAT':
            break
        at += 12 + n
    else:
        return None
    body = b'XML:com.adobe.xmp\x00\x00\x00\x00\x00' + xmp     # keyword, not compressed, no language, no translation
    chunk = struct.pack('>I', len(body)) + b'iTXt' + body + struct.pack('>I', zlib.crc32(b'iTXt' + body) & 0xFFFFFFFF)
    return data[:at] + chunk + data[at:]


def _tiff(data, xmp, description):
    if data[:4] not in (b'II*\x00', b'MM\x00*'):
        return None                                           # BigTIFF (43) or not a TIFF: left alone
    e = '<' if data[:2] == b'II' else '>'
    ifd = struct.unpack(e + 'I', data[4:8])[0]
    n = struct.unpack(e + 'H', data[ifd:ifd + 2])[0]
    entries = {}
    for i in range(n):
        raw = data[ifd + 2 + 12 * i: ifd + 14 + 12 * i]
        entries[struct.unpack(e + 'H', raw[:2])[0]] = raw
    nxt = data[ifd + 2 + 12 * n: ifd + 6 + 12 * n]
    out = bytearray(data)
    if len(out) % 2:
        out += b'\x00'

    def put(tag, typ, payload):                              # the value at the end of the file, then the entry
        if len(payload) <= 4:
            value = payload.ljust(4, b'\x00')
        else:
            value = struct.pack(e + 'I', len(out))
            out.extend(payload)
            if len(out) % 2:
                out.append(0)
        entries[tag] = struct.pack(e + 'HHI', tag, typ, len(payload)) + value
    if description:
        put(270, 2, description.encode('ascii', 'replace') + b'\x00')     # ASCII
    put(700, 1, xmp)                                         # BYTE: the XMP packet
    new = len(out)
    out += struct.pack(e + 'H', len(entries)) + b''.join(entries[t] for t in sorted(entries)) + nxt
    out[4:8] = struct.pack(e + 'I', new)
    if len(out) >= 2 ** 32:
        return None
    return bytes(out)


def _append_tiff(fh, xmp, description):
    header = fh.read(8)
    if header[:4] not in (b'II*\0', b'MM\0*'):
        return False
    order = '<' if header[:2] == b'II' else '>'
    fh.seek(struct.unpack(order + 'I', header[4:])[0])
    count = fh.read(2)
    if len(count) != 2:
        return False
    n, = struct.unpack(order + 'H', count)
    table = fh.read(n * 12 + 4)
    if len(table) != n * 12 + 4 or n > 65533:
        return False
    entries = {struct.unpack(order + 'H', table[i:i+2])[0]: table[i:i+12] for i in range(0, n * 12, 12)}
    end = fh.seek(0, 2)
    payload = bytearray(end % 2)
    for tag, kind, data in [(270, 2, description.encode('ascii', 'replace') + b'\0' if description else None), (700, 1, xmp)]:
        if not data:
            continue
        if end + len(payload) + len(data) + len(table) + 32 >= 2 ** 32:
            return False
        value = data.ljust(4, b'\0') if len(data) <= 4 else struct.pack(order + 'I', end + len(payload))
        entries[tag] = struct.pack(order + 'HHI', tag, kind, len(data)) + value
        payload.extend(data)
        payload.extend(b'\0' * (len(payload) % 2))
    fh.write(payload)
    offset = fh.tell()
    fh.write(struct.pack(order + 'H', len(entries)) + b''.join(entries[k] for k in sorted(entries)) + table[-4:])
    fh.seek(4)
    fh.write(struct.pack(order + 'I', offset))
    return True


def embed(path, meta):
    """Add meta (see xmp_packet) to the image file at path, in place. True when it was added, False when the file is
    of a kind this does not change (it is then left exactly as it was)."""
    xmp = xmp_packet(meta)
    with open(path, 'r+b') as fh:
        start = fh.read(4)
        fh.seek(0)
        if start[:2] in (b'II', b'MM'):
            return _append_tiff(fh, xmp, meta.get('description'))
        data = fh.read()
    if data[:2] == b'\xff\xd8':
        new = _jpeg(data, xmp)
        if new is None and meta.get('facts'):
            short = dict(meta, facts=['Full citations in ' + meta.get('sources_file', 'the companion sources file')])
            new = _jpeg(data, xmp_packet(short))
            if new is None:
                new = _jpeg(data, xmp_packet(dict(short, keywords=[])))
    elif data[:4] == b'\x89PNG':
        new = _png(data, xmp)
    else:
        new = _tiff(data, xmp, meta.get('description'))
    if new is None:
        return False
    with open(path, 'wb') as fh:
        fh.write(new)
    return True


# ---------------------------------------------------------------- reading it back (the tests, and anyone curious)
def read_xmp(path):
    """The XMP packet in an image file, as text, or None."""
    with open(path, 'rb') as fh:
        data = fh.read()
    a = data.find(b'<?xpacket begin=')
    b = data.find(b'<?xpacket end=', a)
    return None if a < 0 or b < 0 else data[a:data.index(b'?>', b) + 2].decode('utf-8')
