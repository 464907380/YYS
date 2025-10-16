import pyautogui
import win32gui
import time
import os
import random
import threading
from typing import List, Tuple, Optional
import signal
import sys

# 启用安全模式，鼠标移到角落可停止程序
pyautogui.FAILSAFE = True

class HumanLikeClicker:
    def __init__(self, window_title: str, image_paths: List[str], 
                 click_interval: Tuple[float, float] = (0.5, 1.5),
                 move_duration: Tuple[float, float] = (0.1, 0.5),
                 thread_count: int = 2,
                 loop_count: int = -1):  # 新增：循环次数参数
        """
        初始化类真人点击器
        :param window_title: 目标窗口标题
        :param image_paths: 要点击的图片路径列表
        :param click_interval: 点击间隔时间范围(秒)
        :param move_duration: 鼠标移动时间范围(秒)
        :param thread_count: 线程数量
        :param loop_count: 总循环次数，-1表示无限循环
        """
        self.window_title = window_title
        self.image_paths = image_paths
        self.click_interval = click_interval
        self.move_duration = move_duration
        self.thread_count = thread_count
        self.loop_count = loop_count  # 保存总循环次数
        self.window_rect = None
        self.running = False
        self.threads = []
        self.completed_loops = 0  # 已完成的循环计数
        self.lock = threading.Lock()  # 用于线程安全的计数
        
        # 验证图片文件
        for path in image_paths:
            if not os.path.exists(path):
                raise FileNotFoundError(f"图片文件不存在: {path}")
        
        # 注册信号处理
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

    def _signal_handler(self, sig, frame):
        """处理程序中断信号"""
        print("\n收到停止信号，正在结束程序...")
        self.stop_clicking()
        sys.exit(0)

    def get_window_rect(self) -> Optional[Tuple[int, int, int, int]]:
        """获取目标窗口的位置和大小"""
        hwnd = win32gui.FindWindow(None, self.window_title)
        if not hwnd:
            print(f"未找到窗口: {self.window_title}")
            return None
        return win32gui.GetWindowRect(hwnd)

    def bring_window_to_front(self):
        """将目标窗口置顶"""
        hwnd = win32gui.FindWindow(None, self.window_title)
        if hwnd:
            win32gui.ShowWindow(hwnd, 9)  # 还原窗口
            win32gui.SetForegroundWindow(hwnd)
            time.sleep(random.uniform(0.3, 0.8))

    def human_like_move_and_click(self, x: int, y: int, width: int, height: int):
        """模拟人类方式移动鼠标并点击"""
        # 在图片范围内随机选择点击点
        click_x = x + random.randint(5, width - 5)
        click_y = y + random.randint(5, height - 5)
        
        # 随机移动时间
        move_time = random.uniform(*self.move_duration)
        
        # 平滑移动
        pyautogui.moveTo(click_x, click_y, duration=move_time, tween=pyautogui.easeInOutQuad)
        
        # 随机延迟后点击
        time.sleep(random.uniform(0.05, 0.1))
        
        # 随机单击或双击
        if random.random() < 0.1:
            pyautogui.doubleClick()
        else:
            pyautogui.mouseDown()
            time.sleep(random.uniform(0.05, 0.15))
            pyautogui.mouseUp()

    def click_image_in_window(self, image_path: str) -> bool:
        """在窗口中查找并点击指定图片"""
        if not self.window_rect:
            self.window_rect = self.get_window_rect()
            if not self.window_rect:
                return False
                
        left, top, right, bottom = self.window_rect
        window_width = right - left
        window_height = bottom - top
        
        try:
            screenshot = pyautogui.screenshot(region=(left, top, window_width, window_height))
            pos = pyautogui.locate(image_path, screenshot, confidence=0.75)
            if pos:
                self.human_like_move_and_click(
                    left + pos.left, 
                    top + pos.top,
                    pos.width,
                    pos.height
                )
                return True
        except Exception as e:
            print(f"处理图片 {os.path.basename(image_path)} 时出错: {str(e)}")
            
        return False

    def thread_worker(self, thread_id: int):
        """线程工作函数，支持循环次数控制"""
        print(f"线程 {thread_id} 启动")
        try:
            while self.running:
                # 检查是否达到循环次数
                with self.lock:
                    if self.loop_count != -1 and self.completed_loops >= self.loop_count:
                        break
                
                # 检查窗口位置
                self.window_rect = self.get_window_rect()
                if not self.window_rect:
                    time.sleep(random.uniform(2, 4))
                    continue
                    
                self.bring_window_to_front()
                
                # 随机选择图片点击
                img_path = random.choice(self.image_paths)
                img_name = os.path.basename(img_path)
                
                if self.click_image_in_window(img_path):
                    print(f"线程 {thread_id} 点击了: {img_name}")
                else:
                    print(f"线程 {thread_id} 未找到: {img_name}")
                
                # 完成一次点击，增加循环计数
                with self.lock:
                    self.completed_loops += 1
                    current_loop = self.completed_loops
                    
                # 显示进度
                if self.loop_count != -1:
                    print(f"进度: {current_loop}/{self.loop_count}")
                    # 检查是否完成所有循环
                    if current_loop >= self.loop_count:
                        self.running = False
                        break
                
                # 随机等待
                sleep_time = random.uniform(*self.click_interval)
                time.sleep(sleep_time)
        except Exception as e:
            print(f"线程 {thread_id} 出错: {str(e)}")
        finally:
            print(f"线程 {thread_id} 结束")

    def start_clicking(self):
        """开始多线程点击"""
        self.running = True
        self.threads = []
        self.completed_loops = 0  # 重置循环计数
        
        print(f"开始类真人点击，窗口: {self.window_title}")
        print(f"线程数量: {self.thread_count}")
        print(f"点击间隔: {self.click_interval[0]}~{self.click_interval[1]}秒")
        print(f"总循环次数: {'无限' if self.loop_count == -1 else self.loop_count}")
        print("提示: 将鼠标移到屏幕角落可触发安全停止")
        
        # 创建并启动线程
        for i in range(self.thread_count):
            thread = threading.Thread(target=self.thread_worker, args=(i,), daemon=True)
            self.threads.append(thread)
            thread.start()
            time.sleep(random.uniform(0.2, 0.5))  # 错开启动时间
        
        # 主线程等待
        try:
            while self.running and any(thread.is_alive() for thread in self.threads):
                time.sleep(1)
        except KeyboardInterrupt:
            print("\n用户中断程序")
        finally:
            self.stop_clicking()
            print(f"已完成 {self.completed_loops} 次点击")

    def stop_clicking(self):
        """停止所有点击线程"""
        self.running = False
        print("正在停止所有线程...")
        for thread in self.threads:
            if thread.is_alive():
                thread.join(timeout=2)
        print("所有线程已停止")

if __name__ == "__main__":
    # 配置参数
    WINDOW_TITLE = "MuMu安卓设备"  # 替换为你的目标窗口标题
    IMAGE_PATHS = [
        "040631.png",  # 替换为你的图片路径
        "040728.png",
        # 可以添加更多图片路径
    ]
    CLICK_INTERVAL = (0.1, 0.2)  # 点击间隔范围
    MOVE_DURATION = (0.1, 0.2)   # 鼠标移动时间范围
    THREAD_COUNT = 2             # 线程数量
    LOOP_COUNT = -1              # 总循环次数，-1表示无限循环
    
    try:
        clicker = HumanLikeClicker(
            window_title=WINDOW_TITLE,
            image_paths=IMAGE_PATHS,
            click_interval=CLICK_INTERVAL,
            move_duration=MOVE_DURATION,
            thread_count=THREAD_COUNT,
            loop_count=LOOP_COUNT  # 指定循环次数
        )
        clicker.start_clicking()
    except Exception as e:
        print(f"程序错误: {str(e)}")
