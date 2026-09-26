# -*- coding: utf-8 -*-
"""ADB 后台后端: 截图/点击都通过 MuMu 自带 adb 完成。
窗口可以最小化, 不占用真实鼠标。adb 命令输出走安卓系统输入管道,
触屏事件与真人一致度高。"""
import io
import os
import random
import subprocess
import time
from typing import List, Optional

import numpy as np
from PIL import Image

from backend_base import Match, match_template, match_template_all

CREATE_NO_WINDOW = 0x08000000  # 防止每次调用 adb 都弹出黑色控制台窗口


def list_devices(adb_path: str) -> List[str]:
    """列出当前 adb 设备(调试用)"""
    proc = subprocess.run([adb_path, 'devices', '-l'], capture_output=True,
                          creationflags=CREATE_NO_WINDOW)
    return proc.stdout.decode('utf-8', 'replace').strip().splitlines()


class AdbBackend:
    def __init__(self, adb_path: str, serial: str = '127.0.0.1:16384',
                 confidence: float = 0.75, double_click_prob: float = 0.1):
        self.adb_path = adb_path
        self.serial = serial
        self.confidence = confidence
        self.double_click_prob = double_click_prob
        self.display_id = None

    # ---------------- adb 基础 ----------------
    def _run(self, args, timeout: float = 20, binary: bool = False,
             use_serial: bool = True) -> object:
        cmd = [self.adb_path]
        if use_serial:
            cmd += ['-s', self.serial]
        cmd += list(args)
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout,
                              creationflags=CREATE_NO_WINDOW)
        if proc.returncode != 0:
            err = proc.stderr.decode('utf-8', 'replace').strip()
            raise RuntimeError(f'adb 命令失败: {" ".join(args)} -> {err}')
        return proc.stdout if binary else proc.stdout.decode('utf-8', 'replace').strip()

    # ---------------- Backend 接口 ----------------
    def connect(self) -> bool:
        if not os.path.exists(self.adb_path):
            raise FileNotFoundError(f'找不到 adb.exe: {self.adb_path}')
        out = self._run(['connect', self.serial], use_serial=False)
        print(f'adb: {out}')
        try:
            state = self._run(['get-state'])
        except RuntimeError as e:
            raise RuntimeError(f'adb 设备不可用({self.serial}), 请确认模拟器已启动。详情: {e}')
        if state != 'device':
            raise RuntimeError(f'adb 设备状态异常: {state}')
        self.display_id = self._get_primary_display_id()
        print(f'adb 设备就绪: {self.serial}')
        return True

    def _get_primary_display_id(self) -> Optional[str]:
        """获取 SurfaceFlinger 主屏 ID, 避免 screencap 把多屏警告写入图像流。"""
        try:
            output = self._run(['shell', 'dumpsys', 'SurfaceFlinger', '--display-id'])
        except (RuntimeError, subprocess.TimeoutExpired):
            return None
        first_id = None
        for line in output.splitlines():
            fields = line.split()
            if len(fields) >= 3 and fields[0] == 'Display' and fields[1].isdigit():
                first_id = first_id or fields[1]
                if 'HWC display 0' in line:
                    return fields[1]
        return first_id

    def prepare(self):
        pass  # 后台模式无需把窗口带到前台

    def screenshot(self) -> Image.Image:
        """raw 裸帧截图(跳过设备端PNG编码, 快约3倍); 解析失败自动兜底 PNG"""
        last_error = None
        for attempt in range(3):
            try:
                raw_args = ['exec-out', 'screencap']
                png_args = ['exec-out', 'screencap', '-p']
                if self.display_id:
                    raw_args += ['-d', self.display_id]
                    png_args += ['-d', self.display_id]
                data = self._run(raw_args, binary=True)
                img = self._parse_raw_frame(data)
                if img is not None:
                    return img
                data = self._run(png_args, binary=True)
                with Image.open(io.BytesIO(data)) as img:
                    img.load()
                    return img.convert('RGB')
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep(0.2)
        raise RuntimeError(f'ADB截图连续3次失败: {last_error}') from last_error

    @staticmethod
    def _parse_raw_frame(data: bytes) -> Optional[Image.Image]:
        """解析 screencap 裸帧: 16字节头(w,h,fmt,colorspace) + RGBA像素"""
        try:
            if len(data) < 16:
                return None
            w = int.from_bytes(data[0:4], 'little')
            h = int.from_bytes(data[4:8], 'little')
            fmt = int.from_bytes(data[8:12], 'little')
            if fmt != 1 or w <= 0 or h <= 0 or w > 8192 or h > 8192:  # fmt=1 即 RGBA_8888
                return None
            need = 16 + w * h * 4
            if len(data) < need:
                return None
            px = np.frombuffer(data[16:need], dtype=np.uint8).reshape(h, w, 4)
            return Image.fromarray(px, 'RGBA').convert('RGB')
        except Exception:
            return None

    def find(self, template_path: str) -> Optional[Match]:
        return match_template(self.screenshot(), template_path, self.confidence)

    def find_all(self, template_path: str, max_results: int = 20) -> List[Match]:
        """查找画面上该模板的所有出现位置(随机点击多目标时用)"""
        return match_template_all(self.screenshot(), template_path,
                                  self.confidence, max_results=max_results)

    def tap(self, x: int, y: int):
        """类真人点击: 反应延迟 + 按压时长 + 偶发手抖双击(位置微移)"""
        time.sleep(random.uniform(0.05, 0.2))          # 看到到手按下去的反应时间
        self._input_press(x, y)
        if random.random() < self.double_click_prob:   # 偶发手抖点了两下
            time.sleep(random.uniform(0.08, 0.2))
            self._input_press(x + random.randint(-4, 4), y + random.randint(-4, 4))

    def _input_press(self, x: int, y: int):
        """同点 swipe 模拟真人按下-抬起(60~150ms 按压), 比 input tap 的瞬时事件更真实"""
        d = random.randint(60, 150)
        self._run(['shell', 'input', 'swipe', str(int(x)), str(int(y)),
                   str(int(x)), str(int(y)), str(d)])

    def close(self):
        pass  # 保留 adb 连接, 方便下次秒连
