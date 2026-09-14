# -*- coding: utf-8 -*-
"""前台后端: 原版方案, 真实鼠标点击, 需要模拟器窗口保持前台。
仅当 BACKEND='foreground' 时使用。"""
import random
import time
from typing import Optional, Tuple

import pyautogui
import win32gui

from backend_base import Match, match_template

pyautogui.FAILSAFE = True  # 鼠标甩到屏幕左上角可急停


class ForegroundBackend:
    def __init__(self, window_title: str, confidence: float = 0.75,
                 move_duration: Tuple[float, float] = (0.1, 0.2),
                 double_click_prob: float = 0.1):
        self.window_title = window_title
        self.confidence = confidence
        self.move_duration = move_duration
        self.double_click_prob = double_click_prob
        self.window_rect: Optional[Tuple[int, int, int, int]] = None

    def _find_window(self):
        return win32gui.FindWindow(None, self.window_title)

    def get_window_rect(self) -> Optional[Tuple[int, int, int, int]]:
        hwnd = self._find_window()
        if not hwnd:
            return None
        return win32gui.GetWindowRect(hwnd)

    def connect(self) -> bool:
        self.window_rect = self.get_window_rect()
        if not self.window_rect:
            print(f'未找到窗口: {self.window_title}')
            return False
        return True

    def prepare(self):
        """把目标窗口带到前台(每个循环都会调用, 与原版行为一致)"""
        hwnd = self._find_window()
        if hwnd:
            win32gui.ShowWindow(hwnd, 9)  # 还原窗口
            try:
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                pass  # 偶尔被系统拒绝置顶, 不致命
            time.sleep(random.uniform(0.3, 0.8))

    def screenshot(self):
        if not self.window_rect:
            self.window_rect = self.get_window_rect()
            if not self.window_rect:
                return None
        left, top, right, bottom = self.window_rect
        return pyautogui.screenshot(region=(left, top, right - left, bottom - top))

    def find(self, template_path: str) -> Optional[Match]:
        self.window_rect = self.get_window_rect()  # 每轮刷新窗口位置(窗口可能被移动)
        if not self.window_rect:
            return None
        img = self.screenshot()
        if img is None:
            return None
        try:
            return match_template(img, template_path, self.confidence)
        except Exception as e:
            print(f'处理图片 {template_path} 时出错: {e}')
            return None

    def tap(self, x: int, y: int):
        """类真人点击(真实鼠标): 平滑移动 + 随机按下时长 + 偶发双击。
        注意: x, y 是窗口截图坐标系, 需要加回窗口偏移。"""
        if not self.window_rect:
            self.window_rect = self.get_window_rect()
            if not self.window_rect:
                return
        left, top, _, _ = self.window_rect
        move_time = random.uniform(*self.move_duration)
        pyautogui.moveTo(left + x, top + y, duration=move_time,
                         tween=pyautogui.easeInOutQuad)
        time.sleep(random.uniform(0.05, 0.1))
        if random.random() < self.double_click_prob:
            pyautogui.doubleClick()
        else:
            pyautogui.mouseDown()
            time.sleep(random.uniform(0.05, 0.15))
            pyautogui.mouseUp()

    def close(self):
        pass
