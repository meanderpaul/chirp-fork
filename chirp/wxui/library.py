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

"""Channel library side panel.

Shows the channels from the stock config lists (the built-in ones plus
any in the user's own stock config folder) next to the memory editor.
Channels can be added to the radio by double-clicking, by selecting and
pressing "Add", or by dragging them onto the list. Added channels go into
the next free memory slots. An existing channel can also be replaced: drop
a library channel on its card, or use "Replace" (here or on the card).
Either way they are converted for the radio the same way a paste is.
"""

import logging
import os
import pickle
import shutil
from importlib import resources

import wx

from chirp import bandplan_na
from chirp import chirp_common
from chirp import directory
from chirp import platform as chirp_platform
from chirp.drivers import generic_csv
from chirp.wxui import common
from chirp.wxui import config
from chirp.wxui import theme

_ = wx.GetTranslation
LOG = logging.getLogger(__name__)
CONF = config.get()

# The list shown first. The second is used when the first is not present,
# which is the case in the EXE (see PRIVATE_LISTS in build_exe.py).
DEFAULT_LISTS = ('US MA Cape Cod Repeaters', 'US FRS and GMRS Channels')

_GMRS_1_7 = (462562500, 462587500, 462612500, 462637500, 462662500,
             462687500, 462712500)
_GMRS_8_14 = (467562500, 467587500, 467612500, 467637500, 467662500,
              467687500, 467712500)
_GMRS_15_22 = (462550000, 462575000, 462600000, 462625000, 462650000,
               462675000, 462700000, 462725000)
_MURS = (151820000, 151880000, 151940000, 154570000, 154600000)
_NOAA = (162400000, 162425000, 162450000, 162475000, 162500000, 162525000,
         162550000)


def service_info(freq, duplex=''):
    """Return (label, palette colour name) for a US frequency"""
    if freq in _GMRS_1_7:
        return 'GMRS %i' % (_GMRS_1_7.index(freq) + 1), 'accent'
    if freq in _GMRS_8_14:
        return 'GMRS %i' % (_GMRS_8_14.index(freq) + 8), 'accent'
    if freq in _GMRS_15_22:
        number = _GMRS_15_22.index(freq) + 15
        if duplex == '+':
            return 'GMRS RPT %i' % number, 'accent'
        return 'GMRS %i' % number, 'accent'
    if freq in _NOAA:
        return _('NOAA weather'), 'weather'
    if freq in _MURS:
        return 'MURS %i' % (_MURS.index(freq) + 1), 'murs'
    if 144000000 <= freq <= 148000000:
        return _('2 m amateur'), 'ham'
    if 420000000 <= freq <= 450000000:
        return _('70 cm amateur'), 'ham'
    return '', 'other'


def short_freq(freq):
    text = chirp_common.format_freq(freq)
    whole, _sep, decimal = text.partition('.')
    return '%s.%s' % (whole, decimal.rstrip('0').ljust(3, '0'))


def user_stock_dir():
    default_dir = chirp_platform.get_platform().config_file('stock_configs')
    return CONF.get('stock_configs', 'prefs') or default_dir


def list_libraries():
    """Return [(label, path)] for every available channel list.

    The user's own lists come first (they override built-in ones with the
    same file name), then the lists that ship with CHIRP.
    """
    found = {}
    try:
        for fn in sorted(os.listdir(user_stock_dir())):
            if fn.lower().endswith('.csv') and not fn.startswith('.'):
                found[fn] = os.path.join(user_stock_dir(), fn)
    except FileNotFoundError:
        pass
    builtin = []
    try:
        for conf in resources.files('chirp.stock_configs').iterdir():
            if conf.is_file() and conf.name.lower().endswith('.csv'):
                builtin.append(conf.name)
    except Exception as e:
        LOG.warning('Unable to list built-in stock configs: %s', e)
    for fn in sorted(builtin):
        if fn not in found:
            with resources.as_file(
                    resources.files('chirp.stock_configs').joinpath(fn)) as p:
                found[fn] = str(p)
    return [(os.path.splitext(fn)[0], path) for fn, path in found.items()]


def load_list(path):
    """Read a CSV channel list; returns (memories, CSVRadio)"""
    radio = generic_csv.CSVRadio(path)
    lower, upper = radio.get_features().memory_bounds
    mems = [radio.get_memory(n) for n in range(lower, upper + 1)]
    return [m for m in mems if not m.empty], radio


