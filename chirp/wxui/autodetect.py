# Copyright 2026 Dan Smith <chirp@f.danplanet.com>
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

"""Automatic radio detection.

This scans serial ports and probes each with the drivers that
implement detect_from_serial() (DetectableInterface) to identify a
connected radio without the user having to choose a port, vendor,
and model manually. Only a subset of drivers support probing; radios
without detection support still require manual selection.
"""

import logging
import threading

import wx

from chirp import chirp_common
from chirp import directory
from chirp import errors

_ = wx.GetTranslation
LOG = logging.getLogger(__name__)


def get_detectable_classes():
    """Return the radio classes that can probe a serial port.

    These are registered "manager" classes that implement their own
    detect_from_serial() and have at least one detected model
    registered against them via @directory.detected_by().
    """
    base_fn = chirp_common.DetectableInterface.detect_from_serial.__func__
    classes = []
    for rclass in directory.DRV_TO_RADIO.values():
        if not issubclass(rclass, chirp_common.CloneModeRadio):
            continue
        if rclass.is_detected():
            # This is a variant detected by some manager class; the
            # manager will find it.
            continue
        if rclass.detect_from_serial.__func__ is base_fn:
            # No detection implementation
            continue
        if not rclass.detected_models(include_self=False):
            # No detected-models list of its own. If this class defines
            # its own detect_from_serial() (family-wide detection like
            # baofeng_uv17Pro), probe it once; if it merely inherits
            # another manager's implementation, skip the duplicate.
            if 'detect_from_serial' not in vars(rclass):
                continue
        classes.append(rclass)
    classes.sort(key=lambda c: '%s %s' % (c.VENDOR, c.MODEL))
    return classes


class AutoDetectThread(threading.Thread):
    """Scan serial ports for a connected, detectable radio.

    For each port, each detection-capable driver is given a chance to
    identify the radio. The scan stops at the first successful
    detection.

    :param ports: list of port device names to scan
    :param open_serial_fn: callable(port, rclass) returning an open pipe
    :param status_cb: callable(msg, cur, max) progress reports
    :param done_cb: callable(result) where result is a tuple of
        (port, manager class, detected class) or None. Both callbacks
        are invoked from this thread, so UI consumers must marshal
        them with wx.CallAfter().
    """

    def __init__(self, ports, open_serial_fn, status_cb, done_cb):
        super().__init__()
        self._ports = ports
        self._open_serial = open_serial_fn
        self._status_cb = status_cb
        self._done_cb = done_cb
        self._cancelled = threading.Event()
        self._classes = get_detectable_classes()
        LOG.debug('Auto-detect will try %i classes on ports %s',
                  len(self._classes), self._ports)

    def cancel(self):
        self._cancelled.set()

    @property
    def cancelled(self):
        return self._cancelled.is_set()

    def _probe(self, port, rclass):
        """Try to detect a radio managed by rclass on port.

        Returns the detected class or None. Raises OSError-ish
        exceptions only if the port could not be opened at all.
        """
        pipe = self._open_serial(port, rclass)
        try:
            return rclass.detect_from_serial(pipe)
        except NotImplementedError:
            LOG.debug('%s reported no detection support', rclass)
        except errors.RadioError as e:
            LOG.debug('No %s %s on %s: %s',
                      rclass.VENDOR, rclass.MODEL, port, e)
        except Exception:
            LOG.exception('Unexpected failure probing %s with %s',
                          port, rclass)
        finally:
            try:
                pipe.close()
            except Exception:
                pass
        return None

    def run(self):
        total = (len(self._ports) * len(self._classes)) or 1
        cur = 0
        result = None
        for port in self._ports:
            if result or self.cancelled:
                break
            for rclass in self._classes:
                if self.cancelled:
                    break
                cur += 1
                self._status_cb(
                    _('Probing %(port)s for %(vendor)s %(model)s') % {
                        'port': port,
                        'vendor': rclass.VENDOR,
                        'model': rclass.MODEL},
                    cur, total)
                try:
                    detected = self._probe(port, rclass)
                except Exception as e:
                    LOG.debug('Unable to open %s (%s); skipping port',
                              port, e)
                    break
                if detected:
                    LOG.info('Auto-detect found %s on %s', detected, port)
                    result = (port, rclass, detected)
                    break
        if self.cancelled:
            result = None
        self._done_cb(result)
