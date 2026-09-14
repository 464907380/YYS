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
    tmpl = load_template(template_path)
    tmpl_gray = cv2.cvtColor(tmpl, cv2.COLOR_BGR2GRAY)
    screen_gray = cv2.cvtColor(np.asarray(screenshot), cv2.COLOR_RGB2GRAY)
    # 模板比屏幕还大必然匹配不上(常见于旧尺寸模板喂给 adb 模式)
    if screen_gray.shape[0] < tmpl_gray.shape[0] or screen_gray.shape[1] < tmpl_gray.shape[1]:
        return None
    result = cv2.matchTemplate(screen_gray, tmpl_gray, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(result)
    if max_val >= confidence:
        h, w = tmpl_gray.shape[:2]
        return Match(max_loc[0], max_loc[1], w, h, round(float(max_val), 4))
    return None