def describe_tone(mem):
    if mem.tmode == 'Tone':
        return 'T %.1f' % mem.rtone
    elif mem.tmode in ('TSQL', 'TSQL-R'):
        return '%s %.1f' % (mem.tmode, mem.ctone)
    elif mem.tmode in ('DTCS', 'DTCS-R'):
        return 'D%03i' % mem.dtcs
    elif mem.tmode == 'Cross':
        return mem.cross_mode
    return ''


def describe_offset(mem):
    if mem.duplex in ('+', '-'):
        return '%s%s' % (mem.duplex,
                         chirp_common.format_freq(mem.offset).rstrip('0')
                         .rstrip('.'))
    elif mem.duplex == 'split':
        return 'TX %s' % chirp_common.format_freq(mem.offset)
    elif mem.duplex == 'off':
        return _('RX only')
    return ''


# Radios sold for GMRS use. Anything added to these that would transmit
# outside GMRS is made receive-only (see make_rx_only()).
GMRS_MODELS = {'DB20-G', 'DB25-G', 'GM-5RH', 'UV-5G Plus', 'UV-5G Mini',
               'GM-30', 'GM-30 Plus', 'GM-30 Pro', 'GM-21', 'GM-15 Pro'}
TX_OFF_NAMES = ('tx_off', 'txoff', 'tx_inhibit', 'rxonly', 'rx_only')
GMRS_TX_FREQS = (set(bandplan_na.ALL_GMRS_FREQS) |
                 {f + 5000000 for f in bandplan_na.GMRS_HIRPT})


def is_gmrs_radio(radio):
    """Best-effort check for a GMRS (Part 95) radio"""
    if getattr(radio, '_gmrs', False):
        return True
    if radio.MODEL in GMRS_MODELS:
        return True
    if 'GMRS' in ('%s %s' % (radio.MODEL, radio.VARIANT or '')).upper():
        return True
    for ident in getattr(radio, '_idents', None) or []:
        if isinstance(ident, bytes) and b'GMRS' in ident:
            return True
    return False


def tx_freq(mem):
    """The frequency a memory transmits on, or None if it can't"""
    if mem.duplex == 'off':
        return None
    elif mem.duplex == '+':
        return mem.freq + mem.offset
    elif mem.duplex == '-':
        return mem.freq - mem.offset
    elif mem.duplex == 'split':
        return mem.offset
    return mem.freq


def make_rx_only(radio, mem, extra=None):
    """Make a memory receive-only if it would transmit outside GMRS.

    Only applies to GMRS radios. Returns (changed, error). On error the
    memory could not be made safe and must not be written to the radio.
    """
    if not is_gmrs_radio(radio):
        return False, None
    freq = tx_freq(mem)
    if freq is None or freq in GMRS_TX_FREQS:
        return False, None

    label = chirp_common.format_freq(mem.freq)
    rf = radio.get_features()
    if 'off' in rf.valid_duplexes:
        mem.duplex = 'off'
        mem.offset = 0
        if mem.tmode == 'Tone':
            # A transmit-only tone is meaningless on a receive-only channel
            mem.tmode = ''
        return True, None

    # Radios without duplex=off usually have a per-channel TX disable flag
    for setting in extra or []:
        if setting.get_name() in TX_OFF_NAMES:
            setting.value = True
            mem.extra = extra
            mem.duplex = ''
            mem.offset = 0
            return True, None

    # Some drivers (the DB20-G family) disable transmit themselves for any
    # channel outside the radio's licensed band
    checker = getattr(radio, 'is_tx_allowed', None)
    if checker is not None:
        try:
            if not checker(mem.freq):
                mem.duplex = ''
                mem.offset = 0
                return True, None
        except Exception as e:
            LOG.debug('is_tx_allowed check failed: %s', e)

    return False, _('%s would transmit outside GMRS and this radio has no '
                    'way to make it receive-only') % label


