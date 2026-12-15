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

"""Card-based view of memory channels.

This is the default memory editor view. Only saved (non-empty) memories
get a card, followed by a "+ New channel" card that fills the next free
slot. Cards delegate all editing operations back to the owning
ChirpMemEdit, which keeps a hidden grid as the source of truth, so undo,
validation, copy/paste and live-radio queueing behave exactly as they do
in the table view.
"""

import bisect
import logging
import sys

import wx

from chirp import chirp_common
from chirp.wxui import library
from chirp.wxui import theme

_ = wx.GetTranslation
LOG = logging.getLogger(__name__)

CARD_WIDTH = 236
CARD_MAX_WIDTH = 360
CARD_HEIGHT = 122
CARD_RADIUS = 10
CARD_GAP = 6


def format_card_freq(freq):
    """Format a frequency for card display (trimmed trailing zeros)"""
    freq_str = chirp_common.format_freq(freq)
    if '.' not in freq_str:
        return freq_str
    whole, decimal = freq_str.split('.', 1)
    decimal = decimal.rstrip('0')
    if len(decimal) < 3:
        decimal = decimal.ljust(3, '0')
    return '%s.%s' % (whole, decimal)


def is_rx_only(mem):
    """True if this memory is marked as not allowed to transmit"""
    if mem.duplex == 'off':
        return True
    for setting in mem.extra or []:
        if setting.get_name() in ('tx_off', 'txoff', 'tx_inhibit',
                                  'rxonly', 'rx_only'):
            try:
                if bool(setting.value.get_value()):
                    return True
            except Exception:
                pass
    return False


def memory_chips(mem):
    """Build the list of (text, kind) chips shown on a card"""
    chips = []
    if mem.mode:
        chips.append((mem.mode, 'normal'))

    if mem.tmode == 'Tone':
        chips.append(('T %.1f' % mem.rtone, 'normal'))
    elif mem.tmode in ('TSQL', 'TSQL-R'):
        chips.append(('%s %.1f' % (mem.tmode, mem.ctone), 'normal'))
    elif mem.tmode in ('DTCS', 'DTCS-R'):
        chips.append(('%s %03i' % (mem.tmode, mem.dtcs), 'normal'))
    elif mem.tmode == 'Cross':
        chips.append((mem.cross_mode, 'normal'))
    elif mem.tmode:
        chips.append((mem.tmode, 'normal'))

    if mem.duplex in ('+', '-'):
        chips.append(('%s%s' % (mem.duplex, format_card_freq(mem.offset)),
                      'normal'))
    elif mem.duplex == 'split':
        chips.append(('TX %s' % format_card_freq(mem.offset), 'normal'))

    if mem.power:
        chips.append((str(mem.power), 'normal'))

    if mem.skip:
        chips.append((_('Skip') if mem.skip == 'S' else mem.skip, 'normal'))

    return chips


class _BaseCard(wx.Panel):
    def __init__(self, panel):
        super().__init__(panel, size=(CARD_WIDTH, CARD_HEIGHT))
        self._panel = panel
        self._hover = False
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetMinSize((CARD_WIDTH, CARD_HEIGHT))
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_ENTER_WINDOW, self._on_enter)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)

    @property
    def pal(self):
        return self._panel.pal

    def _on_enter(self, event):
        self._hover = True
        self.Refresh()

    def _on_leave(self, event):
        self._hover = False
        self.Refresh()

    def _start_paint(self):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.Brush(self.pal['window']))
        dc.Clear()
        gc = wx.GraphicsContext.Create(dc)
        return dc, gc

    def _fonts(self):
        font = self.GetFont()
        small = wx.Font(font)
        small.SetPointSize(max(7, font.GetPointSize() - 1))
        bold = wx.Font(font)
        bold.SetWeight(wx.FONTWEIGHT_BOLD)
        big = wx.Font(font)
        big.SetPointSize(font.GetPointSize() + 7)
        big.SetWeight(wx.FONTWEIGHT_BOLD)
        return small, bold, big


