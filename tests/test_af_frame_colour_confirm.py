# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Wonder Lantern Z30 contributors
# https://github.com/WonderLantern/wonder-lantern-z30
"""AF frame colour (features/photo/af_frame_colour*.py): the stock style function 0x1039C930 run in a patched image,
from the focus result to the colour it hands on. Software only, no camera."""

import struct
import unittest
from pathlib import Path

try:
    from unicorn import arm_const as arm
except ImportError:
    arm = None

SOURCE = Path(__file__).resolve().parents[1] / 'Z_30_0120.bin'

STYLE, STYLE_END, FRAME = 0x1039C930, 0x1039D516, 0xC181A27C
CLOCK, OUT, STACK, RETURN, STATE = 0xC18EB098, 0x50000000, 0x50010000, 0x50020000, 0x50030000
AF_S, AF_C, AF_A = 1, 2, 3
PLAIN, SUBJECT, SCREEN1, TRACKING = 7, 8, 9, 10
NO_RESULT, NOT_FOCUSED, FOCUSED = 0, 1, 2
GREEN, WHITE, RED = 2, 3, 4


@unittest.skipUnless(arm and SOURCE.exists(), 'needs Unicorn, Keystone and the stock firmware')
class FrameColour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from z30_extensions.build import build
        from z30_extensions.container import extract_eg

        cls.image, report = build(extract_eg(SOURCE.read_bytes()), 'af-frame-colour')
        control = report['features']['af_frame_colour_control']
        cls.functions = {k: int(v, 16) & ~1 for k, v in control['functions'].items()}

    def camera(self, on=True):
        import unicorn

        u = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
        u.mem_map(0x10000000, 0x2800000)
        u.mem_write(0x10020000, bytes(self.image))
        for at in (FRAME, CLOCK):
            u.mem_map(at & ~0xFFFF, 0x20000)
        u.mem_map(OUT, 0x40000)
        self.now, self.u = 1000, u

        def answer(value):
            def hook(*_):
                for i in (1, 2, 3, 12):  # what a call may change
                    u.reg_write(getattr(arm, f'UC_ARM_REG_R{i}'), 0xDEAD0000 + i)
                u.reg_write(arm.UC_ARM_REG_R0, value)
                u.reg_write(arm.UC_ARM_REG_PC, u.reg_read(arm.UC_ARM_REG_LR))

            return hook

        for name, value in (('afcol_choice', 0 if on else 1), ('afcol_get', STATE)):
            at = self.functions[name]
            u.hook_add(unicorn.UC_HOOK_CODE, answer(value), begin=at, end=at)

    def draw(self, result, frame=SUBJECT, mode=AF_C, working=1, after=11, special=0):
        """The colour of the frame, AFTER ms after the last drawing."""
        u = self.u
        self.now += after
        block = bytearray(0x70)
        block[1:7] = bytes([mode, frame, result, 0, 2, special])  # +5: AF-A works like AF-C
        block[9] = u.mem_read(FRAME + 9, 1)[0]
        struct.pack_into('<I', block, 0x44, working)
        u.mem_write(FRAME, bytes(block))
        u.mem_write(CLOCK, struct.pack('<I', self.now))
        u.reg_write(arm.UC_ARM_REG_R0, OUT)
        u.reg_write(arm.UC_ARM_REG_SP, STACK)
        u.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        u.emu_start(STYLE | 1, STYLE_END, count=2000)
        self.assertEqual(u.reg_read(arm.UC_ARM_REG_PC), STYLE_END)
        self.assertEqual((u.reg_read(arm.UC_ARM_REG_SP), u.reg_read(arm.UC_ARM_REG_LR)), (STACK, RETURN | 1))
        colour = u.mem_read(OUT + 10, 1)[0]
        self.assertEqual(u.reg_read(arm.UC_ARM_REG_R0), colour)
        return colour

    def each(self):
        for mode in (AF_C, AF_A):
            for frame in (SUBJECT, SCREEN1, TRACKING):
                self.camera()
                yield mode, frame

    def test_no_green_before_the_camera_has_focused(self):
        for mode, frame in self.each():
            self.assertEqual(self.draw(NO_RESULT, frame, mode, working=0), WHITE)
            self.assertEqual(self.draw(NO_RESULT, frame, mode, special=2), WHITE)
            self.assertEqual([self.draw(NO_RESULT, frame, mode) for _ in range(40)], [WHITE] * 40)

    def test_no_green_between_two_results_that_were_not_in_focus(self):
        for mode, frame in self.each():
            self.draw(FOCUSED, frame, mode)
            for _ in range(5):
                self.assertEqual(self.draw(NOT_FOCUSED, frame, mode), RED)
                self.assertEqual(self.draw(NO_RESULT, frame, mode), WHITE)

    def test_green_stays_steady_while_the_camera_keeps_focus(self):
        for mode, frame in self.each():
            for _ in range(20):
                self.assertEqual(self.draw(FOCUSED, frame, mode), GREEN)
                self.assertEqual([self.draw(NO_RESULT, frame, mode) for _ in range(3)], [GREEN] * 3)

    def test_green_ends_when_no_result_follows(self):
        for mode, frame in self.each():
            self.assertEqual(self.draw(FOCUSED, frame, mode), GREEN)
            self.assertEqual(self.draw(NO_RESULT, frame, mode, after=240), GREEN)
            self.assertEqual(self.draw(NO_RESULT, frame, mode, after=20), WHITE)

    def test_a_new_half_press_starts_white(self):
        for mode, frame in self.each():
            self.draw(FOCUSED, frame, mode)
            self.assertEqual(self.draw(NO_RESULT, frame, mode, working=0), WHITE)
            self.assertEqual(self.draw(NO_RESULT, frame, mode), WHITE)

    def test_single_af_and_the_plain_areas(self):
        self.camera()
        self.assertEqual([self.draw(r, SUBJECT, AF_S) for r in (NO_RESULT, NOT_FOCUSED, FOCUSED)], [WHITE, RED, GREEN])
        self.camera()
        self.assertNotIn(self.draw(NO_RESULT, PLAIN), (GREEN, RED))
        self.assertEqual([self.draw(r, PLAIN) for r in (FOCUSED, NO_RESULT)], [GREEN, GREEN])

    def test_switched_off_is_stock(self):
        self.camera(on=False)
        stock = self.image
        for state, result in ((7, NO_RESULT), (8, FOCUSED), (9, NOT_FOCUSED)):
            for frame in (PLAIN, SUBJECT, SCREEN1, TRACKING):
                at = 0x107277B0 - 0x10020000 + (state * 11 + frame) * 2
                self.assertEqual(self.draw(result, frame), stock[at])


if __name__ == '__main__':
    unittest.main()
