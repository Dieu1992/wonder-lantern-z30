# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Wonder Lantern Z30 contributors
# https://github.com/WonderLantern/wonder-lantern-z30
"""The 1080p HQ rows (preset oversampled-1080p): the oversampled copy behind a switch, beside Open gate and Live Photo,
and the rows, icons and i-menu strip that work it. Software only, as in test_oversampled_copy.py."""
import contextlib
import io
import struct
import types
import unittest

import tests.test_oversampled_copy as copy_tests
from tests.test_oversampled_copy import OversampledCopy, SOURCE, STATE_RUN, arm

OTHERS = ['open-gate', 'live-photo', 'video-rot', 'bitrate-slowmo-uncap']


def combined():
    """One card build with everything that shares a site, kept for all classes here."""
    if not hasattr(combined, 'built'):
        from z30_extensions import card
        from z30_extensions.container import extract_eg
        stock = extract_eg(SOURCE.read_bytes())
        resident = card.build_resident(stock)
        with contextlib.redirect_stdout(io.StringIO()):
            combined.built = (stock, resident, card.build_card(stock, [*OTHERS, 'oversampled-1080p'], resident, menu_tab=True))
    return combined.built


@unittest.skipUnless(arm and SOURCE.exists(), 'needs Unicorn, Keystone and the stock firmware')
class SwitchedOn(OversampledCopy):
    """Every test of the copy again, in the combined build with a 1080p HQ row chosen."""
    test_observer_leaves_the_recorded_frame_alone = None       # D0 and D0b have no switch
    test_probe_copies_but_the_clip_stays_4k = None
    test_every_hook_runs_all_it_displaced = None               # SwitchedOff compares them with stock
    on = 1

    @classmethod
    def setUpClass(cls):
        from z30_extensions import card
        from z30_extensions.features.research import oversampled_copy as route
        cls.card, cls.route = card, route
        cls.stock, resident, (patch, report) = combined()
        cls.image, cls.features = resident.image, report['features']
        cls.patches = {True: (patch, cls.features)}

    def machine(self, copy):
        h = super().machine(True)
        h.put(self.flag(), self.on)
        return h

    def flag(self):
        return STATE_RUN + self.features['oversampled_1080p']['switch_offset']

    def test_every_frame_gets_its_own_buffer(self):
        for site, _ in self.route.COLUMNS:
            for rate in (4, 5, 6):
                self.assertEqual(self.column(site, rate, 1), 4)
            self.assertEqual(self.column(site, 4, 5), 6)       # an external display has its own rate
            self.assertEqual(self.column(site, 2, 1), 6)       # not a 24/25/30p movie

    def column(self, site, rate, external):
        from replay_video_handoff import BACK
        h = self.machine(True)
        self.frame(h, 2)
        h.u.mem_write(BACK + 0x4d6, bytes([rate]))
        h.put(BACK + 0xac, external)
        h.u.mem_write(BACK + 0xd4, bytes([6]))
        h.call(site, BACK, 0, 5, 0xC2345CEC, stop=self.route.EXPAND, regs={10: rate})
        self.assertEqual((h.reg(0), h.reg(2), h.reg(3)), (rate, 5, 0xC2345CEC))
        self.assertEqual(h.u.reg_read(arm.UC_ARM_REG_LR), (site + 10) | 1)
        return h.reg(1)

    def test_the_cover_is_the_1080p_picture(self):
        """The recorded frame of a stock 1080p clip, and ours, must give the cover code the same description."""
        from replay_video_handoff import DST
        seen = []
        for back in (1, 2):
            h = self.machine(True)
            self.frame(h, back)
            before = bytes(h.u.mem_read(DST, 0x80))
            h.call(0x1009F884, DST + 0x18, 0x12345678, stop=0x1009F8B2)
            frame = h.reg(8)
            self.assertEqual(h.u.mem_read(DST, 0x80), before)
            self.assertEqual((h.reg(4), h.reg(6), h.reg(7)), (1, 1, 0x12345678))
            self.assertEqual(h.u.mem_read(h.reg(0), 1), b'\1')     # the 1080p layout
            seen.append(bytes(h.u.mem_read(frame, 28)))
        self.assertEqual(seen[0], seen[1])


