"""GS1 DataMatrix (ECC 200) на чистом Python, без сторонних библиотек — для этикеток «Честного знака».

Пример:
    from chestny_znak import datamatrix
    open("code.svg", "w").write(datamatrix.svg(code))           # SVG для сайта/макета
    open("labels.pdf", "wb").write(datamatrix.pdf([code1, code2]))  # PDF 20×20 мм, по коду на страницу


Код маркировки печатается целиком, «с криптохвостом»: 01 GTIN 21 серийник <GS> 91 ключ <GS> 92 крипто.
Символ начинается с FNC1 (признак GS1), разделитель GS (0x1D) кодируется как есть — так требует ЧЗ.
Режим кодирования — ASCII (пары цифр сжимаются), квадратные символы 10×10 … 132×132.
"""

FNC1 = 232
GS = "\x1d"

# размер, кодовых слов данных, слов коррекции, размер области данных, блоков чередования
SIZES = [
    (10, 3, 5, 8, 1), (12, 5, 7, 10, 1), (14, 8, 10, 12, 1), (16, 12, 12, 14, 1), (18, 18, 14, 16, 1),
    (20, 22, 18, 18, 1), (22, 30, 20, 20, 1), (24, 36, 24, 22, 1), (26, 44, 28, 24, 1), (32, 62, 36, 14, 1),
    (36, 86, 42, 16, 1), (40, 114, 48, 18, 1), (44, 144, 56, 20, 1), (48, 174, 68, 22, 1), (52, 204, 84, 24, 2),
    (64, 280, 112, 14, 2), (72, 368, 144, 16, 4), (80, 456, 192, 18, 4), (88, 576, 224, 20, 4),
    (96, 696, 272, 22, 4), (104, 816, 336, 24, 6), (120, 1050, 408, 18, 6), (132, 1304, 496, 20, 8),
]

# Поле Галуа GF(256), порождающий многочлен x^8+x^5+x^3+x^2+1 (301)
EXP, LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 301
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def _mul(a, b):
    return 0 if a == 0 or b == 0 else EXP[LOG[a] + LOG[b]]


def encode_ascii(text, gs1=True):
    data = [FNC1] if gs1 else []
    i = 0
    while i < len(text):
        c = text[i]
        if c.isdigit() and i + 1 < len(text) and text[i + 1].isdigit():
            data.append(130 + int(text[i:i + 2]))
            i += 2
            continue
        code = ord(c)
        if code > 255:
            raise ValueError("В коде маркировки недопустимый символ")
        if code > 127:
            data += [235, code - 127]
        else:
            data.append(code + 1)
        i += 1
    return data


_GEN_LOG = {}


def _gen_log(n):
    """Логарифмы коэффициентов порождающего многочлена (кэш: он одинаков для всех кодов одного размера)."""
    if n not in _GEN_LOG:
        gen = [1]
        for i in range(1, n + 1):  # корни α^1 … α^n
            nxt = [0] * (len(gen) + 1)
            for j, g in enumerate(gen):
                nxt[j] ^= _mul(g, EXP[i])
                nxt[j + 1] ^= g
            gen = nxt
        # gen[k] — коэффициент при x^k, старший gen[n] = 1
        _GEN_LOG[n] = [LOG[g] if g else -1 for g in gen]
    return _GEN_LOG[n]


def _ecc(block, n):
    lg = _gen_log(n)
    rem = [0] * n
    exp = EXP
    for d in block:
        f = d ^ rem[n - 1]
        if f:
            lf = LOG[f]
            for k in range(n - 1, 0, -1):
                g = lg[k]
                rem[k] = rem[k - 1] ^ (exp[lf + g] if g >= 0 else 0)
            rem[0] = exp[lf + lg[0]] if lg[0] >= 0 else 0
        else:
            rem[1:] = rem[:-1]
            rem[0] = 0
    return rem[::-1]