class ChirpMemoryCard(_BaseCard):
    """A single saved memory rendered as a custom-painted card"""

    def __init__(self, panel, row):
        super().__init__(panel)
        self._row = row
        self._memory = None
        self._selected = False
        self._drop_hint = False
        self._swap_rect = None
        self.Bind(wx.EVT_MOTION, self._on_motion)
        self.Bind(wx.EVT_LEFT_DOWN, self._on_click)
        self.Bind(wx.EVT_LEFT_DCLICK, self._on_dclick)
        self.Bind(wx.EVT_RIGHT_DOWN, self._on_rclick)

    @property
    def row(self):
        return self._row

    @property
    def memory(self):
        return self._memory

    def set_memory(self, memory):
        self._memory = memory
        tip = []
        if memory.comment:
            tip.append(memory.comment)
        if is_rx_only(memory):
            tip.append(_('Receive only: transmit is disabled on this '
                         'channel'))
        if tip:
            self.SetToolTip('\n'.join(tip))
        else:
            self.UnsetToolTip()
        self.Refresh()

    def set_drop_hint(self, on):
        if on != self._drop_hint:
            self._drop_hint = on
            self.Refresh()

    def _over_swap(self, event):
        return bool(self._swap_rect and
                    self._swap_rect.Contains(event.GetPosition()))

    def _on_motion(self, event):
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND if self._over_swap(event)
                                 else wx.CURSOR_ARROW))
        event.Skip()

    def set_selected(self, selected):
        if selected != self._selected:
            self._selected = selected
            self.Refresh()

    def _on_click(self, event):
        if self._over_swap(event):
            wx.CallAfter(self._panel.card_replace, self)
            return
        self._panel.card_clicked(self, event)

    def _on_dclick(self, event):
        self._panel.card_activated(self)

    def _on_rclick(self, event):
        self._panel.card_context(self)

    def _on_paint(self, event):
        pal = self.pal
        dc, gc = self._start_paint()
        w, h = self.GetClientSize()
        mem = self._memory
        small, bold, big = self._fonts()

        if self._selected:
            bg = pal['accent_soft']
            border = wx.Pen(pal['accent'], 2)
        else:
            bg = pal['surface_hover'] if self._hover else pal['surface']
            border = wx.Pen(theme.blend(pal['border'], pal['accent'], 0.35)
                            if self._hover else pal['border'], 1)
        gc.SetBrush(wx.Brush(bg))
        gc.SetPen(border)
        gc.DrawRoundedRectangle(1, 1, w - 3, h - 3, CARD_RADIUS)

        if mem is None:
            return

        service, color = library.service_info(mem.freq, mem.duplex)
        x0 = 14
        y = 12

        # Channel number badge
        label = str(mem.extd_number or mem.number)
        gc.SetFont(small, pal['accent_text'])
        lw, lh = gc.GetTextExtent(label)
        badge_w = max(lw + 14, lh + 8)
        badge_h = lh + 6
        gc.SetPen(wx.TRANSPARENT_PEN)
        gc.SetBrush(wx.Brush(pal[color]))
        gc.DrawRoundedRectangle(x0, y, badge_w, badge_h, badge_h / 2)
        gc.DrawText(label, x0 + (badge_w - lw) / 2, y + 3)

        # Receive-only marker at the top right
        right = w - 14
        if is_rx_only(mem):
            rx = _('RX only')
            gc.SetFont(small, pal['warn'])
            rw, rh = gc.GetTextExtent(rx)
            gc.SetBrush(wx.Brush(pal['warn_soft']))
            gc.DrawRoundedRectangle(right - rw - 12, y, rw + 12, rh + 6,
                                    (rh + 6) / 2)
            gc.DrawText(rx, right - rw - 6, y + 3)
            right -= rw + 18

        # Name, between the badge and the right marker
        name = mem.name.strip() if mem.name else ''
        # Unnamed channels show what the frequency is, in muted text
        muted = not name
        name = name or service
        if name:
            gc.SetFont(small if muted else bold,
                       pal['text_muted' if muted else 'text'])
            max_name = right - (x0 + badge_w + 8)
            nw, nh = gc.GetTextExtent(name)
            if nw > max_name:
                while name and gc.GetTextExtent(name + '…')[0] > max_name:
                    name = name[:-1]
                name += '…'
                nw, nh = gc.GetTextExtent(name)
            gc.DrawText(name, x0 + badge_w + 8, y + (badge_h - nh) / 2)

        # Frequency
        y += badge_h + 10
        freq_str = format_card_freq(mem.freq)
        gc.SetFont(big, pal['text'])
        fw, fh = gc.GetTextExtent(freq_str)
        gc.DrawText(freq_str, x0, y)
        gc.SetFont(small, pal['text_muted'])
        _mw, mh = gc.GetTextExtent('MHz')
        gc.DrawText('MHz', x0 + fw + 6, y + fh - mh - 3)

        # "Replace" button, shown while the pointer is on the card
        self._swap_rect = None
        if self._hover and self._panel.editable:
            label = _('Replace')
            gc.SetFont(small, pal['accent'])
            rw, rh = gc.GetTextExtent(label)
            bw, bh = int(rw + 16), int(rh + 8)
            bx, by = int(w - 12 - bw), int(y + (fh - bh) / 2)
            if bx > x0 + fw + 40:
                gc.SetPen(wx.Pen(pal['accent'], 1))
                gc.SetBrush(wx.Brush(pal['surface']))
                gc.DrawRoundedRectangle(bx, by, bw, bh, bh / 2)
                gc.DrawText(label, bx + 8, by + 4)
                self._swap_rect = wx.Rect(bx, by, bw, bh)

        # Attribute chips
        y += fh + 9
        gc.SetFont(small, pal['chip_text'])
        x = x0
        for text, kind in memory_chips(mem):
            cw, ch = gc.GetTextExtent(text)
            chip_w = cw + 14
            if x + chip_w > w - 10:
                break
            gc.SetPen(wx.TRANSPARENT_PEN)
            gc.SetBrush(wx.Brush(pal['chip']))
            gc.DrawRoundedRectangle(x, y, chip_w, ch + 6, (ch + 6) / 2)
            gc.DrawText(text, x + 7, y + 3)
            x += chip_w + 6

        if self._drop_hint:
            label = _('Drop to replace')
            gc.SetBrush(wx.Brush(pal['accent_soft']))
            gc.SetPen(wx.Pen(pal['accent'], 2, wx.PENSTYLE_SHORT_DASH))
            gc.DrawRoundedRectangle(2, 2, w - 5, h - 5, CARD_RADIUS)
            gc.SetFont(bold, pal['accent'])
            lw, lh = gc.GetTextExtent(label)
            gc.DrawText(label, (w - lw) / 2, (h - lh) / 2)


