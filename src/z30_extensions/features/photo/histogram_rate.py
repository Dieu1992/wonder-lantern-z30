# SPDX-License-Identifier: LicenseRef-Wonder-Lantern-Community
# Copyright (c) 2026 Wonder Lantern Z30 contributors
# https://github.com/WonderLantern/wonder-lantern-z30
# See licenses/Wonder-Lantern.txt and THIRD_PARTY_NOTICES.md.
"""Live-view histogram: fetch new figures at most every FETCH_MS.

Every GUI refresh takes a snapshot (0x10367260). With the histogram on screen the snapshot asks
the imaging side for new bins (0x1037249E -> 0x1046642A) and waits for them in the GUI task: about
75 ms of a 200 ms refresh (docs/level-type-a-research.md, v106c). Touches are dispatched by that
same task, so they wait too. The bins (0xC201768C) and their peak (0xC2016890) stay valid between
fetches; a refresh that comes sooner than FETCH_MS after the last good fetch draws those again.

The hook sits after every stock test for "histogram on screen", so the page, the shooting mode and
the settings still decide at once whether it is drawn. A failed fetch is not remembered. Card files
only: the time of the last fetch is a word beside the code, which a flashed image cannot write.
"""

from ...assembly import assemble, constant as c, invoke as n, jump

MS_CLOCK = 0xC18EB098
FETCH_SITE, FETCH_WINDOW = 0x103724C2, 10
# movs r0,#1; strb r0,[r4,#0x10]; ldr r0,=BINS_SOURCE; bl 0x1046642A
FETCH_EXPECTED = bytes.fromhex('012020747c48f3f0afff')
FETCH_DONE, FETCH_SKIP = 0x103724CC, 0x1037250E  # cbz r0, failed / the function's epilogue
FETCH, FETCH_BUFFER = 0x1046642A, 0xC2018EF0
SHOWN = 0x10  # [0xC201685C + 0x10]: 1 = bins valid
FETCH_MS = 400


def add(plan):
    if not getattr(plan, 'card', False):
        raise ValueError('The histogram rate needs writable memory beside the code: card files only')
    if plan.image.read(FETCH_SITE, FETCH_WINDOW) != FETCH_EXPECTED:
        raise ValueError('Unexpected stock bytes at the histogram fetch')
    last = plan.alloc(bytes(4))  # ms of the last good fetch
    stub = plan.alloc(bytes(96))
    # r4 = 0xC201685C and r5 = 0 belong to the stock function; r0-r3 and r6 are free here.
    plan.put(
        stub,
        assemble(
            f"""
        ldrb r6, [r4, #{SHOWN}]; movs r0, #1; strb r0, [r4, #{SHOWN}];
        cmp r6, #1; bne fetch;
        {c('r0', MS_CLOCK)} ldr r0, [r0]; {c('r1', last)} ldr r1, [r1]; subs r0, r0, r1;
        cmp.w r0, #{FETCH_MS}; bhs fetch;
        ldr.w pc, ={FETCH_SKIP | 1};
        fetch: {c('r0', FETCH_BUFFER)} {n(FETCH)} cbz r0, done;
        {c('r1', MS_CLOCK)} ldr r1, [r1]; {c('r2', last)} str r1, [r2];
        done: ldr.w pc, ={FETCH_DONE | 1};
    """,
            stub,
            96,
        ),
    )
    plan.edit(
        FETCH_SITE,
        jump(FETCH_SITE, stub, FETCH_WINDOW),
        f'Histogram: new figures at most every {FETCH_MS} ms',
        FETCH_EXPECTED,
    )
    plan.features['histogram_rate'] = dict(
        site=hex(FETCH_SITE), stub=hex(stub), last=hex(last), fetch_ms=FETCH_MS, camera_verified=False
    )
    return stub
