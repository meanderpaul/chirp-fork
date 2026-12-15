# Copyright 2026 Meanderpaul_gaming
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.

"""Light/dark color theme for the CHIRP UI.

wxPython 4.2 (wxWidgets 3.2) has no built-in dark mode on Windows, so the
theme is applied by walking the window tree and setting colors on the
controls that honor them. Custom-painted widgets (memory cards, header
bars, the welcome screen) read their colors from palette() directly.

The user's choice is stored in CONF as theme/prefs: 'system', 'light'
or 'dark'.
"""

import logging
import sys

import wx

from chirp.wxui import config

LOG = logging.getLogger(__name__)
CONF = config.get()

THEMES = ('system', 'light', 'dark')

# Colors are (r, g, b) tuples so this module can be imported without a
# wx.App; wx.Colour objects are made on demand in palette().
_PALETTES = {
    'light': {
        'window': (0xF4, 0xF5, 0xF7),
        'surface': (0xFF, 0xFF, 0xFF),
        'surface_alt': (0xEE, 0xF0, 0xF3),
        'surface_hover': (0xF7, 0xF8, 0xFA),
        'border': (0xDD, 0xE1, 0xE6),
        'text': (0x1C, 0x1F, 0x24),
        'text_muted': (0x6B, 0x72, 0x7D),
        'accent': (0x1F, 0x6F, 0xEB),
        'accent_soft': (0xE3, 0xED, 0xFD),
        'accent_text': (0xFF, 0xFF, 0xFF),
        'chip': (0xEC, 0xEE, 0xF2),
        'chip_text': (0x3A, 0x40, 0x4A),
        'warn': (0xB4, 0x53, 0x09),
        'warn_soft': (0xFD, 0xF0, 0xE1),
        'input': (0xFF, 0xFF, 0xFF),
        'ham': (0x17, 0x80, 0x4D),
        'weather': (0xB4, 0x53, 0x09),
        'murs': (0x7C, 0x3A, 0xC7),
        'other': (0x5B, 0x63, 0x70),
    },
    'dark': {
        'window': (0x17, 0x19, 0x1D),
        'surface': (0x22, 0x25, 0x2B),
        'surface_alt': (0x1D, 0x20, 0x25),
        'surface_hover': (0x2A, 0x2E, 0x35),
        'border': (0x34, 0x39, 0x41),
        'text': (0xE8, 0xEA, 0xED),
        'text_muted': (0x9A, 0xA1, 0xAC),
        'accent': (0x4C, 0x8D, 0xF6),
        'accent_soft': (0x1E, 0x2D, 0x48),
        'accent_text': (0xFF, 0xFF, 0xFF),
        'chip': (0x2E, 0x33, 0x3B),
        'chip_text': (0xC9, 0xCE, 0xD6),
        'warn': (0xF0, 0xA4, 0x4B),
        'warn_soft': (0x3A, 0x2A, 0x16),
        'input': (0x1B, 0x1E, 0x23),
        'ham': (0x2E, 0x9E, 0x68),
        'weather': (0xC9, 0x7A, 0x24),
        'murs': (0x8E, 0x62, 0xD9),
        'other': (0x6C, 0x74, 0x82),
    },
}


def get_choice():
    value = CONF.get('theme', 'prefs') or 'system'
    return value if value in THEMES else 'system'


def set_choice(value):
    if value not in THEMES:
        raise ValueError('Unknown theme %r' % value)
    CONF.set('theme', value, 'prefs')


def system_is_dark():
    try:
        return wx.SystemSettings.GetAppearance().IsDark()
    except Exception:
        return False


def is_dark():
    choice = get_choice()
    if choice == 'system':
        return system_is_dark()
    return choice == 'dark'


def palette():
    """Return the active palette as a dict of name -> wx.Colour"""
    raw = _PALETTES['dark' if is_dark() else 'light']
    return {k: wx.Colour(*v) for k, v in raw.items()}


def ui_font(window, delta=0, bold=False):
    """A font based on the window's default UI font"""
    font = wx.Font(window.GetFont())
    if delta:
        font.SetPointSize(max(6, font.GetPointSize() + delta))
    if bold:
        font.SetWeight(wx.FONTWEIGHT_BOLD)
    return font


def set_dark_titlebar(window, dark=None):
    """Ask Windows 10/11 to draw a dark title bar for a top-level window"""
    if sys.platform != 'win32':
        return
    if dark is None:
        dark = is_dark()
    try:
        import ctypes
        hwnd = window.GetHandle()
        value = ctypes.c_int(1 if dark else 0)
        # DWMWA_USE_IMMERSIVE_DARK_MODE is 20 on current Windows 10/11 and
        # 19 on some older Windows 10 builds; try both.
        for attr in (20, 19):
            res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
            if res == 0:
                break
    except Exception as e:
        LOG.debug('Unable to set title bar theme: %s', e)