class SwitchedOff(SwitchedOn):
    """No row chosen: the same build must behave as the stock code at every site."""
    on = 0
    test_the_copy_is_switched_on_with_the_4k_output = None
    test_copy_makes_a_stock_1080p_frame = None
    test_no_usable_copy_still_gives_the_encoder_its_size = None
    test_the_stock_copy_is_exactly_half = None
    test_the_cover_is_the_1080p_picture = None

    def test_every_hook_runs_all_it_displaced(self):
        # Only the edits to compare; the combined build has many more.
        patch, features = self.patches[True]
        sites = {int(a, 16) for a in features['oversampled_1080p']['sites']}
        ours = types.SimpleNamespace(tail=patch.tail, relocs=patch.relocs, link_base=patch.link_base,
                                     edits=[e for e in patch.edits if e.address in sites])
        self.assertEqual(len(ours.edits), len(sites))
        self.patches = {True: (ours, features)}
        copy_tests.OversampledCopy.test_every_hook_runs_all_it_displaced(self)

    def test_every_frame_gets_its_own_buffer(self):
        for site, _ in self.route.COLUMNS:
            for rate in (4, 5, 6):
                self.assertEqual(self.column(site, rate, 1), 6)

    def test_the_4k_frame_goes_to_the_encoder_untouched(self):
        from replay_video_handoff import DST, TASK, CTX
        h = self.machine(True)
        self.frame(h)
        before = bytes(h.u.mem_read(DST, 0x68))
        pointer, _ = self.submit(h)
        self.assertEqual((pointer, h.transfers, h.u.mem_read(DST, 0x68)), (DST + 0x18, [], before))
        self.assertEqual(self.trace(h)['submits'], 0)
        h.put(CTX + 0x30, 1)
        h.setup()
        self.assertEqual((h.word(TASK + 0x7ec), h.word(TASK + 0x7f4)), (0, 1))
        h.call(0x1009F884, DST + 0x18, 1, stop=0x1009F8B2)
        self.assertEqual((h.reg(8), h.u.mem_read(h.reg(0), 1)), (DST + 0x18, b'\2'))

    def test_only_the_half_size_clip_is_tagged_bt601(self):
        from replay_video_handoff import REQUEST, SUBMIT
        import verify_native_og as og
        h = self.machine(True)
        h.u.mem_map(og.MMIO, 0x2000)
        h.u.mem_write(REQUEST + 0x6e, bytes([0, 4, 0]))
        h.call(0x102AC590, REQUEST, og.CONFIG)
        self.assertEqual(h.call(0x102C9B5E, stop=0x102C9C2C), 0)
        self.assertEqual(h.get(SUBMIT + 2, '2H'), (3840, 2160))
        h.call(0x102DFF5C, SUBMIT, 0, 0, 0)
        self.assertEqual(h.get(SUBMIT + 0x10, 'I3B'), (1, 1, 1, 1))
        info, params = 0xC3700000, 0xC3701000
        h.put(params, 3840, 2160)
        h.call(0x102EF402, info + 0x100, params, stop=0x102EF416)
        self.assertEqual(h.get(info + 0x100 + 0x430, '2I'), (3840, 2160))
        h.call(0x102EB7D2, info, info + 4)
        address, size = h.get(info, '2I')
        self.assertEqual(bytes(h.u.mem_read(address, size)), b'nclc' + struct.pack('>3H', 1, 1, 1))

    def test_encoder_and_track_size(self):
        from replay_video_handoff import REQUEST, SUBMIT
        import verify_native_og as og
        h = self.machine(True)
        h.u.mem_map(og.MMIO, 0x2000)
        for mode, size in ((0, (3840, 2160)), (1, (1920, 1080)), (2, (1280, 720))):
            h.u.mem_write(REQUEST + 0x6e, bytes([mode, 4, 0]))
            h.call(0x102AC590, REQUEST, og.CONFIG)
            self.assertEqual(h.call(0x102C9B5E, stop=0x102C9C2C), 0)
            self.assertEqual(h.get(SUBMIT + 2, '2H'), size)
            h.call(0x102DFF5C, SUBMIT, 0, 0, 0)
            self.assertEqual(h.get(SUBMIT + 0x61, 'B')[0] == 51, mode == 0)

    def test_live_photo_still_gets_its_copy(self):
        """Live Photo armed: the shared sites do what they did before."""
        from replay_video_handoff import BACK, TASK
        live, switch = self.features['live_photo'], int(self.features['oversampled_1080p']['switch'], 16)
        armed = live['state'] + live['fields']['armed'] - switch + self.flag()
        h = self.machine(True)
        self.frame(h, 2)
        h.put(armed, 1)
        h.setup()
        self.assertEqual(h.word(TASK + 0x7ec), 1)
        for site, _ in self.route.COLUMNS:
            h.u.mem_write(BACK + 0xd4, bytes([6]))
            h.call(site, BACK, 0, 5, 0xC2345CEC, stop=self.route.EXPAND, regs={10: 6})
            self.assertEqual(h.reg(1), 4)