class ChirpNewChannelCard(_BaseCard):
    """The trailing card that adds a channel in the next free slot"""

    def __init__(self, panel):
        super().__init__(panel)
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND))
        self.SetToolTip(_('Add a channel in the next free memory slot'))
        self.Bind(wx.EVT_LEFT_UP, self._on_click)

    def _on_click(self, event):
        self._panel.new_channel_clicked()

    def _on_paint(self, event):
        pal = self.pal
        dc, gc = self._start_paint()
        w, h = self.GetClientSize()
        small, bold, big = self._fonts()

        color = pal['accent'] if self._hover else pal['text_muted']
        if self._hover:
            gc.SetBrush(wx.Brush(pal['accent_soft']))
        else:
            gc.SetBrush(wx.TRANSPARENT_BRUSH)
        pen = wx.Pen(color, 2, wx.PENSTYLE_SHORT_DASH)
        gc.SetPen(pen)
        gc.DrawRoundedRectangle(2, 2, w - 5, h - 5, CARD_RADIUS)

        gc.SetFont(big, color)
        pw, ph = gc.GetTextExtent('+')
        label = _('New channel')
        gc.SetFont(bold, color)
        lw, lh = gc.GetTextExtent(label)
        total = ph + 2 + lh
        top = (h - total) / 2
        gc.SetFont(big, color)
        gc.DrawText('+', (w - pw) / 2, top)
        gc.SetFont(bold, color)
        gc.DrawText(label, (w - lw) / 2, top + ph + 2)


