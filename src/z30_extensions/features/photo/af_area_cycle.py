# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Wonder Lantern Z30 contributors
# https://github.com/WonderLantern/wonder-lantern-z30
"""Experimental: cycle AF-area mode with Fn1 / Fn2 in photo live view (docs/af-area-cycle.md).

The Zf (C 2.00) and the Z6III have this Fn function; the Z30 has only "Focus mode/AF-area mode"
(hold and turn a dial). fn_zebra.py adds the row to the stock f2 lists, as for Starlight view, and
calls fn_area_next on a press. The next mode is one

- the stock list offers in the current focus mode (AF-S has no dynamic area, the others no pinpoint),
- and that is ticked in the stock custom setting a7 "Limit AF-area mode selection". Single-point has
  no tick there and is always in the round.

The mode is stored by the stock setter the i menu uses. Nothing happens in MF, while the release
button is half pressed or while recording.
"""

import struct

from ...assembly import constant as c, invoke as n
from ..liveview.starlight import REC, SW0
from ..menu.slots import BLOCKS

GET = 0x10465984
FOCUS, AREA, SUB_L, SUB_AUTO = 0x56C, 0x56D, 0x58B, 0x58C  # photo keys; focus 1 AF-S, 2 AF-C, 3 AF-A
SETTER = 0x1042B30E  # (area * 100 + sub mode): the i menu calls it
SETTER_STOCK = bytes.fromhex('70b56421b0fbf1f401fb14052146 40f26d50')
# What the stock i menu offers, (value, index) x 9, by focus mode.
LISTS = {1: 0x112FB358, 2: 0x112FB3C8, 3: 0x112FB438}
LIST_LENGTH = 9
FLAGS, FLAGS_STOCK = 0x10430A34, bytes.fromhex('41f20810 10b5')  # reads the ticks of a7, first 0x1108

LABEL, ICON_FILE = b'AF cycle (next area)\0', 'fn_icon_af_cycle.png'
PSEUDO, TEXT = 0x63, 0xFFFD  # code and text the f2 overview sees for the button
STATE_OFFSET = 432  # word in the fnkey page's state: the button, 0 none
TEXT_SLOT = BLOCKS['shield'][0]  # free without subject-shield (build.py)

# (value, key of its a7 tick; 0: always in the round), in the stock order.
MODES = (
    (0, 0x1108),  # Pinpoint
    (100, 0),  # Single-point
    (200, 0x1109),  # Dynamic-area
    (300, 0x110A),  # Wide-area (S)
    (400, 0x110B),  # Wide-area (L)
    (401, 0x11B2),  # Wide-area (L-people)
    (402, 0x11B3),  # Wide-area (L-animals)
    (600, 0x110C),  # Auto-area
    (601, 0x11B4),  # Auto-area (people)
    (602, 0x11B5),  # Auto-area (animals)
)
ENTRY = struct.Struct('<HHI')  # value, tick key, focus modes (bit = focus - 1)
NEXT_BYTES = 256


def check_stock(im):
    if im.read(SETTER, len(SETTER_STOCK)) != SETTER_STOCK or im.read(FLAGS, len(FLAGS_STOCK)) != FLAGS_STOCK:
        raise ValueError('Unexpected stock AF-area setter or a7 reader')


def offered(im):
    """{focus mode: the values of its stock list}."""
    lists = {}
    for focus, address in LISTS.items():
        rows = [im.words(address + 8 * i, 2) for i in range(LIST_LENGTH)]
        if [index for _, index in rows] != list(range(LIST_LENGTH)):
            raise ValueError('Unexpected stock AF-area list')
        lists[focus] = {value for value, _ in rows}
    if set().union(*lists.values()) != {value for value, _ in MODES}:
        raise ValueError('Unexpected stock AF-area modes')
    return lists


def table(plan):
    """The round, one ENTRY per mode."""
    lists = offered(plan.image)
    data = b''
    for value, tick in MODES:
        focus = sum(1 << (key - 1) for key, values in lists.items() if value in values)
        data += ENTRY.pack(value, tick, focus)
    return plan.alloc(data)


def next_asm(plan, entries):
    """fn_area_next(): r4 the place in the table, r5 its entry, r6 the focus bit, r7 the value now,
    r8 tries left, r9 the table."""
    check_stock(plan.image)
    count = len(MODES)
    return f"""push {{r4-r9,lr}};sub sp,#4;
        {c('r0', SW0)}ldr r0,[r0];tst r0,#0xc0000000;bne done;{c('r0', REC)}ldrb r0,[r0];cmp r0,#0;bne done;
        {c('r0', FOCUS)}{n(GET)}uxtb r0,r0;subs r0,#1;cmp r0,#2;bhi done;movs r6,#1;lsls r6,r0;
        {c('r0', AREA)}{n(GET)}uxtb r7,r0;movs r0,#0;
        cmp r7,#4;beq sub_l;cmp r7,#6;bne have;{c('r0', SUB_AUTO)}b sub;sub_l:{c('r0', SUB_L)}
        sub:{n(GET)}uxtb r0,r0;
        have:movs r1,#100;mla r7,r7,r1,r0;
        {c('r9', entries)}movs r4,#0;mov r5,r9;
        find:ldrh r0,[r5];cmp r0,r7;beq found;adds r5,#{ENTRY.size};adds r4,#1;cmp r4,#{count};blo find;
        found:movs r8,#{count};
        step:adds r4,#1;cmp r4,#{count};it hs;movhs r4,#0;add.w r5,r9,r4,lsl #3;
        ldr r0,[r5,#4];tst r0,r6;beq skip;
        ldrh r0,[r5,#2];cmp r0,#0;beq take;{n(GET)}uxtb r0,r0;cmp r0,#1;beq take;
        skip:subs r8,#1;bne step;b done;
        take:ldrh r0,[r5];cmp r0,r7;beq done;{n(SETTER)}
        done:add sp,#4;pop {{r4-r9,pc}};"""


def report(plan, button_rows, entry, entries):
    plan.features['af_area_cycle'] = dict(
        rows=button_rows,
        entry=hex(entry | 1),
        table=hex(entries),
        text_slot=TEXT_SLOT,
        modes=[value for value, _ in MODES],
        ticks='custom setting a7',
        camera_verified=False,
    )