def _codewords(text):
    data = encode_ascii(text)
    for size, ndata, necc, region, blocks in SIZES:
        if len(data) <= ndata:
            break
    else:
        raise ValueError("Код слишком длинный для DataMatrix")
    if len(data) < ndata:  # заполнение: 129, затем псевдослучайные 253-состояния
        data.append(129)
        while len(data) < ndata:
            pos = len(data) + 1
            pad = 129 + ((149 * pos) % 253) + 1
            data.append(pad - 254 if pad > 254 else pad)
    per = necc // blocks
    ecc = [0] * necc
    for b in range(blocks):
        part = data[b::blocks]
        for k, v in enumerate(_ecc(part, per)):
            ecc[b + k * blocks] = v
    return size, region, data + ecc


def _placement(nrow, ncol):
    """Размещение битов кодовых слов (ISO/IEC 16022, приложение F). Ячейка: (номер слова, бит 1..8) или 0/1."""
    grid = [[None] * ncol for _ in range(nrow)]

    def module(row, col, chr_, bit):
        if row < 0:
            row += nrow
            col += 4 - ((nrow + 4) % 8)
        if col < 0:
            col += ncol
            row += 4 - ((ncol + 4) % 8)
        grid[row][col] = (chr_, bit)

    def utah(row, col, c):
        for dr, dc, bit in ((-2, -2, 1), (-2, -1, 2), (-1, -2, 3), (-1, -1, 4), (-1, 0, 5), (0, -2, 6),
                            (0, -1, 7), (0, 0, 8)):
            module(row + dr, col + dc, c, bit)

    def corner(c, cells):
        for bit, (r, cc) in enumerate(cells, 1):
            module(r, cc, c, bit)

    c, row, col = 1, 4, 0
    while True:
        if row == nrow and col == 0:
            corner(c, [(nrow - 1, 0), (nrow - 1, 1), (nrow - 1, 2), (0, ncol - 2), (0, ncol - 1), (1, ncol - 1),
                       (2, ncol - 1), (3, ncol - 1)])
            c += 1
        if row == nrow - 2 and col == 0 and ncol % 4:
            corner(c, [(nrow - 3, 0), (nrow - 2, 0), (nrow - 1, 0), (0, ncol - 4), (0, ncol - 3), (0, ncol - 2),
                       (0, ncol - 1), (1, ncol - 1)])
            c += 1
        if row == nrow - 2 and col == 0 and ncol % 8 == 4:
            corner(c, [(nrow - 3, 0), (nrow - 2, 0), (nrow - 1, 0), (0, ncol - 2), (0, ncol - 1), (1, ncol - 1),
                       (2, ncol - 1), (3, ncol - 1)])
            c += 1
        if row == nrow + 4 and col == 2 and ncol % 8 == 0:
            corner(c, [(nrow - 1, 0), (nrow - 1, ncol - 1), (0, ncol - 3), (0, ncol - 2), (0, ncol - 1),
                       (1, ncol - 3), (1, ncol - 2), (1, ncol - 1)])
            c += 1
        while True:
            if row < nrow and col >= 0 and grid[row][col] is None:
                utah(row, col, c)
                c += 1
            row -= 2
            col += 2
            if not (row >= 0 and col < ncol):
                break
        row += 1
        col += 3
        while True:
            if row >= 0 and col < ncol and grid[row][col] is None:
                utah(row, col, c)
                c += 1
            row += 2
            col -= 2
            if not (row < nrow and col >= 0):
                break
        row += 3
        col += 1
        if not (row < nrow or col < ncol):
            break
    if grid[nrow - 1][ncol - 1] is None:
        grid[nrow - 1][ncol - 1] = grid[nrow - 2][ncol - 2] = 1
        grid[nrow - 1][ncol - 2] = grid[nrow - 2][ncol - 1] = 0
    return grid