class ChirpMemCardsPanel(wx.ScrolledWindow):
    """A scrollable wrap-panel with one card per saved memory"""
    themed = True

    def __init__(self, memedit, *a, **k):
        super().__init__(*a, **k)
        self._memedit = memedit
        self._cards = {}
        self._order = []          # sorted rows that have a card
        self._filtered = set()    # rows hidden by the search filter
        self._selected = set()
        self._anchor = None
        self._relayout_pending = False
        self.pal = theme.palette()

        self.SetScrollRate(0, 24)
        outer = wx.BoxSizer(wx.VERTICAL)
        self._empty_msg = wx.StaticText(
            self, label=_('No saved channels yet. Use "New channel" to '
                          'add one.'))
        outer.Add(self._empty_msg, 0, wx.ALL, 14)
        self._sizer = wx.WrapSizer(wx.HORIZONTAL)
        outer.Add(self._sizer, 1, wx.EXPAND | wx.ALL, CARD_GAP * 2)
        self.SetSizer(outer)

        self._new_card = ChirpNewChannelCard(self)
        self._new_card.SetDropTarget(library.CardsDropTarget(memedit))
        self._new_card.Show(memedit.editable)
        self._sizer.Add(self._new_card, 0, wx.ALL, CARD_GAP)

        self.apply_theme(self.pal)
        self.Bind(wx.EVT_SIZE, self._on_size)
        self.Bind(wx.EVT_LEFT_DOWN, self._on_background_click)

    def apply_theme(self, pal):
        self.pal = pal
        self.SetBackgroundColour(pal['window'])
        self._empty_msg.SetBackgroundColour(pal['window'])
        self._empty_msg.SetForegroundColour(pal['text_muted'])
        for card in self._cards.values():
            card.Refresh()
        self._new_card.Refresh()
        self.Refresh()

    def _on_size(self, event):
        event.Skip()
        self._schedule_relayout()

    # Card management

    @property
    def card_count(self):
        return len(self._cards)

    def memory_updated(self, row, memory):
        """Called by memedit whenever a memory is loaded or changed"""
        card = self._cards.get(row)
        if memory is None or memory.empty:
            if card:
                self._remove_card(row)
                self._schedule_relayout()
            return
        if not card:
            card = self._add_card(row)
        card.set_memory(memory)
        card.Show(row not in self._filtered)
        self._schedule_relayout()

    def _add_card(self, row):
        card = ChirpMemoryCard(self, row)
        # Child windows need their own target for drops to land on them
        card.SetDropTarget(library.CardsDropTarget(self._memedit, card))
        index = bisect.bisect(self._order, row)
        self._order.insert(index, row)
        self._cards[row] = card
        self._sizer.Insert(index, card, 0, wx.ALL, CARD_GAP)
        return card

    def _remove_card(self, row):
        card = self._cards.pop(row)
        self._order.remove(row)
        self._sizer.Detach(card)
        card.Destroy()
        if row in self._selected:
            self._selected.discard(row)
            self._memedit.cards_sync_selection(sorted(self._selected))

    def clear(self):
        for row in list(self._cards):
            self._remove_card(row)
        self._filtered.clear()
        self._schedule_relayout()

    def show_card(self, row, show):
        """Show or hide a card for the search filter"""
        if show:
            self._filtered.discard(row)
        else:
            self._filtered.add(row)
        card = self._cards.get(row)
        if card:
            card.Show(show)

    @property
    def editable(self):
        return self._memedit.editable

    def selected_rows(self):
        return sorted(self._selected - self._filtered)

    def card_replace(self, card):
        self._anchor = card.row
        self._set_selection({card.row})
        self._memedit.replace_row_dialog(card.row)

    def _size_cards(self):
        """Stretch the cards so each line of them fills the width"""
        room = self.GetClientSize()[0] - CARD_GAP * 4
        if room <= 0:
            return
        columns = max(1, room // (CARD_WIDTH + CARD_GAP * 2))
        width = min(CARD_MAX_WIDTH, room // columns - CARD_GAP * 2)
        width = max(CARD_WIDTH, width)
        for card in list(self._cards.values()) + [self._new_card]:
            if card.GetMinSize().width != width:
                card.SetMinSize((width, CARD_HEIGHT))
                card.Refresh()

    def relayout(self):
        self._size_cards()
        visible = sum(1 for r in self._order if r not in self._filtered)
        self._empty_msg.Show(not self._cards)
        if self._cards and not visible:
            self._empty_msg.SetLabel(_('No channels match the filter.'))
            self._empty_msg.Show()
        elif not self._cards:
            self._empty_msg.SetLabel(_('No saved channels yet. Use "New '
                                       'channel" to add one.'))
        self.Layout()
        self.FitInside()

    def _schedule_relayout(self):
        if self._relayout_pending:
            return
        self._relayout_pending = True

        def _do():
            if not self:
                return
            self._relayout_pending = False
            self.relayout()

        wx.CallAfter(_do)

    def scroll_to_row(self, row):
        card = self._cards.get(row)
        if not card:
            return
        _x, y = card.GetPosition()
        _sx, sy = self.GetViewStart()
        _ux, uy = self.GetScrollPixelsPerUnit()
        if uy:
            top = sy * uy
            height = self.GetClientSize()[1]
            if y < 0 or y + CARD_HEIGHT > height:
                self.Scroll(-1, max(0, (top + y - CARD_GAP * 2) // uy))

    def select_row(self, row):
        if row in self._cards:
            self._anchor = row
            self._set_selection({row})
            self.scroll_to_row(row)

    # Selection handling

    def _set_selection(self, selected):
        for row in self._selected - selected:
            if row in self._cards:
                self._cards[row].set_selected(False)
        for row in selected - self._selected:
            if row in self._cards:
                self._cards[row].set_selected(True)
        self._selected = selected
        self._memedit.cards_sync_selection(sorted(selected))

    def _on_background_click(self, event):
        self._set_selection(set())
        self.SetFocus()
        event.Skip()

    def card_clicked(self, card, event):
        self.SetFocus()
        row = card.row
        if sys.platform == 'darwin':
            multi = event.CmdDown()
        else:
            multi = event.ControlDown()

        if event.ShiftDown() and self._anchor is not None:
            low, high = sorted((self._anchor, row))
            selected = {r for r in self._order
                        if low <= r <= high and r not in self._filtered}
        elif multi:
            selected = set(self._selected)
            selected.symmetric_difference_update({row})
            self._anchor = row
        else:
            selected = {row}
            self._anchor = row
        self._set_selection(selected)

    def card_activated(self, card):
        if not self._memedit.editable:
            return
        self._anchor = card.row
        self._set_selection({card.row})
        self._memedit._mem_properties([card.row], None)

    def new_channel_clicked(self):
        self._memedit.new_channel()

    def card_context(self, card):
        row = card.row
        if row not in self._selected:
            self._anchor = row
            self._set_selection({row})
        rows = sorted(self._selected) or [row]

        memedit = self._memedit
        editable = memedit.editable
        menu = wx.Menu()

        def add(label, callback, enable=True):
            item = menu.Append(wx.ID_ANY, label)
            # Bind on the menu itself so handlers go away with it
            menu.Bind(wx.EVT_MENU, callback, item)
            item.Enable(enable)

        add(_('Edit...'), lambda e: memedit._mem_properties(rows, e),
            editable)
        add(_('Replace from library...'),
            lambda e: memedit.replace_row_dialog(row),
            editable and not memedit.busy and len(rows) == 1)
        add(_('Insert Row Above'), lambda e: memedit._mem_insert(rows[0], e),
            editable and not memedit.busy)
        menu.AppendSeparator()
        add(_('Cut'), lambda e: memedit.cb_copy(cut=True), editable)
        add(_('Copy'), lambda e: memedit.cb_copy(cut=False))
        add(_('Paste'), lambda e: memedit.cb_paste(), editable)
        menu.AppendSeparator()
        add(_('Delete'), lambda e: memedit._delete_memories_at(rows, e),
            editable)

        self.PopupMenu(menu)
        menu.Destroy()