def _style_propgrid(pg, pal):
    try:
        pg.SetMarginColour(pal['surface_alt'])
        pg.SetCaptionBackgroundColour(pal['surface_alt'])
        pg.SetCaptionTextColour(pal['text'])
        pg.SetCellBackgroundColour(pal['surface'])
        pg.SetCellTextColour(pal['text'])
        pg.SetCellDisabledTextColour(pal['text_muted'])
        pg.SetEmptySpaceColour(pal['surface'])
        pg.SetLineColour(pal['border'])
        pg.SetSelectionBackgroundColour(pal['accent'])
        pg.SetSelectionTextColour(pal['accent_text'])
    except Exception as e:
        LOG.debug('Unable to style property grid: %s', e)


def _style_grid(grid, pal):
    try:
        grid.SetDefaultCellBackgroundColour(pal['surface'])
        grid.SetDefaultCellTextColour(pal['text'])
        grid.SetLabelBackgroundColour(pal['surface_alt'])
        grid.SetLabelTextColour(pal['text'])
        grid.SetGridLineColour(pal['border'])
        grid.SetSelectionBackground(pal['accent'])
        grid.SetSelectionForeground(pal['accent_text'])
        grid.SetBackgroundColour(pal['window'])
    except Exception as e:
        LOG.debug('Unable to style grid: %s', e)


def apply(window, pal=None):
    """Recursively apply the active theme to a window and its children.

    Windows that manage their own colors can set an attribute
    `themed = True` and implement apply_theme(pal) instead.
    """
    if pal is None:
        pal = palette()
    _apply(window, pal)
    if isinstance(window, wx.TopLevelWindow):
        set_dark_titlebar(window, is_dark())
    window.Refresh()


def _apply(window, pal):
    themed = getattr(window, 'themed', False)
    if not themed:
        _style_one(window, pal)

    # Pop-up help windows and similar are separate top-levels; skip them
    for child in window.GetChildren():
        if isinstance(child, wx.TopLevelWindow):
            continue
        _apply(child, pal)

    # Custom-themed windows go last so they can override what the generic
    # styling did to their children
    if themed:
        try:
            window.apply_theme(pal)
        except Exception as e:
            LOG.warning('Failed to theme %s: %s', window, e)


def _style_one(window, pal):
    try:
        import wx.grid
        import wx.propgrid
    except ImportError:
        pass

    try:
        if isinstance(window, wx.propgrid.PropertyGrid):
            _style_propgrid(window, pal)
            return
    except AttributeError:
        pass
    try:
        if isinstance(window, wx.grid.Grid):
            _style_grid(window, pal)
            return
    except AttributeError:
        pass

    if isinstance(window, (wx.TextCtrl, wx.SearchCtrl, wx.ComboBox,
                           wx.ListBox, wx.CheckListBox, wx.SpinCtrl)):
        window.SetBackgroundColour(pal['input'])
        window.SetForegroundColour(pal['text'])
    elif isinstance(window, (wx.StaticText, wx.CheckBox, wx.RadioButton,
                             wx.StaticBox)):
        # Keep a parent's custom background for labels
        window.SetForegroundColour(pal['text'])
        parent = window.GetParent()
        if parent is not None:
            window.SetBackgroundColour(parent.GetBackgroundColour())
    elif isinstance(window, (wx.Button, wx.ToggleButton, wx.Choice,
                             wx.Gauge)):
        # Windows draws these natively (a Choice's drop-down list is always
        # light), so a themed text color can end up light-on-white and
        # unreadable. Leave them with their native colors.
        pass
    elif isinstance(window, (wx.Panel, wx.ScrolledWindow, wx.Notebook,
                             wx.Dialog, wx.Frame, wx.SplitterWindow,
                             wx.StatusBar)):
        window.SetBackgroundColour(pal['window'])
        window.SetForegroundColour(pal['text'])
    else:
        try:
            import wx.aui
            if isinstance(window, wx.aui.AuiNotebook):
                window.SetBackgroundColour(pal['window'])
                art = window.GetArtProvider()
                art.SetColour(pal['surface_alt'])
                art.SetActiveColour(pal['surface'])
                window.Refresh()
        except Exception as e:
            LOG.debug('Unable to style tabs: %s', e)


def apply_to_all_windows():
    """Re-theme every open top-level window (after the theme changes)"""
    pal = palette()
    for tlw in wx.GetTopLevelWindows():
        try:
            apply(tlw, pal)
            tlw.Layout()
        except Exception as e:
            LOG.warning('Failed to re-theme %s: %s', tlw, e)


