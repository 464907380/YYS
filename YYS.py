# -*- coding: utf-8 -*-
"""阴阳师类真人点击器 —— 支持两种后端:
  adb        后台模式(默认): 通过 MuMu 自带 adb 截图+点击, 窗口可最小化, 不占用鼠标
  foreground 前台模式: 原版方案, 真实鼠标点击, 需要模拟器窗口保持前台

用法:
  python YYS.py                        按下面配置区运行
  python YYS.py --dry-run              只截图识别不点击(验证模板用)
  python YYS.py --backend foreground   切回前台真实鼠标模式
  python YYS.py --loop 50              指定总循环次数
  python YYS.py --minutes 60           运行 60 分钟后自动停止
  python YYS.py --list-devices         查看当前 adb 设备
"""
import argparse
import os
import random
import signal
import threading
import time
from typing import List

from backend_adb import AdbBackend, list_devices
from backend_base import Match
from backend_foreground import ForegroundBackend

# ============================ 配置区 ============================
BACKEND = 'adb'                 # 'adb' = 后台(可最小化) | 'foreground' = 前台真实鼠标
WINDOW_TITLE = 'MuMu安卓设备'   # 仅前台模式使用
ADB_PATH = r'D:\Program Files\Netease\MuMu\nx_device\15.0\shell\adb.exe'
ADB_SERIAL = '127.0.0.1:16384'  # MuMu 12+ 默认 adb 端口, 多开实例为 16384+32*n
IMAGE_PATHS = [
    'template_232100.png',
    'template_232136.png',
    'template_232237.png',
    # 旧的前台模板(040631.png / 040728.png)与 adb 1600x900 分辨率不匹配, 留档不用
]
CONFIDENCE = 0.75               # 图像匹配阈值
CLICK_INTERVAL = (1.2, 2.8)     # 轮间等待(秒): 真人看完屏幕再操作的自然节奏
PAUSE_EVERY = (12, 25)          # 每点这么多次后"走神"一次
PAUSE_DURATION = (6.0, 18.0)    # 走神时长(秒): 倒茶/回消息/看一眼别处
THINK_CHANCE = 0.04             # 4% 概率看到了也先不点(迟疑), 下一轮再说
MOVE_DURATION = (0.1, 0.2)      # 鼠标移动时长, 仅前台模式有效
THREAD_COUNT = 1                # adb 模式建议 1(多线程会互相拖慢截图)
LOOP_COUNT = -1                 # 总循环次数, -1 = 无限
MAX_MINUTES = 120               # 默认挂 2 小时自动停(防超长在线画像; -1 = 不限时)
# ===============================================================


def humanize_point(m: Match):
    """高斯分布取点: 真人点击集中在按钮中心附近, 偶尔偏边缘, 且不越界"""
    if m.w > 8 and m.h > 8:
        cx, cy = m.x + m.w / 2, m.y + m.h / 2
        sx, sy = max(m.w / 6.0, 1.0), max(m.h / 6.0, 1.0)
        x = min(max(random.gauss(cx, sx), m.x + 3), m.x + m.w - 3)
        y = min(max(random.gauss(cy, sy), m.y + 3), m.y + m.h - 3)
        return int(x), int(y)
    return m.x + m.w // 2, m.y + m.h // 2


