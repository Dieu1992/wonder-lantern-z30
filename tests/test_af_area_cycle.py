# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Wonder Lantern Z30 contributors
# https://github.com/WonderLantern/wonder-lantern-z30
"""Cycle AF-area mode (docs/af-area-cycle.md): the built code in Unicorn, from the press handler of the
button to the stock setter, against a model of the round written here. Only the settings store and the
card are modelled. Nothing here was seen on a camera."""

import itertools
import struct
import sys
import unittest
from pathlib import Path

try:
    from unicorn import UC_HOOK_CODE
except ImportError:
    UC_HOOK_CODE = None

from z30_extensions.build import EXPERIMENTAL_FEATURES, build, resolve_presets
from z30_extensions.features.liveview.starlight import REC, SW0
from z30_extensions.features.photo import af_area_cycle as ac, fn_zebra as fz

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'Z_30_0120.bin'
FN1, FN2 = (b['key'] for b in fz.BUTTONS)
ACTIONS = (0x0B, 0x28)
AF_S, AF_C, AF_A, MF = 1, 2, 3, 4
TICKS = (0x1108, 0x1109, 0x110A, 0x110B, 0x11B2, 0x11B3, 0x110C, 0x11B4, 0x11B5)
ALL = dict.fromkeys(TICKS, 1)
NONE = dict.fromkeys(TICKS, 0)
# The round as the document gives it: (value, tick, focus modes).
EVERY = {AF_S, AF_C, AF_A}
ROUND = (
    (0, 0x1108, {AF_S}),
    (100, None, EVERY),
    (200, 0x1109, {AF_C, AF_A}),
    (300, 0x110A, EVERY),
    (400, 0x110B, EVERY),
    (401, 0x11B2, EVERY),
    (402, 0x11B3, EVERY),
    (600, 0x110C, EVERY),
    (601, 0x11B4, EVERY),
    (602, 0x11B5, EVERY),
)


def after(value, focus, ticks):
    """The area one press later, by the model."""
    at = next(i for i, stop in enumerate(ROUND) if stop[0] == value)
    for i in range(1, len(ROUND) + 1):
        new, tick, modes = ROUND[(at + i) % len(ROUND)]
        if focus in modes and (tick is None or ticks[tick] == 1):
            return new


class PresetTest(unittest.TestCase):
    def test_opt_in(self):
        self.assertIn('af-area-cycle', EXPERIMENTAL_FEATURES)
        self.assertNotIn('af-area-cycle', resolve_presets('full')[1])
        self.assertEqual(resolve_presets('af-area-cycle')[1], ['af-area-cycle'])
        with self.assertRaisesRegex(ValueError, 'text slot of subject-shield'):
            resolve_presets(['full', 'subject-shield', 'af-area-cycle'])


class Settings(dict):
    """The stock settings store; remembers the writes."""

    def __init__(self, *args):
        super().__init__(*args)
        self.writes = []

    def __setitem__(self, key, value):
        self.writes.append((key, value))
        super().__setitem__(key, value)


