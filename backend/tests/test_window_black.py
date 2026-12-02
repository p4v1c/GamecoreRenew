"""window_black: a 5x5 grid of the game window's own pixels decides black."""
from __future__ import annotations

from types import SimpleNamespace

from backend.services import window_black


class FakeWindow:
    def __init__(self, paint):
        self.paint = paint     # (x, y) -> (r, g, b)

    def get_geometry(self):
        return SimpleNamespace(width=1920, height=1080)

    def get_image(self, x, y, w, h, fmt, mask):
        r, g, b = self.paint(x, y)
        return SimpleNamespace(data=bytes([b, g, r, 0]))     # BGRX


def _with_window(monkeypatch, win):
    monkeypatch.setattr(window_black.window_focus, "_XLIB_OK", True)
    monkeypatch.setattr(window_black.window_focus, "X", SimpleNamespace(ZPixmap=2), raising=False)
    monkeypatch.setattr(window_black.window_focus, "_open", lambda: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(window_black, "_game_window", lambda disp, pgid: win)


def test_black_with_a_line_of_small_text_is_black(monkeypatch):
    # God of War 3's copyright screen: one row of white text across black.
    _with_window(monkeypatch, FakeWindow(lambda x, y: (255, 255, 255) if y == 540 and x == 960 else (2, 2, 2)))
    assert window_black.is_black(4242) is True


def test_ryujinxs_grey_loading_screen_is_not_black(monkeypatch):
    _with_window(monkeypatch, FakeWindow(lambda x, y: (45, 45, 45)))
    assert window_black.is_black(4242) is False


def test_rpcs3s_loading_art_with_a_black_margin_is_not_black(monkeypatch):
    # Measured: the game's art on the right, black down the left fifth.
    _with_window(monkeypatch, FakeWindow(lambda x, y: (0, 0, 0) if x < 384 else (140, 30, 30)))
    assert window_black.is_black(4242) is False


def test_no_window_or_no_x_cannot_be_told(monkeypatch):
    _with_window(monkeypatch, None)
    assert window_black.is_black(4242) is None
    monkeypatch.setattr(window_black.window_focus, "_XLIB_OK", False)
    assert window_black.is_black(4242) is None


# ── covers_screen: the game's windows fill the screen ────────────────────────

class Placed:
    def __init__(self, x, y, w, h, viewable=True):
        self.x, self.y, self.w, self.h, self.viewable = x, y, w, h, viewable
        self.id = id(self)

    def get_attributes(self):
        return SimpleNamespace(map_state=2 if self.viewable else 0)

    def get_geometry(self):
        return SimpleNamespace(width=self.w, height=self.h)

    def translate_coords(self, src, x, y):
        return SimpleNamespace(x=-self.x, y=-self.y)


def _with_windows(monkeypatch, wins):
    root = SimpleNamespace(get_geometry=lambda: SimpleNamespace(width=1920, height=1080))
    disp = SimpleNamespace(close=lambda: None, screen=lambda: SimpleNamespace(root=root))
    monkeypatch.setattr(window_black.window_focus, "_XLIB_OK", True)
    monkeypatch.setattr(window_black.window_focus, "X", SimpleNamespace(IsViewable=2), raising=False)
    monkeypatch.setattr(window_black.window_focus, "_open", lambda: disp)
    monkeypatch.setattr(window_black.window_focus, "_pids_of", lambda pgid: {1})
    monkeypatch.setattr(window_black.window_focus, "_find_all_by_pids", lambda d, pids: wins)
    monkeypatch.setattr(window_black.window_focus, "_client_windows", lambda d: wins + others)


others: list = []


def test_a_small_window_about_to_go_fullscreen_does_not_cover(monkeypatch):
    _with_windows(monkeypatch, [Placed(640, 300, 640, 480)])
    assert window_black.covers_screen(4242) is False


def test_a_fullscreen_window_covers(monkeypatch):
    _with_windows(monkeypatch, [Placed(0, 0, 1920, 1080)])
    assert window_black.covers_screen(4242) is True


def test_melonds_side_by_side_windows_cover_together(monkeypatch):
    _with_windows(monkeypatch, [Placed(0, 0, 960, 1080), Placed(960, 0, 960, 1080), Placed(0, 0, 50, 50, viewable=False)])
    assert window_black.covers_screen(4242) is True


def test_a_window_spilling_off_screen_counts_only_what_shows(monkeypatch):
    _with_windows(monkeypatch, [Placed(1000, 0, 1920, 1080)])
    assert window_black.covers_screen(4242) is False


def test_a_game_outside_the_session_group_is_found_by_its_class(monkeypatch):
    # FIFA22.exe under Lutris: its own process group, the pack's wmClass names it.
    exe = Placed(0, 0, 1920, 1080)
    exe.get_wm_class = lambda: ("steam_app_default", "steam_app_default")
    _with_windows(monkeypatch, [])
    others.append(exe)
    try:
        assert window_black.covers_screen(4242) is False
        assert window_black.covers_screen(4242, ("steam_app_default",)) is True
    finally:
        others.clear()


def test_a_wine_game_is_found_by_the_packs_glob(monkeypatch):
    # Lutris's "*.exe": Wine names FIFA 22's window after its executable. An
    # exact match never found it, so the cover dropped on its cap (02/12).
    exe = Placed(0, 0, 1920, 1080)
    exe.get_wm_class = lambda: ("fifa22.exe", "fifa22.exe")
    _with_windows(monkeypatch, [])
    others.append(exe)
    try:
        assert window_black.covers_screen(4242, ("gamescope", "*.exe")) is True
    finally:
        others.clear()


# ── painted: the game draws at the window's size ─────────────────────────────

def _img(paint, size=(480, 270)):
    from PIL import Image
    im = Image.new("RGB", size)
    im.putdata([paint(x, y) for y in range(size[1]) for x in range(size[0])])
    return im


def test_an_old_size_frame_on_an_unpainted_window_is_not_painted():
    # FIFA 22 under Lutris: its 1280x720 frame top left, Wine's white elsewhere.
    assert window_black.painted(_img(lambda x, y: (5, 5, 5) if x < 320 and y < 180 else (250, 250, 250))) is False


def test_an_old_size_frame_on_wines_grey_is_not_painted():
    # Measured 02/12: 1280x720 black top left, the rest flat (grey, then white).
    for rest in ((190, 190, 190), (255, 255, 255)):
        assert window_black.painted(_img(lambda x, y: (0, 0, 0) if x < 320 and y < 180 else rest)) is False


def test_a_light_game_screen_with_a_plain_margin_is_painted():
    # Wii's wrist-strap warning: white, drawings top right, blue text bottom
    # left, a thin plain margin. The old flat-block rule held the cover 15 s
    # over it (Mario Kart Wii, 02/12).
    def strap(x, y):
        if 40 < x < 120 and 20 < y < 240:
            return (240, 200, 170)        # the hand
        if 300 < x < 460 and 15 < y < 90:
            return (120, 190, 230)        # the picture, top right
        if 20 < x < 300 and 250 < y < 258:
            return (40, 160, 220)         # the text, bottom left
        return (255, 255, 255)
    assert window_black.painted(_img(strap)) is True


def test_black_with_stale_pixels_only_at_the_edge_is_not_painted():
    # Dolphin just gone fullscreen: black, old pixels in the bottom band.
    assert window_black.painted(_img(lambda x, y: (120, 40, 160) if y > 262 else (0, 0, 0))) is False


def test_all_black_is_not_painted_yet():
    assert window_black.painted(_img(lambda x, y: (0, 0, 0))) is False
    assert window_black.frame_state(_img(lambda x, y: (0, 0, 0))) == "black"
    assert window_black.frame_state(_img(lambda x, y: (120, 40, 160) if y > 262 else (0, 0, 0))) == "unpainted"


def test_a_game_frame_is_painted():
    # Text on black (Mario Smash Football's 60 Hz screen) and a busy picture.
    assert window_black.painted(_img(lambda x, y: (230, 230, 230) if 100 < y < 110 and 60 < x < 300 else (0, 0, 0))) is True
    assert window_black.painted(_img(lambda x, y: ((x * 7) % 256, (y * 5) % 256, (x + y) % 256))) is True


# ── a window that bypasses the compositor ────────────────────────────────────

class OwnDisplay:
    def __init__(self):
        self.redirected, self.closed = [], False

    def create_resource_object(self, kind, wid):
        return SimpleNamespace(composite_redirect_window=lambda mode: self.redirected.append(wid))

    def sync(self):
        pass

    def close(self):
        self.closed = True


def _bypassing(wid, value):
    prop = SimpleNamespace(value=[value]) if value is not None else None
    return SimpleNamespace(id=wid, get_full_property=lambda atom, kind: prop)


def test_a_port_that_bypasses_the_compositor_is_redirected_until_release(monkeypatch):
    # Mario Kart World under the cover read back black for 20 s while it ran.
    opened = []
    monkeypatch.setattr(window_black.window_focus, "_open", lambda: opened.append(OwnDisplay()) or opened[-1])
    disp = SimpleNamespace(intern_atom=lambda name: name)
    window_black._keep_readable(disp, _bypassing(7, 1))
    window_black._keep_readable(disp, _bypassing(7, 1))
    assert [o.redirected for o in opened] == [[7]], "redirected once, on a connection of its own"
    window_black.release()
    assert opened[0].closed and not window_black._redirected


def test_a_composited_window_is_left_alone(monkeypatch):
    opened = []
    monkeypatch.setattr(window_black.window_focus, "_open", lambda: opened.append(OwnDisplay()) or opened[-1])
    disp = SimpleNamespace(intern_atom=lambda name: name)
    for value in (None, 0, 2):
        window_black._keep_readable(disp, _bypassing(8, value))
    assert opened == [] and not window_black._redirected
