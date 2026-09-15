# -*- coding: utf-8 -*-
"""网页配置器: 在浏览器里管理模板与点击流程, 并启动/停止挂机引擎
运行: python webui.py  → 自动打开 http://127.0.0.1:8765
配置保存在 workflow.json; 两种模式:
  flow  流程模式: 按步骤顺序点击, 支持点掉后跳转/找不到时兜底点击
  free  自由模式: 随机轮换所选图片(与 YYS.py 原行为一致)
"""
import collections
import json
import os
import random
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from backend_adb import AdbBackend
from YYS import (ADB_PATH, ADB_SERIAL, CONFIDENCE, CLICK_INTERVAL,
                 HumanLikeClicker, humanize_point)

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(ROOT, 'workflow.json')
HTML_FILE = os.path.join(ROOT, 'webui.html')
PORT = 8765

DEFAULT_CONFIG = {
    'mode': 'flow',
    'free': {'templates': []},
    'steps': [
        {'template': '', 'success_goto': None, 'missing_click': '',
         'missing_timeout': 3, 'missing_goto': None},
    ],
}


def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print('读取配置失败, 使用默认:', e)
    return json.loads(json.dumps(DEFAULT_CONFIG))


def save_config(cfg):
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def list_templates():
    return sorted(f for f in os.listdir(ROOT)
                  if f.lower().endswith('.png') and f.startswith('template'))


class WorkflowEngine:
    """流程模式执行器: 步骤状态机 WAITING→CLICKED→(消失)推进; 等不到→FALLBACK 兜底"""

    FALLBACK_TIMEOUT = 12   # 兜底图自己也等不到时, 最多再等多少轮

    def __init__(self, backend, config, dry_run, log):
        self.backend = backend
        self.cfg = config
        self.dry_run = dry_run
        self.log_fn = log
        self._running = True
        self.max_rounds = None      # 测试用轮数上限; 生产为 None(无限)
        self.current_step = 0       # 给网页状态显示, 1-based
        self.state = 'WAITING'

    def stop(self):
        self._running = False

    def _log(self, msg):
        self.log_fn(msg)

    def _next(self, cur, goto, n):
        """跳转目标: None=下一步; 数字为 1-based 步骤号"""
        if goto is None:
            return (cur + 1) % n
        try:
            return max(0, min(n - 1, int(goto) - 1))
        except (TypeError, ValueError):
            return (cur + 1) % n

    def run(self):
        if self.cfg.get('mode') == 'free':
            self._run_free()
        else:
            self._run_flow()

    def _run_free(self):
        tpls = self.cfg.get('free', {}).get('templates', [])
        if not tpls:
            self._log('自由模式未选择任何模板')
            return
        clicker = HumanLikeClicker(self.backend, tpls, click_interval=CLICK_INTERVAL,
                                   thread_count=1, loop_count=-1, dry_run=self.dry_run)
        clicker.start()

    def _run_flow(self):
        steps = [s for s in self.cfg.get('steps', []) if s.get('template')]
        if not steps:
            self._log('流程模式没有任何有效步骤, 请先在网页上配置')
            return
        n = len(steps)
        cur, state, wait = 0, 'WAITING', 0
        rounds = 0
        self._log(f'流程启动: {n} 步 ' + ' → '.join(
            os.path.basename(s['template']) for s in steps))
        while self._running:
            step = steps[cur]
            if state in ('WAITING', 'CLICKED'):
                target = step['template']
            else:
                target = step.get('missing_click') or ''
            name = os.path.basename(target)
            match = self.backend.find(target) if target else None

            if match:
                x, y = humanize_point(match)
                if self.dry_run:
                    self._log(f'[试运行] 命中 {name} @({x},{y}) 置信度={match.score}')
                else:
                    self.backend.tap(x, y)
                    self._log(f'点击 {name} @({x},{y}) 置信度={match.score}')
                if state == 'WAITING':
                    state, wait = 'CLICKED', 0
                elif state == 'FALLBACK':
                    state = 'FALLBACK_CLICKED'
            else:
                if state == 'WAITING':
                    timeout = int(step.get('missing_timeout') or 0)
                    wait += 1
                    self._log(f'步骤{cur + 1}: 等待 {name} '
                              f'({wait}/{timeout if timeout else "∞"})')
                    if timeout and wait >= timeout:
                        if step.get('missing_click'):
                            self._log(f'{name} 未出现 → 改点兜底图 '
                                      f'{os.path.basename(step["missing_click"])}')
                            state, wait = 'FALLBACK', 0
                        else:
                            nxt = self._next(cur, step.get('success_goto'), n)
                            self._log(f'{name} 未出现且无兜底 → 跳到步骤 {nxt + 1}')
                            cur, wait = nxt, 0
                elif state == 'CLICKED':
                    nxt = self._next(cur, step.get('success_goto'), n)
                    self._log(f'{name} 已消失 → 进入步骤 {nxt + 1}')
                    cur, state, wait = nxt, 'WAITING', 0
                elif state == 'FALLBACK':
                    wait += 1
                    self._log(f'兜底图 {name} 等待 ({wait}/{self.FALLBACK_TIMEOUT})')
                    if wait >= self.FALLBACK_TIMEOUT:
                        nxt = self._next(cur, step.get('missing_goto'), n)
                        self._log(f'兜底图也未出现 → 跳到步骤 {nxt + 1}')
                        cur, state, wait = nxt, 'WAITING', 0
                else:  # FALLBACK_CLICKED
                    nxt = self._next(cur, step.get('missing_goto'), n)
                    self._log(f'兜底图 {name} 已消失 → 进入步骤 {nxt + 1}')
                    cur, state, wait = nxt, 'WAITING', 0

            self.current_step, self.state = cur + 1, state
            rounds += 1
            if self.max_rounds is not None and rounds >= self.max_rounds:
                self._log('达到轮数上限, 引擎停止')
                break
            time.sleep(random.uniform(*CLICK_INTERVAL))