@unittest.skipUnless(arm and SOURCE.exists(), 'needs Unicorn, Keystone and the stock firmware')
class Rows(unittest.TestCase):
    TAIL = 0x20000000
    SIZES = {0xC02: 2, 0xC03: 4, 0xC04: 0}

    @classmethod
    def setUpClass(cls):
        from z30_extensions.build import build
        from z30_extensions.container import extract_eg
        from z30_extensions.features.research import cmos_window as cw
        cls.cw, cls.stock = cw, extract_eg(SOURCE.read_bytes())
        with contextlib.redirect_stdout(io.StringIO()):
            cls.plan, cls.report = build(cls.stock, ['shutter-sound', *OTHERS, 'oversampled-1080p'], card=True,
                                         tail_base=cls.TAIL, resident=dict(cjk_font_table=0x10001000), menu_tab=True)
        cls.f = cls.report['features']
        cls.og, cls.rows = cls.f['open_gate'], cls.f['open_gate']['frame_size_rows']
        image = bytearray(cls.plan.image.data)
        for edit in cls.plan.edits:
            image[edit.offset:edit.offset + len(edit.replacement)] = edit.replacement
        cls.image = bytes(image)
        cls.fn = {k: int(v, 16) & ~1 for k, v in cls.f['menu_framework']['functions'].items()}

    def boot(self, files, row=0, real=False):
        """A powered-on menu. The camera's own size is stock row ROW; rows 0-2 are 4K 30/25/24p."""
        from unicorn import UC_HOOK_CODE
        from verify_sound_settings import Fixture
        settings = {}
        fx = Fixture(self.stock, self.image, self.report, files, initialize=False, properties=settings)
        u, fx.settings = fx.u, settings
        u.mem_map(self.TAIL, (len(self.plan.tail) + 0xFFFF) & ~0xFFFF)
        u.mem_write(self.TAIL, bytes(self.plan.tail))
        fx.size, fx.stock_calls = row, []

        def stub(address, action):
            u.hook_add(UC_HOOK_CODE, lambda *_: fx.ret(action()), begin=address & ~1, end=address & ~1)

        def lookup():       # the stock (size, rate, 0) triple's row
            u.mem_write(u.reg_read(arm.UC_ARM_REG_R3), struct.pack('<I', fx.size))
            return 1
        if not real:
            stub(0x1042DFE0, lookup)
        for i, handler in enumerate(self.cw.FRAME_HANDLERS):
            def chosen(i=i):
                fx.stock_calls.append((i, u.reg_read(arm.UC_ARM_REG_R0)))
                fx.size = i
                return 0
            stub(handler, chosen)
        fx.map(self.cw.CELL_IMAGES, 64)
        for address, size in ((self.cw.STRIP_IDS, 26), (self.cw.STRIP_TITLES, 52)):
            fx.map(address, size)
            u.mem_write(address, self.stock_read(address, size))
        fx.state = fx.call(self.fn['ensure'])
        fx.on = lambda: struct.unpack('<I', u.mem_read(self.og['hq_flag'], 4))[0]
        fx.preset = lambda: fx.word(self.og['state_offset'] + self.og['preset_offset'])
        fx.cells = lambda: [struct.unpack('<I', u.mem_read(self.cw.CELL_IMAGES + 8 + 20 * i, 4))[0] for i in range(3)]
        return fx

    def test_a_row_sets_the_choice_and_any_other_row_ends_it(self):
        hq = [int(a, 16) for a in self.rows['hq']['rows']]
        og = [int(a, 16) for a in self.rows['og_rows']]
        wraps = [int(a, 16) for a in self.rows['wraps']]
        first = int(self.rows['icon_remap']['hq_first'], 16)
        files = {}
        fx = self.boot(files)
        self.assertEqual((fx.on(), fx.preset()), (0, 0))           # off until chosen
        for i, row in enumerate(hq):
            for other, preset, target in ((og[i], self.cw.FULL_PRESET, i), (wraps[0], 0, 0), (wraps[7], 0, 7)):
                fx.stock_calls.clear()
                fx.call(row, (0x50040000,))
                self.assertEqual((fx.on(), fx.preset()), (1, 0))
                self.assertEqual(fx.stock_calls, [(i, 0x50040000)])        # the stock 4K row of the same rate
                self.assertEqual(fx.cells(), self.cw.og_compact(first))
                self.assertEqual(self.boot(files).on(), 1)                  # after power-off
                fx.call(other, (0x50040000,))
                self.assertEqual((fx.on(), fx.preset()), (0, preset))
                self.assertEqual(fx.stock_calls[1:], [(target, 0x50040000)])
                self.assertNotEqual(fx.cells(), self.cw.og_compact(first))
                self.assertEqual(self.boot(files).on(), 0)
        fx.call(og[0], (0,))
        fx.call(hq[1], (0,))
        self.assertEqual((fx.on(), fx.preset()), (1, 0))           # straight from Open gate

    def test_saved_only_when_it_changes(self):
        fx = self.boot({})
        hq = [int(a, 16) for a in self.rows['hq']['rows']]
        writes = lambda: fx.calls.count('0x102c8a6a')
        fx.call(hq[0], (0,))
        before = writes()
        self.assertGreater(before, 0)
        fx.call(hq[2], (0,))
        fx.call(hq[2], (0,))
        self.assertEqual(writes(), before)

    def strip(self, fx):
        """What the i menu's size strip shows for its 13 items: images, titles."""
        return (struct.unpack('<13H', fx.u.mem_read(self.cw.STRIP_IDS, 26)),
                struct.unpack('<13I', fx.u.mem_read(self.cw.STRIP_TITLES, 52)))

    def test_ok_on_the_i_menu_size_cell_opens_the_dial_strip(self):
        from unicorn import UC_HOOK_CODE
        cw, fx = self.cw, self.boot({})
        fx.map(cw.IMENU_MODE, 0x40)
        action = lambda: struct.unpack('<I', fx.u.mem_read(cw.IMENU_MODE + cw.IMENU_ACTION, 4))[0]
        entered = []
        fx.u.hook_add(UC_HOOK_CODE, lambda *_: (entered.append((fx.u.reg_read(arm.UC_ARM_REG_R0), action())), fx.ret(0)),
                      begin=cw.IMENU_ENTER, end=cw.IMENU_ENTER)

        def reaches(entry, stops, item=0x40, movie=1):
            """Where the code at a hooked site goes, and the strips it opened: (mode, dial event)."""
            seen = []
            hooks = [fx.u.hook_add(UC_HOOK_CODE, lambda *_, a=a: (seen.append(a), fx.u.emu_stop()), begin=a, end=a)
                     for a in stops]
            stack = fx.u.reg_read(arm.UC_ARM_REG_SP)
            entered.clear()
            fx.u.mem_write(cw.IMENU_MODE + cw.IMENU_ACTION, struct.pack('<I', 0x46))
            fx.u.mem_write(stack - 0x100, struct.pack('<10I', *range(1, 10), stops[0] | 1))
            for reg, value in dict(R0=item if entry == 0x1042E098 else movie, R4=item, R9=1, SP=stack - 0x100).items():
                fx.u.reg_write(getattr(arm, 'UC_ARM_REG_' + reg), value)
            fx.u.emu_start(entry | 1, 0, count=20000)
            if seen[0] == 0x50040100:           # back to the caller of the OK handler, as its own exit does
                self.assertEqual([fx.u.reg_read(getattr(arm, f'UC_ARM_REG_R{i}')) for i in range(10)], [0, *range(1, 10)])
                self.assertEqual(fx.u.reg_read(arm.UC_ARM_REG_SP), stack - 0x100 + 40)
            fx.u.reg_write(arm.UC_ARM_REG_SP, stack)
            for hook in hooks:
                fx.u.hook_del(hook)
            return seen[0], list(entered)
        done, page, photo = 0x50040100, 0x103DF7B2, 0x103DF730
        ok = lambda **kw: reaches(cw.IMENU_OK_ROUTE, (done, page, photo), **kw)
        dial = lambda: reaches(0x1042E098, (0x1042E18C, 0x1042E0C2))[0]
        fx.map(0x50040000, 0x1000)
        strip = (done, [(2, 0)])
        self.assertEqual((ok(), dial()), (strip, 0x1042E0C2))                   # stock 4K
        fx.call(int(self.rows['hq']['rows'][1], 16), (0,))
        self.assertEqual((ok(), dial(), fx.on()), (strip, 0x1042E0C2, 1))       # 1080p HQ
        self.assertEqual(ok(item=0x2B), (page, []))                             # another movie cell: its stock page
        self.assertEqual(ok(movie=0), (photo, []))                              # and every photo cell
        fx.size = 7                 # the size was reset to 1080p elsewhere
        self.assertEqual((ok(), fx.on()), (strip, 0))
        fx.call(int(self.rows['og_rows'][1], 16), (0,))
        self.assertEqual((ok(), dial()), ((done, []), 0x1042E18C))              # Open gate: both locked

    def dials(self, files, row, real=False):
        """boot() with the stock step handler, its strip and the size's own lock replaced by recorders."""
        from unicorn import UC_HOOK_CODE
        fx = self.boot(files, row, real)
        u = fx.u
        fx.moves, fx.steps, fx.refreshed, fx.titled, fx.locked, fx.hidden = [], [], [], [], 0, 0
        fx.map(self.cw.IMENU_MODE, 4)
        fx.mode = lambda value: u.mem_write(self.cw.IMENU_MODE, bytes([value]))
        fx.mode(2)

        def stock_step():               # past its prologue: r4-r11 and lr are on the stack, then its fifth argument
            stack = u.reg_read(arm.UC_ARM_REG_SP)
            regs = [u.reg_read(getattr(arm, f'UC_ARM_REG_R{i}')) for i in range(4)]
            saved = struct.unpack('<9I', u.mem_read(stack, 36))
            steps, = struct.unpack('<I', u.mem_read(stack + 36, 4))
            event = regs[1]
            assert (u.reg_read(arm.UC_ARM_REG_R4), u.reg_read(arm.UC_ARM_REG_R8)) == (event, 0xC02)
            fx.steps.append((*regs, steps))
            moved = 0
            if event in (0x45, 0x46):
                fx.size, moved = (fx.size + (1 if event == 0x46 else -1)) % 13, 1
                u.mem_write(steps, struct.pack('<I', 1))
            for i, value in enumerate(saved[:8]):
                u.reg_write(getattr(arm, f'UC_ARM_REG_R{4 + i}'), value)
            u.reg_write(arm.UC_ARM_REG_SP, stack + 36)
            u.reg_write(arm.UC_ARM_REG_LR, saved[8])
            return moved
        for address, action in (*(() if real else ((self.cw.IMENU_STEP + 10, stock_step),)), (0x104BACBC, lambda: fx.locked),
                                (self.cw.STRIP_REFRESH, lambda: fx.refreshed.append(self.strip(fx)) or 0),
                                (self.cw.STRIP_HIDDEN, lambda: fx.hidden),
                                (self.cw.STRIP_TITLE, lambda: fx.titled.append(u.reg_read(arm.UC_ARM_REG_R0)) or 0)):
            u.hook_add(UC_HOOK_CODE, lambda *_, action=action: fx.ret(action()), begin=address, end=address)
        fx.map(0x50040000, 0x1000)

        def turn(event, item=0x40):
            fx.steps.clear(); fx.refreshed.clear(); fx.titled.clear()
            u.mem_write(0x50040000, bytes(4))
            entry_stack = []
            hook = u.hook_add(UC_HOOK_CODE, lambda uc, *_: (
                entry_stack or (entry_stack.append(1), uc.mem_write(uc.reg_read(arm.UC_ARM_REG_SP),
                                                                    struct.pack('<I', 0x50040000)))),
                begin=self.cw.IMENU_STEP, end=self.cw.IMENU_STEP)
            result = fx.call(self.cw.IMENU_STEP, (item, event, 2, 3))
            u.hook_del(hook)
            return result, struct.unpack('<I', u.mem_read(0x50040000, 4))[0]

        def close():
            """The strip's exit: our hook, then the stock code with what it displaced done."""
            reached = []
            hook = u.hook_add(UC_HOOK_CODE, lambda uc, *_: (reached.append((
                uc.reg_read(arm.UC_ARM_REG_R4), uc.reg_read(arm.UC_ARM_REG_R0) == uc.reg_read(arm.UC_ARM_REG_SP),
                bytes(uc.mem_read(uc.reg_read(arm.UC_ARM_REG_SP), 4)))), uc.reg_write(arm.UC_ARM_REG_PC, 0x1042D1BC | 1)),
                begin=self.cw.IMENU_MOVIE_SYNC + 8, end=self.cw.IMENU_MOVIE_SYNC + 8)
            fx.call(self.cw.IMENU_MOVIE_SYNC, ())          # its own pop checks the stack and registers
            u.hook_del(hook)
            self.assertEqual(reached, [(0, True, bytes(4))])
        fx.turn, fx.close = turn, close
        return fx

    def test_the_second_dial_switches_4k_and_1080p_hq(self):
        cw, files = self.cw, {}
        first = int(self.rows['icon_remap']['hq_first'], 16)
        fx = self.dials(files, 0)
        stock = self.strip(fx)
        self.assertEqual(stock[0][:3], cw.CELL_4K)
        writes = lambda: fx.calls.count('0x102c8a6a')
        marked = (tuple(cw.og_compact(first)) + stock[0][3:], stock[1][7:10] + stock[1][3:])
        for row in range(3):
            for event in (0x47, 0x48):
                fx.size = row
                before = writes()
                for on in (1, 0, 1):
                    self.assertEqual(fx.turn(event), (0, 0))        # the strip does not move
                    self.assertEqual((fx.on(), fx.steps, fx.size), (on, [], row))
                    self.assertEqual(fx.refreshed, [marked if on else stock])
                    self.assertEqual(fx.titled, [stock[1][row + 7 * on]])
                    self.assertEqual(fx.cells(), list((marked if on else stock)[0][:3]))
                    self.assertEqual(fx.preset(), 0)
                self.assertEqual(writes(), before)                   # nothing goes to the card while turning
                fx.close()
                saved = writes()
                self.assertGreater(saved, before)
                self.assertEqual(self.boot(files, row).on(), 1)       # after power-off
                self.assertEqual(self.strip(self.boot(files, row)), marked)
                fx.close()
                self.assertEqual(writes(), saved)                    # once
                fx.turn(event)
                fx.close()
                self.assertEqual(self.boot(files, row).on(), 0)
                self.assertEqual(self.strip(self.boot(files, row)), stock)

    def test_the_second_dial_is_stock_outside_the_strip(self):
        fx = self.dials({}, 0)
        for mode in (0, 1, 3):
            fx.mode(mode)
            self.assertEqual(fx.turn(0x48), (0, 0))
            self.assertEqual((fx.on(), fx.steps, fx.refreshed), (0, [(0x40, 0x48, 2, 3, 0x50040000)], []))
        fx.mode(2)
        fx.hidden = 2
        fx.turn(0x48)
        self.assertEqual((fx.on(), len(fx.refreshed), fx.titled), (1, 1, []))

    def test_the_second_dial_is_stock_beyond_4k(self):
        fx = self.dials({}, 0)
        for size in range(3, 13):
            fx.size = size
            for event in (0x47, 0x48):
                self.assertEqual(fx.turn(event), (0, 0))
                self.assertEqual((fx.on(), fx.steps), (0, [(0x40, event, 2, 3, 0x50040000)]))

    def test_the_first_dial_is_stock_outside_the_strip(self):
        fx = self.dials({}, 2)
        fx.mode(0)
        self.assertEqual(fx.turn(0x46), (1, 1))
        self.assertEqual((fx.size, fx.on(), fx.moves), (3, 0, []))
        self.assertEqual(fx.turn(0x45), (1, 1))
        self.assertEqual((fx.size, fx.on(), fx.moves), (2, 0, []))

    # The order of the sizes on the first dial: (row of the stock list, 1080p HQ)
    ORDER = [(0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1), *((row, 0) for row in range(3, 13))]

    def live(self, files, quality=2):
        """The stock strip's own dial handler, size steps and row lookup, on settings held here."""
        from unicorn import UC_HOOK_CODE
        fx = self.dials(files, 0, real=True)
        u, cw = fx.u, self.cw
        fx.settings.update({0xC02: 2, 0xC03: 4, 0xC04: 0, 0xC05: quality, 0x188C: 1})
        fx.cursor, fx.item, fx.closed, fx.clicks = 0, 0x40, [], 1
        reg = lambda i: u.reg_read(getattr(arm, f'UC_ARM_REG_R{i}'))

        def batch():
            keys, values = (struct.unpack(f'<{reg(2)}I', u.mem_read(reg(i), 4 * reg(2))) for i in (0, 1))
            fx.settings.update(zip(keys, values))
            return 1

        def move():
            fx.moves.append(reg(0))
            fx.cursor = (fx.cursor + (1 if reg(0) == 0x46 else -1)) % 13
            return 0
        for address, action in ((0x10465998, batch), (cw.STRIP_MOVE, move), (cw.IMENU_ITEM, lambda: fx.item), (0x10484E2C, lambda: 0),
                                (cw.IMENU_ENTER, lambda: fx.closed.append(reg(0)) or 0),
                                (0x102F7AF6, lambda: fx.clicks)):
            u.hook_add(UC_HOOK_CODE, lambda *_, action=action: fx.ret(action()), begin=address, end=address)
        for address, size in ((0xC18290F0, 16), (0xC186FCD8 + 4 * 0x40, 4)):
            fx.map(address, size)
            u.mem_write(address, self.stock_read(address, size))
        for address, size in ((0xC182DC4C + 0x48, 4), (0xC201A288, 32), (0xC2019A2C, 16)):
            fx.map(address, size)
            u.mem_write(address, bytes(size))
        fx.hidden = 2                    # the strip is moving: its own callback sets the title at the end
        rows = [(2, 4, 0), (2, 5, 0), (2, 6, 0), (1, 0, 0), (1, 1, 0), (1, 2, 0), (1, 3, 0), (1, 4, 0), (1, 5, 0),
                (1, 6, 0), (1, 4, 1), (1, 5, 1), (1, 6, 2)]

        def at():
            row = rows.index(tuple(fx.settings[key] if key != 0xC04 or fx.settings[0xC02] == 1 else 0
                                   for key in (0xC02, 0xC03, 0xC04)))
            self.assertEqual(fx.cursor, row)        # the strip stands on the camera's size
            return row, fx.on()

        def put(place):
            row, on = place
            fx.settings.update(zip((0xC02, 0xC03, 0xC04), rows[0]))
            if fx.on() != on:           # the second dial, at 4K
                mode = bytes(u.mem_read(cw.IMENU_MODE, 1))
                fx.mode(2)
                self.assertEqual(fx.call(0x103E03DE, ()), 0)
                u.mem_write(cw.IMENU_MODE, mode)
            self.assertEqual(fx.on(), on)
            fx.settings.update(zip((0xC02, 0xC03, 0xC04), rows[row]))
            fx.cursor = row
        fx.at, fx.put = at, put
        return fx

    def test_the_first_dial_goes_round_4k_hq_and_the_rest(self):
        first = int(self.rows['icon_remap']['hq_first'], 16)
        for quality in (1, 2):
            files = {}
            fx = self.live(files, quality)
            stock = self.strip(fx)
            marked = (tuple(self.cw.og_compact(first)) + stock[0][3:], stock[1][7:10] + stock[1][3:])
            for handler, way in ((0x103E03DA, 1), (0x103E03D6, -1)):
                for start in range(16):
                    fx.put(self.ORDER[start])
                    self.assertEqual(fx.at(), self.ORDER[start])
                    for clicks in (1, 2, 3, 16):
                        fx.clicks, place = clicks, self.ORDER.index(fx.at())
                        self.assertEqual(fx.call(handler, ()), 1)
                        self.assertEqual(fx.at(), self.ORDER[(place + way * clicks) % 16], (start, way, clicks))
                        self.assertEqual(self.strip(fx), marked if fx.on() else stock)
                        self.assertEqual(fx.preset(), 0)

    def test_the_choice_made_with_the_first_dial_is_kept(self):
        files = {}
        fx = self.live(files)
        writes = lambda: fx.calls.count('0x102c8a6a')
        for start, way, end in ((2, 0x46, (0, 1)), (3, 0x45, (2, 0)), (6, 0x45, (2, 1)), (5, 0x46, (3, 0))):
            fx.put(self.ORDER[start])
            before = writes()
            fx.call(0x103E03DA if way == 0x46 else 0x103E03D6, ())
            self.assertEqual((fx.at(), writes()), (end, before))
            fx.close()
            self.assertGreater(writes(), before)
            self.assertEqual(self.boot(files, end[0]).on(), end[1])

    def test_left_and_right_step_the_size_strip_opened_with_ok(self):
        from unicorn import UC_HOOK_CODE
        cw = self.cw
        fx = self.live({})
        u = fx.u
        fx.map(cw.IMENU_MODE, 0x40)
        left, right, stock = 3, 2, {3: 0x103DF4C8, 2: 0x103DF5E2}
        reached = []
        for address in stock.values():
            u.hook_add(UC_HOOK_CODE, lambda *_, a=address: (reached.append(a), fx.ret(1)), begin=address, end=address)

        def key(code, mode=2, action=0):
            """The stock key dispatcher (0x103DEC9A): the handler it finds for a key in the i menu, run."""
            reached.clear(); fx.closed.clear(); fx.moves.clear()
            u.mem_write(cw.IMENU_MODE, bytes([mode]))
            u.mem_write(cw.IMENU_MODE + cw.IMENU_ACTION, struct.pack('<I', action))
            table, = struct.unpack('<I', u.mem_read(cw.IMENU_KEYS_LITERALS[0], 4))
            self.assertEqual(struct.unpack('<I', u.mem_read(cw.IMENU_KEYS_LITERALS[1], 4))[0], table)
            keys, count = struct.unpack('<2I', u.mem_read(table + 8 * mode, 8))
            row = fx.call(0x103E46D0, (keys, count, code))
            return fx.call(struct.unpack('<I', u.mem_read(keys + 8 * row + 4, 4))[0] & ~1, ())
        fx.clicks = 7                                  # a dial's last count: not a key's
        for start in range(16):
            for code, way in ((right, 1), (left, -1)):
                fx.put(self.ORDER[start])
                self.assertEqual(key(code), 1)
                self.assertEqual(fx.at(), self.ORDER[(start + way) % 16])
                self.assertEqual((reached, fx.closed), ([], []))
        fx.put((2, 0))
        for case in (dict(action=0x46), dict(movie=0), dict(item=0x2B)):      # opened with a dial; other strips
            fx.settings[0x188C], fx.item = case.pop('movie', 1), case.pop('item', 0x40)
            for code in (left, right):
                self.assertEqual(key(code, **case), 1)
                self.assertEqual((reached, fx.closed, fx.at()), ([stock[code]], [0], (2, 0)))
        # Nothing else in the three key tables differs from stock.
        table, = struct.unpack('<I', u.mem_read(cw.IMENU_KEYS_LITERALS[0], 4))
        new, old = (struct.unpack('<8I', data) for data in (u.mem_read(table, 32), self.stock_read(cw.IMENU_KEYS, 32)))
        self.assertEqual([a for a, b in zip(new, old) if a != b], [new[4]])
        new, old = (struct.unpack('<58I', data) for data in (u.mem_read(new[4], 232), self.stock_read(old[4], 232)))
        changed = [i for i in range(58) if new[i] != old[i]]
        self.assertEqual(sorted((old[i - 1], old[i] & ~1) for i in changed), [(2, 0x103E03F6), (3, 0x103E03E6)])

    def test_a_dial_on_the_grid_opens_the_strip_and_takes_the_first_step(self):
        fx = self.live({})
        for start in range(16):
            for event, way in ((0x46, 1), (0x45, -1), (0, 0)):            # 0: opened with OK
                fx.put(self.ORDER[start])
                fx.call(0x103DFF9E, (event,))
                self.assertEqual(fx.at(), self.ORDER[(start + way) % 16])

    def test_ok_in_the_movie_grid_opens_the_strip(self):
        """The whole stock OK handler, with every hook of this build in it."""
        from unicorn import UC_HOOK_CODE
        cw, fx = self.cw, self.live({})
        u = fx.u
        fx.map(cw.IMENU_MODE, 0x100)
        u.mem_write(cw.IMENU_MODE, bytes([0, 0x30]))              # the movie grid
        u.mem_write(cw.IMENU_MODE + cw.IMENU_ACTION, struct.pack('<I', 0x46))

        def available():
            u.mem_write(u.reg_read(arm.UC_ARM_REG_R0), struct.pack('<2I', 0, fx.off))
            return 0
        for address, action in ((0x1042B52A, lambda: 2), (0x1042B65E, lambda: 1), (0x1042BBEC, available),
                                (0x10438B28, lambda: 0)):
            u.hook_add(UC_HOOK_CODE, lambda *_, action=action: fx.ret(action()), begin=address, end=address)
        for place in ((0, 0), (2, 0), (1, 1), (3, 0), (12, 0)):
            fx.put(place)
            for fx.off in (0, 1):                                  # a greyed cell stays shut
                fx.closed.clear()
                self.assertEqual(fx.call(0x103DF6B4, ()), 0)
                self.assertEqual((fx.closed, fx.at()), ([] if fx.off else [2], place))
        self.assertEqual(u.mem_read(cw.IMENU_MODE + cw.IMENU_ACTION, 4), bytes(4))

    def test_locked_the_strip_stays(self):
        fx = self.live({})
        for place in ((2, 0), (0, 1), (3, 0)):
            fx.put(place)
            fx.locked = 1                # recording
            for handler in (0x103E03DA, 0x103E03D6):
                fx.moves.clear()
                fx.call(handler, ())
                self.assertEqual((fx.at(), fx.moves), (place, []))
            fx.locked = 0

    def test_the_second_dial_does_nothing_while_the_size_is_locked(self):
        files = {}
        fx = self.dials(files, 1)
        fx.turn(0x48)
        before, fx.locked = fx.calls.count('0x102c8a6a'), 1          # recording
        self.assertEqual(fx.turn(0x48), (0, 0))
        self.assertEqual((fx.on(), fx.refreshed), (1, []))
        fx.close()
        self.assertEqual(fx.calls.count('0x102c8a6a'), before)       # and the card is left alone
        fx.locked = 0
        fx.close()
        self.assertEqual(self.boot(files, 1).on(), 1)
        fx.call(int(self.rows['og_rows'][1], 16), (0,))              # Open gate locks both dials
        for event in range(0x45, 0x49):
            self.assertEqual(fx.turn(event), (0, 0))
            self.assertEqual((fx.on(), fx.steps, fx.preset()), (0, [], self.cw.FULL_PRESET))

    def test_the_list_has_the_rows_and_icons_of_their_own(self):
        from z30_extensions.features.menu.images import FIRST_IMAGE, IMAGE_TABLE, PALETTE
        from z30_extensions.platform.z30_120 import StockImage
        cw = self.cw
        im = StockImage(self.stock)
        im.data = self.image
        tail = lambda a, n: bytes(self.plan.tail[a - self.TAIL:a - self.TAIL + n])
        header = im.words(int(self.rows['source'], 16), 7)
        self.assertEqual(header[5] & 0xffff, 19)
        first = int(self.rows['icon_remap']['hq_first'], 16)
        ids = [int(i, 16) for i in self.rows['ids']]
        self.assertEqual(len(set(ids)), (header[5] & 0xffff) - 13)
        for i in range(3):
            stock = struct.unpack('<7I', tail(header[3] + i * 28, 28))
            entry = struct.unpack('<7I', tail(header[3] + (16 + i) * 28, 28))
            self.assertEqual(entry[:4] + entry[5:], (cw.HQ_SLOT + i, *stock[1:4], first + i, ids[3 + i]))
        table = int(self.f['images']['table'], 16)
        seen = set()
        plain = (0x277, 0x275, 0x273, 0x278, 0x276, 0x274, *range(0xCC7, 0xCD3))        # the stock 1080 icons
        def stock_icon(ident):
            entry = im.read(IMAGE_TABLE + ident * 20, 20)
            size, pointer = struct.unpack_from('<I8xI', entry, 4)
            return entry[:4], *cw._icon_pixels(im.read(pointer, size), entry[:4] == PALETTE)
        differ = lambda one, two, half: sum(a > 127 != (b > 127) for x, y in zip(one, two) for a, b in zip(x[:half], y[:half]))
        for i, (source, full_hd, (open_gate, og_kind)) in enumerate(zip(cw.MOVIE_ICONS, plain, cw.movie_icons(im), strict=True)):
            entry = tail(table + (first + i - FIRST_IMAGE) * 20, 20)
            size, pointer = struct.unpack_from('<I8xI', entry, 4)
            ours = tail(pointer, size)
            seen.add(ours)
            kind, sw, sh, uhd = stock_icon(source)                # HQ stands where the camera shows a 4K icon
            self.assertEqual((entry[:4], og_kind), (kind, kind))
            w, h, pixels = cw._icon_pixels(ours, kind == PALETTE)
            self.assertEqual((w, h), (sw, sh))
            half = {72: 44, 64: 38, 68: 42}[w]
            self.assertTrue(all(a[half:] == b[half:] for a, b in zip(pixels, uhd)))           # the rate badge
            # The film frame says HQ: far from 1080, 2160 and OG alike.
            hd = stock_icon(full_hd)[3]
            self.assertGreater(min(differ(pixels, hd, half), differ(pixels, uhd, half)), half * h // 8)
            self.assertGreater(differ(pixels, cw._icon_pixels(open_gate, kind == PALETTE)[2], half), 20)
        self.assertEqual(len(seen), 18)

    def test_the_live_view_and_shooting_menu_icons_follow(self):
        cw = self.cw
        fx = self.boot({})
        first = int(self.rows['icon_remap']['hq_first'], 16)
        og = int(self.rows['icons'][0], 16)
        full = self.og['state_offset'] + self.og['preset_offset']
        site = {edit.name: edit for edit in self.plan.edits}
        for name, address, regs, end in (
                ('Open gate: select live-view movie fill and outline IDs', cw.HUD_PAIR_SITE, {}, cw.HUD_PAIR_SITE + 10),
                ('Open gate: select movie shooting menu summary icon', cw.MOVIE_MENU_SITE,
                 {'R1': cw.MOVIE_MENU_TABLES[0]}, cw.MOVIE_MENU_SITE + 10)):
            self.assertIn(name, site)
            for on, preset, base in ((0, 0, None), (1, 0, first), (0, cw.FULL_PRESET, og)):
                fx.u.mem_write(self.og['hq_flag'], struct.pack('<I', on))
                fx.set(full, preset)
                for row in range(5):
                    fx.u.reg_write(arm.UC_ARM_REG_R0, row)
                    for reg, value in regs.items():
                        fx.u.reg_write(getattr(arm, 'UC_ARM_REG_' + reg), value)
                    fx.u.emu_start(address | 1, end, count=4000)
                    if regs:
                        got = (fx.u.reg_read(arm.UC_ARM_REG_R0),)
                        stock = (struct.unpack('<I', self.stock_read(cw.MOVIE_MENU_TABLES[0] + 8 * row + 4, 4))[0],)
                        ours = (cw.FRAME_ICONS[row],) if row < 3 else ()
                    else:
                        pointer = fx.u.reg_read(arm.UC_ARM_REG_R2)
                        got = struct.unpack('<2H', fx.u.mem_read(pointer, 4))
                        stock = struct.unpack('<2H', self.stock_read(cw.HUD_PAIRS + 4 * row, 4))
                        ours = stock
                    want = tuple(base + cw.MOVIE_ICONS.index(i) for i in ours) if base and row < 3 else stock
                    self.assertEqual(got, want, (name, on, preset, row))

    def stock_read(self, address, size):
        return self.plan.image.read(address, size)

    def test_the_list_opens_on_the_chosen_row(self):
        from unicorn import UC_HOOK_CODE
        fx = self.boot({})
        ids = [int(i, 16) for i in self.rows['ids']]
        focused, page = [], 0x50040000
        fx.map(page, 0x1000)

        def stub(address, action):
            fx.u.hook_add(UC_HOOK_CODE, lambda *_: fx.ret(action() or 0), begin=address, end=address)
        stub(0x10460B34, lambda: 0)
        stub(0x1045D54C, lambda: None)
        stub(0x1045F7C8, lambda: focused.append(fx.u.reg_read(arm.UC_ARM_REG_R1)))
        for on, preset, offset in ((1, 0, 3), (0, self.cw.FULL_PRESET, 0), (0, 0, None)):
            fx.u.mem_write(self.og['hq_flag'], struct.pack('<I', on))
            fx.set(self.og['state_offset'] + self.og['preset_offset'], preset)
            for row in range(5):
                focused.clear()
                fx.u.mem_write(page + 22, struct.pack('<2H', row, 0))
                fx.call(int(self.rows['og_focus'], 16), (page,))
                self.assertEqual(focused, [ids[row + offset]] if offset is not None and row < 3 else [])

    def test_needs_open_gate(self):
        from z30_extensions.build import build
        with self.assertRaisesRegex(ValueError, 'add open-gate'):
            build(b'', ['oversampled-1080p'], card=True, tail_base=self.TAIL, menu_tab=True)


del OversampledCopy         # imported to inherit from; its own module runs it

if __name__ == '__main__':
    unittest.main()
