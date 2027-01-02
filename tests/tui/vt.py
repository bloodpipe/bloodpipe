#!/usr/bin/env python3
"""A small VT interpreter for the `tui` PTY tests (specs/006-tui research R5).

Written for these tests, independent of Bloodpipe and of Blood, it is both
the screen oracle and a safety check. `Screen.feed(data)` applies bytes to a
grid of cells; `text()`, `row(i)` and `reverse(i)` read it back. Only an
allowlist of sequences is accepted, and anything else raises `Rejected`:

- printable ASCII, and beyond it only the logo's three block characters
  (U+2580, U+2584 and U+2588), each one cell;
- CR, LF, BS and HT;
- ESC 7, ESC 8, ESC =, ESC >, ESC M, ESC ( B;
- exactly `ESC ] 8 ; ; ESC \\`, the empty OSC 8 that closes any open
  hyperlink, which Blood's terminal host writes when it restores the
  terminal (fixed bytes with no text in them; counted in `link_resets`);
- CSI cursor movement (A B C D E F G H f d), erase (J K X), insert and
  delete (@ P L M), scroll region and scroll (r S T), SGR (m), modes (h l,
  plain and private), the Kitty keyboard protocol's push, pop and query
  (> u, < u, ? u), cursor shape (SP q), device status and attribute queries
  (n, c) and DECRQM ($ p);
- SGR with only the codes the explorer emits: 0, 1, 2, 7, 22, 27, 39, 49,
  the 16 colours (30 to 37, 40 to 47, 90 to 97, 100 to 107), and 256 and
  24-bit colours (38;5;n, 48;5;n, 38;2;r;g;b, 48;2;r;g;b). Italic,
  underline, blink, strike and every other SGR code are rejected.

Each cell keeps its foreground, background, bold, dim and reverse, and
`colours_used` collects every colour set, so a test can check that only the
palette's colours appear.

BEL, every other OSC, DCS, APC, PM, SOS, C1 controls, other C0 controls and any other
escape sequence are rejected, so a log can never be shown to drive the
terminal through the explorer. Modes set and reset are recorded in order, so
a test can check that every mode the explorer set was reset.
"""


class Rejected(Exception):
    pass


# A cell: (character, bold, reverse, foreground, background, dim). A colour is
# None (the terminal's default), ("rgb", r, g, b), ("256", n) or ("16", n),
# n the ANSI index 0 to 15.
BLANK = (" ", False, False, None, None, False)

# The only characters beyond printable ASCII the explorer draws: the logo's.
LOGO_CHARS = "\u2580\u2584\u2588"


MOUSE_MODES = {9, 1000, 1001, 1002, 1003, 1005, 1006, 1015, 1016}