class WebUI:
    """引擎生命周期管理 + 日志缓冲(给网页轮询)"""

    def __init__(self):
        self.engine = None
        self.engine_thread = None
        self.logs = collections.deque(maxlen=300)
        self.lock = threading.Lock()

    def log(self, msg):
        line = time.strftime('%H:%M:%S ') + msg
        with self.lock:
            self.logs.append(line)
        print(line, flush=True)

    def start_engine(self, dry_run):
        with self.lock:
            if self.engine_thread and self.engine_thread.is_alive():
                return False, '引擎已在运行, 请先停止'
            cfg = load_config()
            backend = AdbBackend(adb_path=ADB_PATH, serial=ADB_SERIAL,
                                 confidence=CONFIDENCE)
            try:
                backend.connect()
            except Exception as e:
                return False, f'adb 连接失败: {e}'
            self.engine = WorkflowEngine(backend, cfg, dry_run, self.log)
            self.engine_thread = threading.Thread(target=self.engine.run, daemon=True)
            self.engine_thread.start()
            return True, ('试运行引擎已启动(不点击)' if dry_run else '引擎已启动(真实点击)')

    def stop_engine(self):
        with self.lock:
            if self.engine_thread and self.engine_thread.is_alive():
                self.engine.stop()
                return True, '停止指令已发送'
            return False, '引擎未在运行'

    def status(self):
        with self.lock:
            running = bool(self.engine_thread and self.engine_thread.is_alive())
            tail = list(self.logs)[-40:]
        eng = self.engine if running else None
        return {'running': running, 'logs': tail,
                'current_step': getattr(eng, 'current_step', None),
                'state': getattr(eng, 'state', None)}


CONF = WebUI()


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype='application/json; charset=utf-8'):
        data = body if isinstance(body, bytes) else json.dumps(
            body, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get('Content-Length') or 0)
        return json.loads(self.rfile.read(n) or b'{}')

    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/':
            with open(HTML_FILE, 'rb') as f:
                self._send(200, f.read(), 'text/html; charset=utf-8')
        elif path == '/api/templates':
            self._send(200, list_templates())
        elif path == '/api/config':
            self._send(200, load_config())
        elif path == '/api/status':
            self._send(200, CONF.status())
        else:
            self._send(404, {'error': 'not found'})

    def do_POST(self):
        path = self.path.split('?')[0]
        body = self._body()
        if path == '/api/config':
            save_config(body)
            self._send(200, {'ok': True, 'msg': '配置已保存'})
        elif path == '/api/start':
            ok, msg = CONF.start_engine(bool(body.get('dry_run')))
            self._send(200 if ok else 400, {'ok': ok, 'msg': msg})
        elif path == '/api/stop':
            ok, msg = CONF.stop_engine()
            self._send(200 if ok else 400, {'ok': ok, 'msg': msg})
        else:
            self._send(404, {'error': 'not found'})

    def log_message(self, *args):   # 静默 HTTP 访问日志, 只留引擎日志
        pass


def main():
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    url = f'http://127.0.0.1:{PORT}'
    print(f'配置页面: {url}  (在服务窗口按 Ctrl+C 退出)')
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\n服务已退出')


if __name__ == '__main__':
    main()