class HumanLikeClicker:
    def __init__(self, backend, image_paths: List[str],
                 click_interval=(0.5, 1.2), thread_count: int = 1,
                 loop_count: int = -1, dry_run: bool = False,
                 max_minutes: float = MAX_MINUTES,
                 think_chance: float = THINK_CHANCE,
                 pause_every=PAUSE_EVERY, pause_duration=PAUSE_DURATION):
        self.backend = backend
        self.image_paths = image_paths
        self.click_interval = click_interval
        self.thread_count = thread_count
        self.loop_count = loop_count
        self.think_chance = think_chance
        self.pause_every = pause_every
        self.pause_duration = pause_duration
        self._next_pause = random.randint(*pause_every)
        self.max_seconds = max_minutes * 60 if max_minutes and max_minutes > 0 else None
        self.start_time = 0.0
        self.dry_run = dry_run
        self.running = False
        self.threads: List[threading.Thread] = []
        self.completed_loops = 0
        self.lock = threading.Lock()

        for path in image_paths:
            if not os.path.exists(path):
                raise FileNotFoundError(f'模板图片不存在: {path}')

        signal.signal(signal.SIGINT, self._signal_handler)

    def _signal_handler(self, sig, frame):
        print('\n收到停止信号，正在结束程序...')
        self.running = False

    def thread_worker(self, thread_id: int):
        print(f'线程 {thread_id} 启动')
        try:
            while self.running:
                with self.lock:
                    if self.loop_count != -1 and self.completed_loops >= self.loop_count:
                        break

                if self.max_seconds is not None and time.time() - self.start_time >= self.max_seconds:
                    print(f'\n已达设定运行时长 {self.max_seconds/60:g} 分钟, 自动停止')
                    self.running = False
                    break

                self.backend.prepare()

                img_path = random.choice(self.image_paths)
                img_name = os.path.basename(img_path)

                match = self.backend.find(img_path)
                if match and random.random() < self.think_chance:
                    print(f'线程 {thread_id} 看到 {img_name} 但迟疑了一下, 这轮没点')
                    match = None
                if match:
                    x, y = humanize_point(match)
                    if self.dry_run:
                        print(f'[试运行] 线程 {thread_id} 命中 {img_name} '
                              f'@({x},{y}) 置信度={match.score}')
                    else:
                        self.backend.tap(x, y)
                        print(f'线程 {thread_id} 点击了: {img_name} '
                              f'@({x},{y}) 置信度={match.score}')
                else:
                    print(f'线程 {thread_id} 未找到: {img_name}')

                with self.lock:
                    self.completed_loops += 1
                    current_loop = self.completed_loops
                    due_pause = current_loop >= self._next_pause
                    if due_pause:
                        self._next_pause = current_loop + random.randint(*self.pause_every)

                if self.loop_count != -1:
                    print(f'进度: {current_loop}/{self.loop_count}')
                    if current_loop >= self.loop_count:
                        self.running = False
                        break

                if due_pause:
                    t = random.uniform(*self.pause_duration)
                    print(f'线程 {thread_id} 走神 {t:.1f} 秒(像真人一样歇口气)')
                    time.sleep(t)
                time.sleep(random.uniform(*self.click_interval))
        except Exception as e:
            print(f'线程 {thread_id} 出错: {e}')
        finally:
            print(f'线程 {thread_id} 结束')

    def start(self):
        self.running = True
        self.completed_loops = 0
        self.start_time = time.time()
        mode = '试运行(不点击)' if self.dry_run else type(self.backend).__name__
        print(f'开始类真人点击  后端: {mode}')
        print(f'模板数量: {len(self.image_paths)}  线程: {self.thread_count}')
        print(f"点击间隔: {self.click_interval[0]}~{self.click_interval[1]}秒  "
              f"迟疑率: {self.think_chance:.0%}")
        print(f"走神机制: 每点 {self.pause_every[0]}~{self.pause_every[1]} 次, "
              f"停 {self.pause_duration[0]:.0f}~{self.pause_duration[1]:.0f} 秒")
        print(f"总循环次数: {'无限' if self.loop_count == -1 else self.loop_count}")
        if self.max_seconds is not None:
            print(f"运行时长: {self.max_seconds/60:g} 分钟, 到点自动停止")
        else:
            print('运行时长: 不限时')
        if isinstance(self.backend, ForegroundBackend):
            print('提示: 将鼠标移到屏幕左上角可触发安全停止')
        else:
            print('提示: 模拟器窗口可最小化; 停止方式为本窗口按 Ctrl+C')

        if not self.backend.connect():
            print('后端初始化失败, 程序退出')
            return

        for i in range(self.thread_count):
            t = threading.Thread(target=self.thread_worker, args=(i,), daemon=True)
            self.threads.append(t)
            t.start()
            time.sleep(random.uniform(0.2, 0.5))

        try:
            while self.running and any(t.is_alive() for t in self.threads):
                time.sleep(0.5)
        except KeyboardInterrupt:
            print('\n用户中断程序')
        finally:
            self.running = False
            self.stop()
            print(f'已完成 {self.completed_loops} 次点击')

    def stop(self):
        print('正在停止所有线程...')
        for t in self.threads:
            if t.is_alive():
                t.join(timeout=2)
        self.backend.close()
        print('所有线程已停止')


def parse_args():
    p = argparse.ArgumentParser(description='阴阳师类真人点击器')
    p.add_argument('--backend', choices=['adb', 'foreground'], default=BACKEND,
                   help='adb=后台(默认) foreground=前台真实鼠标')
    p.add_argument('--dry-run', action='store_true', help='只截图识别, 不真实点击')
    p.add_argument('--loop', type=int, default=LOOP_COUNT, help='总循环次数, -1=无限')
    p.add_argument('--minutes', type=float, default=MAX_MINUTES,
                   help='最长运行分钟数(支持小数), -1=不限时, 到点自动停止')
    p.add_argument('--threads', type=int, default=THREAD_COUNT, help='线程数')
    p.add_argument('--serial', default=ADB_SERIAL, help='adb 设备序列号')
    p.add_argument('--window', default=WINDOW_TITLE, help='前台模式的目标窗口标题')
    p.add_argument('--list-devices', action='store_true', help='列出 adb 设备后退出')
    return p.parse_args()


def build_backend(args):
    if args.backend == 'adb':
        return AdbBackend(adb_path=ADB_PATH, serial=args.serial,
                          confidence=CONFIDENCE)
    return ForegroundBackend(window_title=args.window, confidence=CONFIDENCE,
                             move_duration=MOVE_DURATION)


def main():
    args = parse_args()
    if args.list_devices:
        for line in list_devices(ADB_PATH):
            print(line)
        return
    try:
        backend = build_backend(args)
        clicker = HumanLikeClicker(
            backend=backend,
            image_paths=IMAGE_PATHS,
            click_interval=CLICK_INTERVAL,
            thread_count=max(1, args.threads),
            loop_count=args.loop,
            dry_run=args.dry_run,
            max_minutes=args.minutes,
        )
        clicker.start()
    except KeyboardInterrupt:
        print('\n用户中断程序')
    except Exception as e:
        print(f'程序错误: {e}')


if __name__ == '__main__':
    main()