@unittest.skipUnless(UC_HOOK_CODE and SOURCE.exists(), 'needs unicorn and Z_30_0120.bin')
class Case(unittest.TestCase):
    PRESETS = ()

    @classmethod
    def setUpClass(cls):
        if cls is Case:
            raise unittest.SkipTest('base')
        sys.path.insert(0, str(ROOT / 'tools'))
        cls.addClassCleanup(sys.path.remove, str(ROOT / 'tools'))
        from z30_extensions.container import extract_eg

        cls.stock = extract_eg(SOURCE.read_bytes())
        cls.image, cls.report = build(cls.stock, cls.PRESETS, menu_tab=True)
        cls.features = cls.report['features']
        cls.record = cls.features['fn_zebra_control']['state_offset']

    def boot(self, files=None, settings=None):
        from verify_sound_settings import Fixture

        settings = settings if isinstance(settings, Settings) else Settings(settings or {FN1: 9, FN2: 9, **ALL})
        fixture = Fixture(self.stock, self.image, self.report, {} if files is None else files, properties=settings)
        for address, size in ((fz.MODE, 0x48), (SW0, 4), (REC, 1)):
            fixture.map(address, size)
        labels = int(self.features['menu_framework']['functions']['labels'], 16) & ~1
        for address in (labels, 0x1045F732, 0x1045F74C, 0x1045D54C, 0x10453FAC, 0x1036845A, 0x10368B6E, 0x10368402):
            fixture.u.hook_add(UC_HOOK_CODE, lambda *_: fixture.ret(0), begin=address, end=address)
        fixture.settings = settings
        return fixture

    def choose(self, fixture, key, button):
        rows = self.features['fn_zebra']['rows']
        row = next(r for r in rows if (r['key'], r['button']) == (key, f'Fn{button}'))
        fixture.call(int(row['choose'], 16))

    def press(self, fixture, button=1):
        return fixture.call(fz.BUTTONS[button - 1]['press'], (ACTIONS[button - 1],))

    def set_area(self, fixture, value, focus=AF_S):
        dict.update(fixture.settings, {ac.FOCUS: focus, ac.AREA: value // 100})
        if value // 100 in (4, 6):
            dict.__setitem__(fixture.settings, ac.SUB_L if value // 100 == 4 else ac.SUB_AUTO, value % 100)

    def area(self, fixture):
        s = fixture.settings
        base = s[ac.AREA]
        return base * 100 + (s.get(ac.SUB_L, 0) if base == 4 else s.get(ac.SUB_AUTO, 0) if base == 6 else 0)

    def records(self, fixture):
        """The buttons of highlight, Photo LUT, Starlight and the AF cycle."""
        return tuple(fixture.word(self.record + at) for at in (0, 8, 12, ac.STATE_OFFSET))


class AloneTest(Case):
    PRESETS = ['shutter-sound', 'af-area-cycle']

    def test_every_step_matches_the_model(self):
        """Every focus mode, every area, and ticks: all, none, each one missing, each one alone, and mixes."""
        fixture = self.boot()
        self.choose(fixture, 'area', 1)
        every = (1 << len(TICKS)) - 1
        masks = {every, 0, 0b101010101, 0b010101010}
        masks |= {every ^ (1 << i) for i in range(len(TICKS))} | {1 << i for i in range(len(TICKS))}
        for focus, mask, stop in itertools.product((AF_S, AF_C, AF_A), sorted(masks), ROUND):
            ticks = {key: mask >> i & 1 for i, key in enumerate(TICKS)}
            dict.update(fixture.settings, ticks)
            self.set_area(fixture, stop[0], focus)
            fixture.settings.writes.clear()
            self.assertEqual(self.press(fixture), 0)
            self.assertEqual(self.area(fixture), after(stop[0], focus, ticks), (focus, bin(mask), stop[0]))
            # The stock setter wrote the area keys and nothing else.
            self.assertLessEqual({key for key, _ in fixture.settings.writes}, {ac.AREA, ac.SUB_L, ac.SUB_AUTO})

    def test_only_one_selectable_area(self):
        """Every tick of a7 off: Single-point is left. From elsewhere the press goes there, then does nothing."""
        for button in (1, 2):
            fixture = self.boot(settings={FN1: 9, FN2: 9, **NONE})
            self.choose(fixture, 'area', button)
            for focus in (AF_S, AF_C, AF_A):
                self.set_area(fixture, 601, focus)
                self.press(fixture, button)
                self.assertEqual(self.area(fixture), 100)
                fixture.settings.writes.clear()
                for _ in range(3):
                    self.press(fixture, button)
                    self.assertEqual((self.area(fixture), fixture.settings.writes), (100, []))

    def test_unknown_area_falls_back_into_the_round(self):
        fixture = self.boot(settings={FN1: 9, FN2: 9, **NONE})
        self.choose(fixture, 'area', 1)
        self.set_area(fixture, 500)
        self.press(fixture)
        self.assertEqual(self.area(fixture), 100)

    def test_nothing_in_mf_half_press_recording_or_movie(self):
        fixture = self.boot()
        self.choose(fixture, 'area', 1)
        fixture.settings.writes.clear()
        for focus in (0, MF, 5):
            self.set_area(fixture, 300, focus)
            self.press(fixture)
            self.assertEqual((self.area(fixture), fixture.settings.writes), (300, []))
        self.set_area(fixture, 300)
        blocks = ((SW0, 0x80000000), (SW0, 0x40000000), (REC & ~3, 0xFF << 8 * (REC & 3)), (fz.MODE + 0x44, 1))
        for address, on in blocks:
            fixture.u.mem_write(address, struct.pack('<I', on))
            self.press(fixture)
            self.assertEqual((self.area(fixture), fixture.settings.writes), (300, []), hex(address))
            fixture.u.mem_write(address, bytes(4))
        self.press(fixture)
        self.assertEqual(self.area(fixture), 400)

    def test_overview_shows_its_own_icon(self):
        from z30_extensions.features.menu import images

        names = int(self.features['fn_zebra']['names'], 16)
        data = bytes(self.boot().u.mem_read(names + 12 * fz.NAME_ROWS, 12))
        code, text, icon = struct.unpack('<3I', data)
        self.assertEqual((code, text), (ac.PSEUDO, ac.TEXT))
        self.assertGreaterEqual(icon, images.FIRST_IMAGE)


class SharedTest(Case):
    """With highlight display, Photo LUT and Starlight, which use the same two buttons."""

    PRESETS = ['shutter-sound', 'photo-zebra', 'photo-lut', 'starlight', 'af-area-cycle']

    def test_reassign_with_the_other_functions(self):
        """One function per button; the choice survives a restart; the other button is left alone."""
        fixture = self.boot()
        steps = (
            ('star', 1, (0, 0, 1, 0)),
            ('area', 2, (0, 0, 1, 2)),
            ('zebra', 1, (1, 0, 0, 2)),
            ('plut', 2, (1, 2, 0, 0)),
            ('area', 1, (0, 2, 0, 1)),
            ('star', 2, (0, 0, 2, 1)),
            ('area', 2, (0, 0, 0, 2)),
            ('plut', 1, (0, 1, 0, 2)),
        )
        for key, button, expected in steps:
            self.choose(fixture, key, button)
            self.assertEqual(self.records(fixture), expected, (key, button))
            fixture = self.boot(dict(fixture.files), fixture.settings)
            self.assertEqual(self.records(fixture), expected, (key, button))
            for pressed in (1, 2):
                self.set_area(fixture, 300)
                self.press(fixture, pressed)
                self.assertEqual(self.area(fixture), 400 if expected[3] == pressed else 300, (key, button, pressed))

    def test_a_stock_function_takes_the_button_back(self):
        for button, key in ((1, FN1), (2, FN2)):
            fixture = self.boot()
            self.choose(fixture, 'area', button)
            shadow = int(self.features['fn_zebra']['functions']['fn_key_shadow'], 16)
            self.assertEqual((fixture.settings[key], fixture.call(shadow, (key,))), (0, ac.PSEUDO))
            fixture.call(fz.POST[0], (button - 1, 0))
            self.assertEqual((self.records(fixture), fixture.call(shadow, (key,))), ((0, 0, 0, 0), 0))
            self.assertEqual(self.records(self.boot(dict(fixture.files), fixture.settings)), (0, 0, 0, 0))

    def test_rows_fit_the_extra_screen(self):
        rows = [r['key'] for r in self.features['fn_zebra']['rows'] if r['button'] == 'Fn1']
        self.assertEqual(sorted(rows), ['area', 'plut', 'star', 'zebra'])


if __name__ == '__main__':
    unittest.main()
