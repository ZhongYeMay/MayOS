#!/usr/bin/env python3
"""Run the installer painter entirely in memory; never open a real device."""
import argparse
import ctypes as ct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
U32 = ct.c_uint32
P = ct.POINTER(U32)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library', type=Path, default=ROOT/'build/linux/installer-ui.so')
    parser.add_argument('--screens', type=Path)
    parser.add_argument("--hardware", action="store_true")
    args = parser.parse_args()
    if args.screens:
        args.screens.mkdir(parents=True, exist_ok=True)
    lib = ct.CDLL(str(args.library.resolve()))
    lib.mayos_render.argtypes = [P, ct.POINTER(ct.c_char_p)]
    lib.mayos_hotspots.argtypes = []
    lib.mayos_hotspots.restype = ct.c_char_p
    lib.mayos_present.argtypes = [P, ct.c_int, ct.c_int, ct.c_int]
    logical = (U32 * (1280*720))()
    frame = (U32 * (1920*1080))()
    assert lib.mayos_present(frame, 1920, 1080, 1920*4) == -1
    assert lib.mayos_render(logical, None) == -1
    state = [''] * 41
    state[3:13] = ['09:41', 'VIRTUAL DISK  ·  32.0 GiB', '/dev/vda', '12CD34AB',
                   '4096', '25533', '29629', '4096', '64', '正在写入系统槽 A']
    state[13:20] = ['*'*12, '*'*12, '0', '', '1', '1', '1 / 1']
    state[20:24] = [state[4], state[5], state[6], '']
    state[24:28] = ['Example Storage 1234  ·  512.0 GiB', '/dev/nvme0n1', 'BA012345', '已有分区']
    state[28:32] = ['MayOS USB  ·  8.0 GiB', '/dev/sda', 'ABCDEF01', '安装介质']
    state[36:41] = ['0.5.4', '检查目标磁盘', '1920 × 1080', '0', '0']

    def paint(page, focus='', screenshot=None):
        state[:2] = [page, focus]
        params = (ct.c_char_p * 41)(*(s.encode('utf8') for s in state))
        assert lib.mayos_render(logical, params) == 0
        actions = {}
        for row in lib.mayos_hotspots().decode('ascii').splitlines():
            name, *vals = row.split('\t')
            x, y, w, h = map(int, vals)
            assert 0 <= x < x+w <= 1280 and 0 <= y < y+h <= 720, row
            assert name not in actions
            for a, b, c, d in actions.values():
                assert x+w <= a or a+c <= x or y+h <= b or b+d <= y, row
            actions[name] = (x, y, w, h)
        if args.screens and screenshot:
            from PIL import Image
            assert lib.mayos_present(frame, 1920, 1080, 1920*4) == 0
            img = Image.frombytes('RGB', (1920,1080), bytes(frame), 'raw', 'BGRX')
            img.save(args.screens / (screenshot + '.png'))
        return set(actions)

    expected = {'next', 'text', 'quit'} if args.hardware else {'next', 'upgrade', 'text', 'quit', 'recoveryhelp'}
    assert paint('welcome', 'next', '01-welcome') == expected
    if not args.hardware: assert paint('recoveryhelp', 'back', '01-recovery') == {'back'}
    assert paint('preferences', 'next', '02-preferences') == {'next','back'}
    for index, page in ((17,'media'), (18,'check')):
        state[index] = '0'
        assert not paint(page)
        state[index] = '1'
        assert paint(page, 'next', '03-media' if index == 17 else '05-check') == {'next','back'}
    assert paint('disks', 'drive0', '04-disks') == {'drive0','next','refresh','back'}
    state[19] = '2 / 3'
    assert {'prevpage','nextpage'} <= paint('disks')
    state[19] = '1 / 1'
    assert paint('partition','home','06-partition') == {'home','reset','maxhome','next','back'}
    state[10] = '29630'
    state[2] = '请在允许的范围内输入 /home 容量。'
    state[40] = '1'
    assert 'next' not in paint('partition', 'home', '06-limit')
    state[2], state[10], state[40] = '', '4096', '0'
    assert paint('account','verify','07-account') == {'password','verify','back','next'}
    masked = bytes(logical)
    state[13] = 'X'*12
    paint('account','verify')
    assert masked == bytes(logical)
    assert paint('summary','next','08-summary') == {'next','back'}
    state[40] = '1'
    assert paint('permission','consent','09-permission') == {'phrase','consent','choose','back'}
    state[40], state[15], state[16] = '0', '1', 'INSTALL vda'
    assert 'next' in paint('permission','next','09-confirmed')
    assert not paint('writing','','10-writing')
    assert paint('done','restart','11-done') == {'restart','poweroff'}
    state[2] = '无法确认整盘为空。请检查磁盘内容和连接。'
    assert paint('error') == {'quit'}
    state[39] = '1'
    assert paint('error','choose','12-error') == {'quit','choose'}
    state[2] = ''
    assert paint('quit','back','13-quit') == {'back','poweroff'}
    assert lib.mayos_present(None, 1920, 1080, 1920*4) == -1
    assert lib.mayos_present(frame, 1920, 1080, 1) == -1
    assert lib.mayos_present(frame, 1280, 720, 1280*4) == 0
    assert bytes(frame)[:ct.sizeof(logical)] == bytes(logical)
    # Guard pixels after each row and at end of a smaller, non-16:9 target.
    pad = U32(0x93715a4c).value
    dest = (U32 * (832*600+1))()
    for y in range(601):
        dest[y*832+800 if y<600 else y*832] = pad
    assert lib.mayos_present(dest, 800, 600, 832*4) == 0
    assert all(dest[y*832+800] == pad for y in range(600))
    assert dest[-1] == pad
    print('PASS installer: all routes, action gates, masking, pitch, scaling and bounds')


if __name__ == '__main__':
    main()