class Screen:
    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.primary = self._blank()
        self.alternate = self._blank()
        self.grid = self.primary
        self.on_alt = False
        self.x = self.y = 0
        self.saved = (0, 0)
        self.top, self.bottom = 0, rows - 1
        self.bold = self.reverse = self.dim = False
        self.fg = self.bg = None
        self.colour = False
        self.colours_used = set()
        self.pending_wrap = False
        self.modes = {}
        self.mode_log = []
        self.kitty_depth = 0
        self.kitty_pushes = 0
        self.queries = 0
        self.titles = 0
        self.link_resets = 0
        self._buf = b""

    def _blank(self):
        return [[BLANK for _ in range(self.cols)] for _ in range(self.rows)]

    def resize(self, cols, rows):
        for name in ("primary", "alternate"):
            old = getattr(self, name)
            new = [[BLANK for _ in range(cols)] for _ in range(rows)]
            for y in range(min(rows, self.rows)):
                for x in range(min(cols, self.cols)):
                    new[y][x] = old[y][x]
            setattr(self, name, new)
        self.cols, self.rows = cols, rows
        self.grid = self.alternate if self.on_alt else self.primary
        self.top, self.bottom = 0, rows - 1
        self.x, self.y = min(self.x, cols - 1), min(self.y, rows - 1)

    # Reading

    def row(self, y):
        return "".join(c[0] for c in self.grid[y]).rstrip()

    def reverse_at(self, y):
        """Whether every non-blank cell of row y is in reverse video, and one exists."""
        cells = [c[2] for c in self.grid[y] if c[0] != " "]
        return bool(cells) and all(cells)

    def text(self):
        return "\n".join(self.row(y) for y in range(self.rows))

    def find(self, needle):
        for y in range(self.rows):
            if needle in self.row(y):
                return y
        return None

    def open_private_modes(self):
        """Private modes set now, excluding 7 (autowrap) and 25 (cursor visible), which a
        terminal starts with."""
        return sorted(m for m, on in self.modes.items() if on and m not in (7, 25))

    # Writing

    def feed(self, data):
        data = self._buf + data
        self._buf = b""
        i = 0
        n = len(data)
        while i < n:
            b = data[i]
            if b == 0x1B:
                end = self._escape(data, i)
                if end is None:
                    self._buf = data[i:]
                    return
                i = end
                continue
            if b >= 0x80:
                need = 2 if b >= 0xC0 and b < 0xE0 else 3 if b >= 0xE0 and b < 0xF0 else 4 if b >= 0xF0 and b < 0xF8 else 0
                if need == 0:
                    raise Rejected("stray byte %#x" % b)
                if i + need > n:
                    self._buf = data[i:]
                    return
                ch = data[i:i + need].decode("utf-8", "strict")
                if 0x80 <= ord(ch) <= 0x9F:
                    raise Rejected("C1 control U+%04X" % ord(ch))
                if ch not in LOGO_CHARS:
                    raise Rejected("character U+%04X outside the allowlist" % ord(ch))
                self._put(ch)
                i += need
                continue
            if 0x20 <= b < 0x7F:
                self._put(chr(b))
            elif b == 0x0D:
                self.x = 0
                self.pending_wrap = False
            elif b == 0x0A:
                self._linefeed()
            elif b == 0x08:
                self.x = max(0, self.x - 1)
                self.pending_wrap = False
            elif b == 0x09:
                self.x = min(self.cols - 1, (self.x // 8 + 1) * 8)
            else:
                raise Rejected("control byte %#x" % b)
            i += 1

    def _put(self, ch):
        if self.pending_wrap:
            self.x = 0
            self._linefeed()
            self.pending_wrap = False
        self.grid[self.y][self.x] = (ch, self.bold, self.reverse, self.fg, self.bg, self.dim)
        if self.x == self.cols - 1:
            self.pending_wrap = True
        else:
            self.x += 1

    def _linefeed(self):
        if self.y == self.bottom:
            self._scroll_up(1)
        elif self.y < self.rows - 1:
            self.y += 1

    def _scroll_up(self, k):
        for _ in range(k):
            del self.grid[self.top]
            self.grid.insert(self.bottom, [BLANK for _ in range(self.cols)])

    def _scroll_down(self, k):
        for _ in range(k):
            del self.grid[self.bottom]
            self.grid.insert(self.top, [BLANK for _ in range(self.cols)])

    def _escape(self, data, i):
        if i + 1 >= len(data):
            return None
        c = data[i + 1]
        if c == ord("["):
            return self._csi(data, i + 2)
        if c == ord("]"):
            reset = b"\x1b]8;;\x1b\\"
            tail = data[i:i + len(reset)]
            if tail == reset:
                self.link_resets += 1
                return i + len(reset)
            if reset.startswith(tail):
                return None
            raise Rejected("OSC %r" % data[i:i + 24])
        if c in b"78=>M":
            if c == ord("7"):
                self.saved = (self.x, self.y)
            elif c == ord("8"):
                self.x, self.y = self.saved
            elif c == ord("M"):
                if self.y == self.top:
                    self._scroll_down(1)
                else:
                    self.y = max(0, self.y - 1)
            return i + 2
        if c == ord("("):
            if i + 2 >= len(data):
                return None
            if data[i + 2] != ord("B"):
                raise Rejected("charset designation ESC ( %r" % chr(data[i + 2]))
            return i + 3
        raise Rejected("escape ESC %r" % chr(c))

    def _csi(self, data, j):
        start = j
        n = len(data)
        while j < n and (0x30 <= data[j] <= 0x3F):
            j += 1
        params = data[start:j].decode("ascii")
        k = j
        while j < n and (0x20 <= data[j] <= 0x2F):
            j += 1
        inter = data[k:j].decode("ascii")
        if j >= n:
            return None
        final = chr(data[j])
        if not (0x40 <= data[j] <= 0x7E):
            raise Rejected("malformed CSI %r" % data[start - 2:j + 1])
        self._apply(params, inter, final)
        return j + 1

    def _nums(self, params, default=1, count=1):
        parts = params.split(";") if params else []
        out = []
        for p in parts:
            p = p.split(":")[0]
            out.append(int(p) if p.isdigit() else 0)
        while len(out) < count:
            out.append(0)
        return [x if x else default for x in out]

    def _apply(self, params, inter, final):
        private = params[:1] if params[:1] in ("?", ">", "<", "=") else ""
        body = params[len(private):]
        seq = "CSI %s%s%s" % (params, inter, final)
        if inter == " " and final == "q" and not private:
            return
        if inter == "$" and final == "p":
            self.queries += 1
            return
        if inter:
            raise Rejected(seq)
        if final == "u":
            if private == ">":
                self.kitty_depth += 1
                self.kitty_pushes += 1
            elif private == "<":
                self.kitty_depth = max(0, self.kitty_depth - self._nums(body)[0])
            elif private == "?":
                self.queries += 1
            elif private == "=":
                pass
            else:
                raise Rejected(seq)
            return
        if final in "hl":
            on = final == "h"
            for m in (int(p) for p in body.split(";") if p.isdigit()):
                key = m if private == "?" else -m
                self.modes[key] = on
                self.mode_log.append((key, on))
                if private == "?" and m == 1049 and on:
                    self.alt_saved = (self.x, self.y)
                if private == "?" and m in (47, 1047, 1049):
                    self._alt(on)
                if private == "?" and m == 1049 and not on and getattr(self, "alt_saved", None):
                    self.x, self.y = self.alt_saved
                if private == "?" and m == 25:
                    pass
            return
        if private in (">", "=") and final in "cmn":
            self.queries += 1 if final in "cn" else 0
            return
        if private == "?" and final == "n":
            self.queries += 1
            return
        if private:
            raise Rejected(seq)
        if final == "n" or final == "c":
            self.queries += 1
            return
        self.pending_wrap = False
        if final in "Hf":
            r, c = self._nums(body, 1, 2)[:2]
            self.y, self.x = min(r, self.rows) - 1, min(c, self.cols) - 1
        elif final == "A":
            self.y = max(0, self.y - self._nums(body)[0])
        elif final in "Be":
            self.y = min(self.rows - 1, self.y + self._nums(body)[0])
        elif final in "Ca":
            self.x = min(self.cols - 1, self.x + self._nums(body)[0])
        elif final == "D":
            self.x = max(0, self.x - self._nums(body)[0])
        elif final == "E":
            self.y = min(self.rows - 1, self.y + self._nums(body)[0])
            self.x = 0
        elif final == "F":
            self.y = max(0, self.y - self._nums(body)[0])
            self.x = 0
        elif final in "G`":
            self.x = min(self.cols, self._nums(body)[0]) - 1
        elif final == "d":
            self.y = min(self.rows, self._nums(body)[0]) - 1
        elif final == "J":
            mode = self._nums(body, 0)[0]
            rows = range(self.y + 1, self.rows) if mode == 0 else range(0, self.y) if mode == 1 else range(self.rows)
            for y in rows:
                self.grid[y] = [self._erased() for _ in range(self.cols)]
            if mode == 0:
                self._erase_line(self.x, self.cols)
            elif mode == 1:
                self._erase_line(0, self.x + 1)
        elif final == "K":
            mode = self._nums(body, 0)[0]
            lo, hi = (self.x, self.cols) if mode == 0 else (0, self.x + 1) if mode == 1 else (0, self.cols)
            self._erase_line(lo, hi)
        elif final == "X":
            self._erase_line(self.x, min(self.cols, self.x + self._nums(body)[0]))
        elif final == "P":
            k = self._nums(body)[0]
            line = self.grid[self.y]
            self.grid[self.y] = line[:self.x] + line[self.x + k:] + [BLANK] * min(k, self.cols - self.x)
            self.grid[self.y] = self.grid[self.y][:self.cols]
        elif final == "@":
            k = self._nums(body)[0]
            line = self.grid[self.y]
            self.grid[self.y] = (line[:self.x] + [BLANK] * k + line[self.x:])[:self.cols]
        elif final in "LM":
            k = self._nums(body)[0]
            if self.top <= self.y <= self.bottom:
                saved = self.top
                self.top = self.y
                (self._scroll_down if final == "L" else self._scroll_up)(k)
                self.top = saved
        elif final == "r":
            t, b = self._nums(body, 0, 2)[:2]
            self.top = (t or 1) - 1
            self.bottom = (b or self.rows) - 1
            self.x = self.y = 0
        elif final == "S":
            self._scroll_up(self._nums(body)[0])
        elif final == "T":
            self._scroll_down(self._nums(body)[0])
        elif final == "m":
            self._sgr(body)
        elif final == "t":
            raise Rejected(seq)
        else:
            raise Rejected(seq)

    def _erased(self):
        """An erased cell takes the current background (background colour erase)."""
        return (" ", False, False, None, self.bg, False)

    def _erase_line(self, lo, hi):
        for x in range(lo, hi):
            self.grid[self.y][x] = self._erased()

    def _sgr(self, body):
        codes = [p for p in body.split(";")] if body else ["0"]
        if any(":" in p or (p and not p.isdigit()) for p in codes):
            raise Rejected("SGR %r" % body)
        codes = [int(p) if p else 0 for p in codes]
        i = 0
        while i < len(codes):
            c = codes[i]
            if c == 0:
                self.bold = self.reverse = self.dim = False
                self.fg = self.bg = None
            elif c == 1:
                self.bold = True
            elif c == 2:
                self.dim = True
            elif c == 22:
                self.bold = self.dim = False
            elif c == 7:
                self.reverse = True
            elif c == 27:
                self.reverse = False
            elif c == 39:
                self.fg = None
            elif c == 49:
                self.bg = None
            elif 30 <= c <= 37 or 90 <= c <= 97:
                self.fg = ("16", c - 30 if c < 90 else c - 90 + 8)
            elif 40 <= c <= 47 or 100 <= c <= 107:
                self.bg = ("16", c - 40 if c < 100 else c - 100 + 8)
            elif c in (38, 48) and i + 2 < len(codes) and codes[i + 1] == 5 and codes[i + 2] <= 255:
                colour = ("256", codes[i + 2])
                if c == 38:
                    self.fg = colour
                else:
                    self.bg = colour
                i += 2
            elif c in (38, 48) and i + 4 < len(codes) and codes[i + 1] == 2 and max(codes[i + 2:i + 5]) <= 255:
                colour = ("rgb",) + tuple(codes[i + 2:i + 5])
                if c == 38:
                    self.fg = colour
                else:
                    self.bg = colour
                i += 4
            else:
                raise Rejected("SGR code %d in %r" % (c, body))
            if self.fg is not None or self.bg is not None:
                self.colour = True
            for col in (self.fg, self.bg):
                if col is not None:
                    self.colours_used.add(col)
            i += 1

    def fg_at(self, y, x):
        return self.grid[y][x][3]

    def bg_at(self, y, x):
        return self.grid[y][x][4]

    def dim_at(self, y, x):
        return self.grid[y][x][5]

    def _alt(self, on):
        if on and not self.on_alt:
            self.alternate = self._blank()
            self.grid = self.alternate
            self.on_alt = True
        elif not on and self.on_alt:
            self.grid = self.primary
            self.on_alt = False
