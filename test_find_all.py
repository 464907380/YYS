# -*- coding: utf-8 -*-
"""match_template_all 多目标找图测试: 合成截图放3个目标副本, 验证全找+去重+随机选取"""
import random
import numpy as np
from PIL import Image
from backend_base import match_template, match_template_all

random.seed(42)

# 合成 500x400 截图与 40x30 目标块
screen = np.full((400, 500, 3), 200, dtype=np.uint8)
patch = np.random.randint(0, 255, (30, 40, 3), dtype=np.uint8)
for (x, y) in [(30, 50), (250, 120), (420, 330)]:      # 三个不同位置放同一目标
    screen[y:y + 30, x:x + 40] = patch
img = Image.fromarray(screen)

Image.fromarray(patch).save('_test_patch.png')
all_m = match_template_all(img, '_test_patch.png', 0.8)
one_m = match_template(img, '_test_patch.png', 0.8)

print('找到数量:', len(all_m))
for m in all_m:
    print(f'  位置=({m.x},{m.y}) 置信度={m.score}')

assert len(all_m) == 3, f'应找到3处, 实际{len(all_m)}'
locs = {(m.x, m.y) for m in all_m}
assert locs == {(30, 50), (250, 120), (420, 330)}, f'位置不对: {locs}'
assert one_m is not None and one_m.score >= 0.8, '单目标接口应返回最佳一处'
assert all(abs(m.x - one_m.x) > 20 or abs(m.y - one_m.y) > 20
           for m in all_m if (m.x, m.y) != (one_m.x, one_m.y)) or len(all_m) == 1

# 随机选取分布: 选500次, 三个位置都应被选中过
counts = {loc: 0 for loc in locs}
for _ in range(500):
    m = random.choice(all_m)
    counts[(m.x, m.y)] += 1
print('随机选取分布:', counts)
assert all(c > 0 for c in counts.values()), '随机选取应覆盖所有目标'

# 无目标场景: 纯色截图应返回空
blank = Image.fromarray(np.full((400, 500, 3), 200, dtype=np.uint8))
assert match_template_all(blank, '_test_patch.png', 0.8) == []
assert match_template(blank, '_test_patch.png', 0.8) is None

import os
os.remove('_test_patch.png')
print('全部断言通过 ✓')
