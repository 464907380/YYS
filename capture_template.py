# -*- coding: utf-8 -*-
"""模板重制工具: 用当前后端截一屏, 鼠标拖拽框选目标区域, 保存为模板图。
adb 后台截屏的分辨率是安卓内部分辨率(如 900x1600), 与旧版窗口截图不同,
所以切换后台模式后必须用本工具重新截制模板。

用法:
  python capture_template.py                 # adb 后台截屏(默认)
  python capture_template.py --foreground    # 用前台窗口截屏(旧模式用)
  python capture_template.py 我的模板         # 指定保存文件名
"""
import argparse
import os
import time
import tkinter as tk

from PIL import Image, ImageTk

import YYS
from backend_adb import AdbBackend
from backend_foreground import ForegroundBackend

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates')


def take_screenshot(args) -> Image.Image:
    if args.backend == 'adb':
        backend = AdbBackend(adb_path=YYS.ADB_PATH, serial=args.serial,
                             confidence=YYS.CONFIDENCE)
        backend.connect()
    else:
        backend = ForegroundBackend(window_title=args.window,
                                    confidence=YYS.CONFIDENCE)
        if not backend.connect():
            raise SystemExit(f'未找到窗口: {args.window}')
        backend.prepare()
    try:
        return backend.screenshot()
    finally:
        backend.close()


def crop_and_save(img: Image.Image, name: str = ''):
    """显示截图, 拖拽框选, 保存裁剪区域"""
    scale = min(1.0, 900 / img.width, 700 / img.height)  # 显示时缩小, 框选坐标再换算回去
    disp = img.resize((int(img.width * scale), int(img.height * scale))) if scale != 1.0 else img

    root = tk.Tk()
    root.title('框选要保存的模板区域(按住鼠标拖拽, 松开即保存)')
    canvas = tk.Canvas(root, width=disp.width, height=disp.height, cursor='cross')
    canvas.pack()
    tk_img = ImageTk.PhotoImage(disp)
    canvas.create_image(0, 0, image=tk_img, anchor='nw')

    state = {'sx': 0, 'sy': 0, 'rect': None}

    def on_press(e):
        state['sx'], state['sy'] = e.x, e.y
        state['rect'] = canvas.create_rectangle(e.x, e.y, e.x, e.y, outline='red', width=2)

    def on_drag(e):
        canvas.coords(state['rect'], state['sx'], state['sy'], e.x, e.y)

    def on_release(e):
        x1, x2 = sorted((state['sx'], e.x))
        y1, y2 = sorted((state['sy'], e.y))
        if x2 - x1 < 5 or y2 - y1 < 5:
            return
        box = (int(x1 / scale), int(y1 / scale), int(x2 / scale), int(y2 / scale))
        crop = img.crop(box)
        fname = (name or f'template_{time.strftime("%H%M%S")}.png')
        if not fname.endswith('.png'):
            fname += '.png'
        os.makedirs(TEMPLATE_DIR, exist_ok=True)
        path = os.path.join(TEMPLATE_DIR, fname)
        crop.save(path)
        print(f'模板已保存: {os.path.abspath(path)}')
        print(f'  区域={box}  尺寸={crop.size[0]}x{crop.size[1]}')
        print(f'  请把 "{fname}" 加进 YYS.py 的 IMAGE_PATHS 列表')
        root.destroy()

    canvas.bind('<ButtonPress-1>', on_press)
    canvas.bind('<B1-Motion>', on_drag)
    canvas.bind('<ButtonRelease-1>', on_release)
    root.mainloop()


def main():
    p = argparse.ArgumentParser(description='模板截制工具')
    p.add_argument('name', nargs='?', default=None, help='保存的模板文件名(不含.png也可)')
    p.add_argument('--backend', choices=['adb', 'foreground'], default=YYS.BACKEND)
    p.add_argument('--serial', default=YYS.ADB_SERIAL)
    p.add_argument('--window', default=YYS.WINDOW_TITLE)
    args = p.parse_args()

    print(f'正在通过 {args.backend} 后端截屏...')
    img = take_screenshot(args)
    print(f'截图完成: {img.size[0]}x{img.size[1]}')
    crop_and_save(img, args.name)


if __name__ == '__main__':
    main()