class ChannelList(wx.VListBox):
    """A themed two-line list of channels"""
    themed = True

    def __init__(self, parent, multiple=True):
        style = wx.BORDER_NONE | (wx.LB_MULTIPLE if multiple else 0)
        super().__init__(parent, style=style)
        self.multiple = multiple
        self._rows = []      # [(memory, slot or None)]
        self._pal = theme.palette()
        self._row_height = self.GetCharHeight() * 2 + 18
        self.Bind(wx.EVT_MOTION, self._on_motion)

    def apply_theme(self, pal):
        self._pal = pal
        self.SetBackgroundColour(pal['surface'])
        self.Refresh()

    def set_rows(self, rows):
        self._rows = rows
        self.SetItemCount(len(rows))
        self.RefreshAll()

    def selected_indexes(self):
        if not self.multiple:
            index = self.GetSelection()
            return [] if index == wx.NOT_FOUND else [index]
        found = []
        item, cookie = self.GetFirstSelected()
        while item != wx.NOT_FOUND:
            found.append(item)
            item, cookie = self.GetNextSelected(cookie)
        return found

    def clear_selection(self):
        if self.multiple:
            self.DeselectAll()
        else:
            self.SetSelection(wx.NOT_FOUND)

    def OnMeasureItem(self, n):
        return self._row_height

    def OnDrawBackground(self, dc, rect, n):
        selected = self.IsSelected(n)
        dc.SetPen(wx.TRANSPARENT_PEN)
        dc.SetBrush(wx.Brush(self._pal['surface']))
        dc.DrawRectangle(rect)
        if selected:
            dc.SetBrush(wx.Brush(self._pal['accent_soft']))
            dc.DrawRoundedRectangle(rect.x + 4, rect.y + 2,
                                    rect.width - 8, rect.height - 4, 6)

    def OnDrawItem(self, dc, rect, n):
        if n >= len(self._rows):
            return
        pal = self._pal
        mem, slot = self._rows[n]
        left, right = rect.x + 14, rect.x + rect.width - 14
        normal = self.GetFont()
        bold = wx.Font(normal)
        bold.SetWeight(wx.FONTWEIGHT_BOLD)
        small = wx.Font(normal)
        small.SetPointSize(max(7, normal.GetPointSize() - 1))

        dc.SetFont(bold)
        dc.SetTextForeground(pal['text'])
        freq = short_freq(mem.freq)
        fw, th = dc.GetTextExtent(freq)
        top = rect.y + 7
        dc.DrawText(freq, right - fw, top)
        label, color = service_info(mem.freq, mem.duplex)
        dc.SetPen(wx.TRANSPARENT_PEN)
        dc.SetBrush(wx.Brush(pal[color]))
        dc.DrawCircle(left + 3, top + th // 2, 4)
        name = mem.name.strip() or label or freq
        dc.DrawText(wx.Control.Ellipsize(name, dc, wx.ELLIPSIZE_END,
                                         max(20, right - fw - left - 24)),
                    left + 14, top)

        details = [x for x in (describe_offset(mem), describe_tone(mem)) if x]
        dc.SetFont(small)
        y = top + th + 3
        room = right - left - 14
        if slot is not None:
            mark = _('✓ In slot %s') % slot
            mw, _h = dc.GetTextExtent(mark)
            dc.SetTextForeground(pal['accent'])
            dc.DrawText(mark, right - mw, y)
            room -= mw + 10
        dc.SetTextForeground(pal['text_muted'])
        text = '  ·  '.join(details) or _('Simplex')
        dc.DrawText(wx.Control.Ellipsize(text, dc, wx.ELLIPSIZE_END,
                                         max(20, room)), left + 14, y)

    def _on_motion(self, event):
        event.Skip()
        n = self.VirtualHitTest(event.GetPosition().y)
        if n == wx.NOT_FOUND or n >= len(self._rows):
            return
        if event.Dragging() and event.LeftIsDown():
            event.Skip(False)
            self.GetParent().begin_drag()
            return
        tip = self._rows[n][0].comment or ''
        if tip != (self.GetToolTipText() or ''):
            self.SetToolTip(tip)


class ChannelBrowser(wx.Panel):
    """Pick a channel list, filter it and select channels from it"""
    themed = True

    def __init__(self, parent, memedit, multiple=True, on_change=None,
                 on_activate=None):
        super().__init__(parent)
        self._memedit = memedit
        self._on_change = on_change or (lambda: None)
        self._on_activate = on_activate or (lambda mem: None)
        self._libraries = list_libraries()
        self._mems = []
        self.features = None
        self.source_id = None
        self._shown = []   # indexes into self._mems currently listed

        vbox = wx.BoxSizer(wx.VERTICAL)
        self.SetSizer(vbox)

        row = wx.BoxSizer(wx.HORIZONTAL)
        self._choice = wx.Choice(self)
        self._choice.Bind(wx.EVT_CHOICE, self._list_selected)
        row.Add(self._choice, 1, wx.ALIGN_CENTER_VERTICAL)
        self._import = theme.PillButton(
            self, _('Import…'), kind='ghost', padding=(8, 5),
            tooltip=_('Add your own channel list (CSV) to the library'))
        self._import.Bind(wx.EVT_BUTTON, self._do_import)
        row.Add(self._import, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 4)
        vbox.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)

        self._filter = wx.SearchCtrl(self)
        self._filter.SetDescriptiveText(_('Filter'))
        self._filter.ShowCancelButton(True)
        self._filter.Bind(wx.EVT_TEXT, lambda e: self._populate())
        self._filter.Bind(wx.EVT_SEARCHCTRL_CANCEL_BTN,
                          lambda e: self._filter.SetValue(''))
        vbox.Add(self._filter, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)

        self.list = ChannelList(self, multiple=multiple)
        self.list.Bind(wx.EVT_LISTBOX, self._selected)
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, self._activated)
        vbox.Add(self.list, 1, wx.EXPAND | wx.TOP | wx.BOTTOM, 8)

        want = CONF.get('library_list', 'memedit')
        self._fill_choice((want,) + DEFAULT_LISTS)

    def apply_theme(self, pal):
        self.SetBackgroundColour(pal['surface'])
        self._filter.SetBackgroundColour(pal['input'])
        self._filter.SetForegroundColour(pal['text'])
        self.Refresh()

    def _fill_choice(self, preferred):
        labels = [lbl for lbl, _p in self._libraries]
        self._choice.Set(labels)
        for want in preferred:
            if want in labels:
                self._choice.SetSelection(labels.index(want))
                break
        else:
            if labels:
                self._choice.SetSelection(0)
        self._load_selected()

    def _list_selected(self, event):
        self._load_selected()
        CONF.set('library_list', self._choice.GetStringSelection(),
                 'memedit')

    def _load_selected(self):
        self._mems = []
        index = self._choice.GetSelection()
        if index != wx.NOT_FOUND and self._libraries:
            label, path = self._libraries[index]
            try:
                self._mems, radio = load_list(path)
                self.features = radio.get_features()
                self.source_id = directory.radio_class_id(radio.__class__)
            except Exception as e:
                LOG.exception('Failed to load channel list %s: %s', path, e)
                wx.MessageBox(_('Unable to load %s: %s') % (label, e),
                              _('Channel library'), parent=self)
        self._populate()

    def _populate(self):
        text = self._filter.GetValue().strip().lower()
        self._shown = []
        for i, mem in enumerate(self._mems):
            haystack = ' '.join([mem.name or '', mem.comment or '',
                                 chirp_common.format_freq(mem.freq),
                                 service_info(mem.freq, mem.duplex)[0]])
            if text and text not in haystack.lower():
                continue
            self._shown.append(i)
        self.list.clear_selection()
        self.refresh_marks()
        self.list.ScrollToRow(0)
        self._on_change()

    def refresh_marks(self):
        """Update the "In slot N" markers from the radio's channels"""
        self.list.set_rows([
            (self._mems[i], self._memedit.slot_of(self._mems[i]))
            for i in self._shown])

    @property
    def count(self):
        return len(self._shown)

    def selected_mems(self):
        return [self._mems[self._shown[i]].dupe()
                for i in self.list.selected_indexes() if i < len(self._shown)]

    def shown_mems(self):
        return [self._mems[i].dupe() for i in self._shown]

    def _selected(self, event):
        self._on_change()

    def _activated(self, event):
        index = event.GetInt()
        if 0 <= index < len(self._shown):
            self._on_activate(self._mems[self._shown[index]].dupe())

    def begin_drag(self):
        mems = self.selected_mems()
        if not mems:
            return
        payload = {'mems': mems,
                   'features': self.features,
                   'source_radio_id': self.source_id,
                   'source': self.GetId(),
                   'library': True}
        data = wx.CustomDataObject(common.CHIRP_DATA_MEMORY)
        data.SetData(pickle.dumps(payload))
        if self.list.HasCapture():
            self.list.ReleaseMouse()
        source = wx.DropSource(self.list)
        source.SetData(data)
        source.DoDragDrop(wx.Drag_CopyOnly)

    def _do_import(self, event):
        with wx.FileDialog(self, _('Import a channel list'),
                           wildcard='CSV (*.csv)|*.csv',
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            path = d.GetPath()
        try:
            self.import_list(path)
        except Exception as e:
            LOG.exception('Failed to import %s: %s', path, e)
            wx.MessageBox(_('Unable to import %s: %s') % (
                os.path.basename(path), e), _('Channel library'), parent=self)

    def import_list(self, path):
        """Copy a CSV channel list into the user's folder and show it"""
        mems, _radio = load_list(path)
        if not mems:
            raise ValueError(_('No channels found in that file'))
        folder = user_stock_dir()
        os.makedirs(folder, exist_ok=True)
        dest = os.path.join(folder, os.path.basename(path))
        if os.path.abspath(dest) != os.path.abspath(path):
            if os.path.exists(dest) and wx.MessageBox(
                    _('Replace the list with the same name?'),
                    _('Channel library'), wx.YES_NO, parent=self) != wx.YES:
                return
            shutil.copyfile(path, dest)
        self._libraries = list_libraries()
        label = os.path.splitext(os.path.basename(dest))[0]
        self._filter.ChangeValue('')
        self._fill_choice((label,))
        CONF.set('library_list', label, 'memedit')


class ChirpLibraryPanel(wx.Panel):
    """Side panel listing channels that can be added to the radio"""
    themed = True

    def __init__(self, parent, memedit):
        super().__init__(parent)
        self._memedit = memedit
        self._browser = None

        vbox = wx.BoxSizer(wx.VERTICAL)
        self.SetSizer(vbox)

        top = wx.BoxSizer(wx.HORIZONTAL)
        self._title = wx.StaticText(self, label=_('Channel library'))
        self._title.SetFont(theme.ui_font(self, delta=2, bold=True))
        top.Add(self._title, 1, wx.ALIGN_CENTER_VERTICAL)
        self._close = theme.PillButton(self, '×', kind='ghost',
                                       padding=(8, 2),
                                       tooltip=_('Hide the channel library'))
        self._close.Bind(wx.EVT_BUTTON, lambda e: memedit.show_library(False))
        top.Add(self._close, 0, wx.ALIGN_CENTER_VERTICAL)
        vbox.Add(top, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)

        self._hint = wx.StaticText(
            self, label=_('Drag onto a card to replace it,\n'
                          'or onto empty space to add it'))
        vbox.Add(self._hint, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)

        self._count = wx.StaticText(self, label='')
        self._add_all = theme.PillButton(self, _('Add all'),
                                         kind='ghost', padding=(10, 6))
        self._replace = theme.PillButton(
            self, _('Replace'), kind='secondary', padding=(14, 6),
            tooltip=_('Replace the selected card(s) with the channel(s) '
                      'selected here'))
        self._add = theme.PillButton(self, _('Add'), kind='primary',
                                     padding=(18, 6))

        self._browser = ChannelBrowser(self, memedit,
                                       on_change=self.update_buttons,
                                       on_activate=self._activated)
        vbox.Add(self._browser, 1, wx.EXPAND)

        vbox.Add(self._count, 0, wx.LEFT | wx.RIGHT, 12)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(self._add_all, 0)
        buttons.AddStretchSpacer(1)
        buttons.Add(self._replace, 0, wx.RIGHT, 6)
        buttons.Add(self._add, 0)
        vbox.Add(buttons, 0, wx.EXPAND | wx.ALL, 12)

        self._add_all.Bind(wx.EVT_BUTTON, self._do_add_all)
        self._replace.Bind(wx.EVT_BUTTON, self._do_replace)
        self._add.Bind(wx.EVT_BUTTON, self._do_add_selected)

        self.SetMinSize((340, -1))
        self.apply_theme(theme.palette())
        self.update_buttons()

    def apply_theme(self, pal):
        self.SetBackgroundColour(pal['surface'])
        for label, color in ((self._title, 'text'),
                             (self._hint, 'text_muted'),
                             (self._count, 'text_muted')):
            label.SetBackgroundColour(pal['surface'])
            label.SetForegroundColour(pal[color])
        self.Refresh()

    def refresh_marks(self):
        if self._browser:
            self._browser.refresh_marks()

    def update_buttons(self):
        """Enable buttons to match what is selected here and on the cards"""
        if not self._browser:
            return
        selected = len(self._browser.selected_mems())
        cards = len(self._memedit.selected_card_rows())
        editable = self._memedit.editable
        if not selected:
            msg = _('%i channels') % self._browser.count
        elif cards and cards != selected:
            msg = _('%(a)i selected here, %(b)i card(s) selected') % {
                'a': selected, 'b': cards}
        else:
            msg = _('%i selected') % selected
        self._count.SetLabel(msg)
        self._add.Enable(bool(selected) and editable)
        self._add_all.Enable(bool(self._browser.count) and editable)
        self._replace.Enable(bool(selected) and selected == cards and editable)
        self.Layout()

    def _add_mems(self, mems):
        if mems:
            self._memedit.add_from_library(mems, self._browser.features,
                                           self._browser.source_id)

    def _activated(self, mem):
        self._add_mems([mem])

    def _do_add_selected(self, event):
        self._add_mems(self._browser.selected_mems())

    def _do_add_all(self, event):
        self._add_mems(self._browser.shown_mems())

    def _do_replace(self, event):
        self._memedit.replace_from_library(
            self._memedit.selected_card_rows(),
            self._browser.selected_mems(),
            self._browser.features, self._browser.source_id)


class ReplaceChannelDialog(wx.Dialog):
    """Choose the library channel that replaces one card"""

    def __init__(self, memedit, row):
        mem = memedit.get_memory_for_row(row)
        number = mem.extd_number or mem.number
        super().__init__(memedit, title=_('Replace channel %s') % number,
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        pal = theme.palette()
        vbox = wx.BoxSizer(wx.VERTICAL)
        self.SetSizer(vbox)
        heading = wx.StaticText(self,
                                label=_('Replace channel %s') % number)
        heading.SetFont(theme.ui_font(self, delta=4, bold=True))
        vbox.Add(heading, 0, wx.LEFT | wx.RIGHT | wx.TOP, 16)
        current = '  ·  '.join(x for x in (
            mem.name.strip() or service_info(mem.freq, mem.duplex)[0],
            '%s MHz' % short_freq(mem.freq)) if x)
        sub = wx.StaticText(self, label=_('Now: %s') % current)
        vbox.Add(sub, 0, wx.LEFT | wx.RIGHT | wx.TOP, 16)
        self.browser = ChannelBrowser(self, memedit, multiple=False,
                                      on_change=self._update,
                                      on_activate=self._activated)
        vbox.Add(self.browser, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 4)
        vbox.Add(theme.dialog_buttons(self, _('Replace'), _('Cancel')),
                 0, wx.EXPAND | wx.ALL, 12)
        self.chosen = None
        self.Bind(wx.EVT_BUTTON, self._button)
        theme.apply(self)
        self.SetBackgroundColour(pal['surface'])
        for label, color in ((heading, 'text'), (sub, 'text_muted')):
            label.SetBackgroundColour(pal['surface'])
            label.SetForegroundColour(pal[color])
        self.browser.apply_theme(pal)
        self.SetSize((440, 580))
        self.CentreOnParent()
        self._update()

    def _update(self):
        ok = self.FindWindowById(wx.ID_OK)
        if ok:
            ok.Enable(bool(self.browser.selected_mems()))

    def _button(self, event):
        if event.GetId() == wx.ID_OK:
            mems = self.browser.selected_mems()
            if not mems:
                return
            self.chosen = mems[0]
        self.EndModal(event.GetId())

    def _activated(self, mem):
        self.chosen = mem
        self.EndModal(wx.ID_OK)


class CardsDropTarget(wx.DropTarget):
    """Accept library (or other editor) channels dropped on the cards.

    A single library channel dropped on a saved card replaces it; anything
    else goes into free slots.
    """

    def __init__(self, memedit, card=None):
        super().__init__()
        self._memedit = memedit
        self._card = card
        self.data = wx.CustomDataObject(common.CHIRP_DATA_MEMORY)
        self.SetDataObject(self.data)

    def _hint(self, on):
        if self._card:
            self._card.set_drop_hint(on)

    def OnDragOver(self, x, y, defResult):
        if not self._memedit.editable:
            return wx.DragNone
        self._hint(True)
        return wx.DragCopy

    def OnLeave(self):
        self._hint(False)

    def OnData(self, x, y, defResult):
        self._hint(False)
        if not self._memedit.editable or not self.GetData():
            return wx.DragNone
        try:
            payload = pickle.loads(self.data.GetData().tobytes())
        except Exception as e:
            LOG.warning('Unable to read dropped channels: %s', e)
            return wx.DragNone
        if payload.get('source') == self._memedit.GetId():
            # Cards from this same editor; nothing to do
            return wx.DragNone
        args = (payload['mems'], payload['features'],
                payload.get('source_radio_id'))
        if (self._card and payload.get('library') and
                len(payload['mems']) == 1):
            # Let the drag finish before doing anything that may show a box
            wx.CallAfter(self._memedit.replace_from_library,
                         [self._card.row], *args)
        else:
            wx.CallAfter(self._memedit.add_from_library, *args)
        return wx.DragCopy
