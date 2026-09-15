# -*- coding: utf-8 -*-
"""两个后端共用的模板匹配工具(基于 OpenCV)"""
from typing import NamedTuple, Optional

import cv2
import numpy as np


class Match(NamedTuple):
    """一次命中结果: 坐标为截图坐标系下的左上角 + 模板宽高 + 置信度"""
    x: int
    y: int
    w: int
    h: int
    score: float


def load_template(template_path: str) -> np.ndarray:
    """用 imdecode 读取图片, 避免中文路径导致 cv2.imread 失败"""
    data = np.fromfile(template_path, dtype=np.uint8)
    tmpl = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if tmpl is None:
        raise ValueError(f'模板图片无法读取: {template_path}')
    return tmpl


def match_template(screenshot, template_path: str, confidence: float = 0.75) -> Optional[Match]:
    """在 PIL Image(RGB) 截图中查找模板, 命中返回 Match, 否则返回 None。
    灰度匹配: 比彩色快约3倍, 对 UI 元素精度无影响。"""
    matches = match_template_all(screenshot, template_path, confidence, max_results=1)
    return matches[0] if matches else None


def match_template_all(screenshot, template_path: str, confidence: float = 0.75,
                       max_results: int = 20) -> list:
    """查找截图中所有不低于阈值的模板出现位置(含同一界面多处出现)。
    按置信度从高到低返回, 已做去重(相邻重叠的响应视为同一处)。"""
    tmpl = load_template(template_path)
    tmpl_gray = cv2.cvtColor(tmpl, cv2.COLOR_BGR2GRAY)
    screen_gray = cv2.cvtColor(np.asarray(screenshot), cv2.COLOR_RGB2GRAY)
    if screen_gray.shape[0] < tmpl_gray.shape[0] or screen_gray.shape[1] < tmpl_gray.shape[1]:
        return []
    result = cv2.matchTemplate(screen_gray, tmpl_gray, cv2.TM_CCOEFF_NORMED)
    ys, xs = np.where(result >= confidence)
    h, w = tmpl_gray.shape[:2]
    candidates = sorted(zip(xs, ys, result[ys, xs]), key=lambda t: -t[2])
    picked = []
    for cx, cy, score in candidates:
        # 去重: 与已选中位置中心距离过近视为同一处
        if all(abs(cx - px) > w * 0.5 or abs(cy - py) > h * 0.5 for px, py, _ in picked):
            picked.append((cx, cy, score))
        if len(picked) >= max_results:
            break
    return [Match(int(px), int(py), w, h, round(float(sc), 4)) for px, py, sc in picked]