class PillButton(wx.Control):
    """A flat, rounded, custom-painted button that follows the theme.

    style: 'primary' (filled accent), 'secondary' (outlined) or
    'ghost' (text only).
    """
    themed = True

    def __init__(self, parent, label, kind='secondary', id=wx.ID_ANY,
                 tooltip=None, padding=(16, 8)):
        super().__init__(parent, id, style=wx.BORDER_NONE)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self._label = label
        self._kind = kind
        self._hover = False
        self._pressed = False
        self._padding = padding
        self._pal = palette()
        if tooltip:
            self.SetToolTip(tooltip)
        self.SetFont(ui_font(parent, bold=(kind == 'primary')))
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND))
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_ENTER_WINDOW, self._on_enter)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_DOWN, self._on_down)
        self.Bind(wx.EVT_LEFT_UP, self._on_up)
        self.InvalidateBestSize()
        self.SetInitialSize(self.DoGetBestSize())

    def apply_theme(self, pal):
        self._pal = pal
        self.Refresh()

    def SetLabel(self, label):
        self._label = label
        self.InvalidateBestSize()
        self.SetInitialSize(self.DoGetBestSize())
        self.Refresh()

    def GetLabel(self):
        return self._label

    def DoGetBestSize(self):
        dc = wx.ClientDC(self)
        dc.SetFont(self.GetFont())
        w, h = dc.GetTextExtent(self._label)
        return wx.Size(w + self._padding[0] * 2, h + self._padding[1] * 2)

    def Enable(self, enable=True):
        result = super().Enable(enable)
        self.Refresh()
        return result

    def _on_enter(self, event):
        self._hover = True
        self.Refresh()

    def _on_leave(self, event):
        self._hover = False
        self._pressed = False
        self.Refresh()

    def _on_down(self, event):
        if self.IsEnabled():
            self._pressed = True
            self.Refresh()

    def _on_up(self, event):
        was_pressed = self._pressed
        self._pressed = False
        self.Refresh()
        if was_pressed and self.IsEnabled() and self._hover:
            evt = wx.CommandEvent(wx.wxEVT_BUTTON, self.GetId())
            evt.SetEventObject(self)
            wx.PostEvent(self, evt)

    def _on_paint(self, event):
        pal = self._pal
        dc = wx.AutoBufferedPaintDC(self)
        parent_bg = self.GetParent().GetBackgroundColour()
        dc.SetBackground(wx.Brush(parent_bg))
        dc.Clear()
        gc = wx.GraphicsContext.Create(dc)
        w, h = self.GetClientSize()
        radius = h / 2.0
        enabled = self.IsEnabled()

        if self._kind == 'primary':
            fill = pal['accent']
            if self._hover and enabled:
                fill = _blend(fill, wx.WHITE, 0.12)
            if self._pressed:
                fill = _blend(fill, wx.BLACK, 0.12)
            pen = wx.TRANSPARENT_PEN
            text = pal['accent_text']
        elif self._kind == 'ghost':
            fill = pal['surface_hover'] if self._hover else parent_bg
            pen = wx.TRANSPARENT_PEN
            text = pal['accent']
        else:
            fill = pal['surface_hover'] if self._hover else pal['surface']
            if self._pressed:
                fill = pal['chip']
            pen = wx.Pen(pal['border'], 1)
            text = pal['text']

        if not enabled:
            fill = _blend(fill, parent_bg, 0.5)
            text = pal['text_muted']

        gc.SetBrush(wx.Brush(fill))
        gc.SetPen(pen)
        gc.DrawRoundedRectangle(0.5, 0.5, w - 1.5, h - 1.5, radius)
        gc.SetFont(self.GetFont(), text)
        tw, th = gc.GetTextExtent(self._label)
        gc.DrawText(self._label, (w - tw) / 2.0, (h - th) / 2.0)


def dialog_buttons(dialog, ok_label, cancel_label, ok_id=wx.ID_OK,
                   cancel_id=wx.ID_CANCEL):
    """Build a right-aligned Cancel / OK row of themed buttons.

    The buttons use the standard IDs, so existing code that does
    FindWindowById(wx.ID_OK) or binds wx.EVT_BUTTON keeps working. Escape
    is routed to the cancel button so dialog cleanup logic still runs.
    """
    row = wx.BoxSizer(wx.HORIZONTAL)
    row.AddStretchSpacer(1)
    cancel = PillButton(dialog, cancel_label, kind='secondary', id=cancel_id)
    ok = PillButton(dialog, ok_label, kind='primary', id=ok_id)
    row.Add(cancel, 0, wx.RIGHT, 8)
    row.Add(ok, 0)
    dialog.SetAffirmativeId(ok_id)
    dialog.SetEscapeId(cancel_id)

    def _char_hook(event):
        if event.GetKeyCode() == wx.WXK_ESCAPE and cancel.IsEnabled():
            evt = wx.CommandEvent(wx.wxEVT_BUTTON, cancel_id)
            evt.SetEventObject(cancel)
            cancel.GetEventHandler().ProcessEvent(evt)
        else:
            event.Skip()

    dialog.Bind(wx.EVT_CHAR_HOOK, _char_hook)
    return row


def _blend(color1, color2, factor):
    return wx.Colour(
        int(color1.Red() + (color2.Red() - color1.Red()) * factor),
        int(color1.Green() + (color2.Green() - color1.Green()) * factor),
        int(color1.Blue() + (color2.Blue() - color1.Blue()) * factor))


blend = _blend