def matrix(text):
    """Код маркировки → квадратная матрица 0/1 (1 — тёмный модуль), без поля тишины."""
    size, region, words = _codewords(text)
    regions = size // (region + 2)
    fixed, mapped = _layout(size, region, regions)
    out = [row[:] for row in fixed]
    for r, c, w, shift in mapped:
        out[r][c] = (words[w] >> shift) & 1
    return out


_LAYOUT = {}


def _layout(size, region, regions):
    """Раскладка модулей для размера символа (кэш): постоянные модули и откуда брать каждый бит данных."""
    key = (size, region)
    if key not in _LAYOUT:
        n = region * regions
        grid = _placement(n, n)
        fixed = [[0] * size for _ in range(size)]
        mapped = []
        for r in range(n):
            for c in range(n):
                v = grid[r][c]
                rr, cc = r + 1 + 2 * (r // region), c + 1 + 2 * (c // region)
                if isinstance(v, int):
                    fixed[rr][cc] = v
                else:
                    mapped.append((rr, cc, v[0] - 1, 8 - v[1]))
        for k in range(regions):  # шаблоны поиска: сплошные левая и нижняя, пунктир сверху и справа
            top, left = k * (region + 2), k * (region + 2)
            bottom, right = top + region + 1, left + region + 1
            for i in range(size):
                fixed[i][left] = 1
                fixed[bottom][i] = 1
                fixed[top][i] = 1 if i % 2 == 0 else 0
                fixed[i][right] = 1 if i % 2 == 1 else 0
        # данные не пересекаются с шаблонами поиска — шаблоны пишутся поверх, как и раньше
        border = {(i, j) for i in range(size) for j in range(size)
                  if any(i in (k * (region + 2), k * (region + 2) + region + 1) or j in (k * (region + 2), k * (region + 2) + region + 1)
                         for k in range(regions))}
        mapped = [m for m in mapped if (m[0], m[1]) not in border]
        _LAYOUT[key] = (fixed, mapped)
    return _LAYOUT[key]


def svg(text, module=1.0):
    """SVG без поля тишины; размер задаётся снаружи (width/height в мм)."""
    m = matrix(text)
    size = len(m)
    path = []
    for r, row in enumerate(m):
        c = 0
        while c < size:
            if row[c]:
                start = c
                while c < size and row[c]:
                    c += 1
                path.append(f"M{start} {r}h{c - start}v1h{start - c}z")
            else:
                c += 1
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" shape-rendering="crispEdges">'
            f'<path d="{"".join(path)}"/></svg>')




def pdf(codes, page_mm=20.0, margin_mm=1.0):
    """PDF для термопринтера: по одной странице page_mm×page_mm на каждый код, только DataMatrix.
    Модули рисуются прямоугольниками — печатается чётко на 203 и 300 dpi."""
    import zlib

    pt = 72 / 25.4
    objects = []

    def add(body):
        objects.append(body)
        return len(objects)

    catalog, pages = add(b""), add(b"")
    size_pt = page_mm * pt
    kids = []
    for code in codes:
        m = matrix(code)
        n = len(m)
        dm = (page_mm - 2 * margin_mm) * pt
        ox = oy = margin_mm * pt
        cell, top, ops = dm / n, oy + dm, []
        for r, row in enumerate(m):
            c = 0
            while c < n:
                if row[c]:
                    start = c
                    while c < n and row[c]:
                        c += 1
                    ops.append(f"{ox + start * cell:.3f} {top - (r + 1) * cell:.3f} {(c - start) * cell:.3f} {cell:.3f} re")
                else:
                    c += 1
        stream = zlib.compress(("0 g\n" + "\n".join(ops) + "\nf\n").encode("latin-1"))
        content = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream")
        kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.3f %.3f] /Contents %d 0 R >>"
                        % (pages, size_pt, size_pt, content)))
    objects[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages
    objects[pages - 1] = (b"<< /Type /Pages /Count %d /Kids [" % len(kids)
                          + b" ".join(b"%d 0 R" % k for k in kids) + b"] >>")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, catalog, xref)
    return bytes(out)
