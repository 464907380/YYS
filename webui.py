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
TEMPLATE_DIR = os.path.join(ROOT, 'templates')
os.makedirs(TEMPLATE_DIR, exist_ok=True)
CONFIG_FILE = os.path.join(ROOT, 'workflow.json')
HTML_FILE = os.path.join(ROOT, 'webui.html')
PORT = 8765
__version__ = 'v2.1(网页截模板版)'   # 显示在页面右上角, 用于确认服务是新代码

DEFAULT_CONFIG = {
    'mode': 'flow',
    'free': {'templates': []},
    'steps': [
        {'template': '', 'success_goto': None, 'missing_click': '',
         'missing_timeout': 3, 'missing_goto': None,
         'count_num': None, 'count_goto': None,
         'every_count': None, 'every_goto': None},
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
    return sorted(f for f in os.listdir(TEMPLATE_DIR)
                  if f.lower().endswith('.png') and f.startswith('template'))


# ---------------- 模板文件管理(增/改/删/重命名) ----------------
import base64
import re
import urllib.parse
from io import BytesIO

from PIL import Image

NAME_RE = re.compile(r'^[\w\-]{1,48}$', re.UNICODE)   # 中文/字母/数字/下划线/横线


def safe_basename(name):
    """校验文件名, 防目录穿越; 必须是 .png 且只含安全字符"""
    if not isinstance(name, str):
        return None
    if '/' in name or '\\' in name:
        return None
    base = os.path.basename(name.strip())
    stem, ext = os.path.splitext(base)
    if ext.lower() != '.png' or not NAME_RE.match(stem):
        return None
    return base


def decode_dataurl(dataurl):
    """data:image/png;base64,... → PIL Image(校验确为图片)"""
    if not isinstance(dataurl, str) or not dataurl.startswith('data:image'):
        return None
    try:
        raw = base64.b64decode(dataurl.split(',', 1)[1])
        img = Image.open(BytesIO(raw))
        img.load()
        return img
    except Exception:
        return None


def _replace_in_config(cfg, old, new):
    """重命名文件后同步替换配置里的所有引用"""
    for s in cfg.get('steps', []):
        if s.get('template') == old:
            s['template'] = new
        if s.get('missing_click') == old:
            s['missing_click'] = new
    free = cfg.get('free', {})
    free['templates'] = [new if t == old else t for t in free.get('templates', [])]


def _remove_from_config(cfg, name):
    for s in cfg.get('steps', []):
        if s.get('template') == name:
            s['template'] = ''
        if s.get('missing_click') == name:
            s['missing_click'] = ''
    free = cfg.get('free', {})
    free['templates'] = [t for t in free.get('templates', []) if t != name]


def api_template_add(body):
    stem = str(body.get('name') or '').strip()
    if stem.lower().endswith('.png'):
        stem = stem[:-4]
    if not NAME_RE.match(stem):   # 先校验原始名, 防止 'x.y' 被 splitext 剥成 'x' 绕过
        return 400, {'ok': False, 'msg': '名称只允许中文/字母/数字/下划线/横线, 1~48字符'}
    img = decode_dataurl(body.get('data'))
    if img is None:
        return 400, {'ok': False, 'msg': '不是有效的图片文件'}
    fname = f'template_{stem}.png'
    if os.path.exists(os.path.join(TEMPLATE_DIR, fname)):
        return 400, {'ok': False, 'msg': f'{fname} 已存在'}
    img.save(os.path.join(TEMPLATE_DIR, fname), 'PNG')
    return 200, {'ok': True, 'name': fname, 'msg': f'已添加 {fname}'}


def api_template_rename(body):
    old = safe_basename(body.get('old') or '')
    stem = str(body.get('new') or '').strip()
    if stem.lower().endswith('.png'):
        stem = stem[:-4]
    if not old or not NAME_RE.match(stem):
        return 400, {'ok': False, 'msg': '名称非法'}
    new = f'template_{stem}.png'
    if old != new:
        if os.path.exists(os.path.join(TEMPLATE_DIR, new)):
            return 400, {'ok': False, 'msg': f'{new} 已存在'}
        os.rename(os.path.join(TEMPLATE_DIR, old), os.path.join(TEMPLATE_DIR, new))
        cfg = load_config()
        _replace_in_config(cfg, old, new)
        save_config(cfg)
    return 200, {'ok': True, 'name': new, 'msg': f'已重命名为 {new}(配置引用已同步)'}


def api_template_replace(body):
    name = safe_basename(body.get('name') or '')
    if not name:
        return 400, {'ok': False, 'msg': '名称非法'}
    img = decode_dataurl(body.get('data'))
    if img is None:
        return 400, {'ok': False, 'msg': '不是有效的图片文件'}
    if not os.path.exists(os.path.join(TEMPLATE_DIR, name)):
        return 400, {'ok': False, 'msg': f'{name} 不存在, 请用"添加"'}
    img.save(os.path.join(TEMPLATE_DIR, name), 'PNG')
    return 200, {'ok': True, 'msg': f'{name} 内容已更新'}


def api_capture(body):
    """截取一张模拟器实时画面, 以 dataURL 返回给网页框选"""
    try:
        backend = AdbBackend(adb_path=ADB_PATH, serial=ADB_SERIAL,
                             confidence=CONFIDENCE)
        backend.connect()
        img = backend.screenshot()
    except Exception as e:
        return 400, {'ok': False, 'msg': f'截图失败: {e}'}
    buf = BytesIO()
    img.save(buf, 'PNG')
    return 200, {'ok': True, 'image': 'data:image/png;base64,' +
                 base64.b64encode(buf.getvalue()).decode()}


def api_template_capture(body):
    """按框选坐标从截图中裁剪并保存为新模板"""
    img = decode_dataurl(body.get('image'))
    if img is None:
        return 400, {'ok': False, 'msg': '截图数据无效, 请重新截取'}
    try:
        x, y = int(body.get('x') or 0), int(body.get('y') or 0)
        w, h = int(body.get('w') or 0), int(body.get('h') or 0)
    except (TypeError, ValueError):
        return 400, {'ok': False, 'msg': '框选坐标非法'}
    W, H = img.size
    x, y = max(0, x), max(0, y)
    w, h = min(w, W - x), min(h, H - y)
    if w < 5 or h < 5:
        return 400, {'ok': False, 'msg': f'选区太小({w}x{h}), 请框得再大一点'}
    stem = str(body.get('name') or '').strip()
    if stem.lower().endswith('.png'):
        stem = stem[:-4]
    if stem.startswith('template_'):
        stem = stem[len('template_'):]
    if not stem:
        stem = time.strftime('%H%M%S')
    if not NAME_RE.match(stem):
        return 400, {'ok': False, 'msg': '名称只允许中文/字母/数字/下划线/横线'}
    fname = f'template_{stem}.png'
    if os.path.exists(os.path.join(TEMPLATE_DIR, fname)):
        return 400, {'ok': False, 'msg': f'{fname} 已存在, 请换个名字'}
    img.crop((x, y, x + w, y + h)).save(os.path.join(TEMPLATE_DIR, fname), 'PNG')
    return 200, {'ok': True, 'name': fname, 'msg': f'已保存 {fname} ({w}x{h}), 已加入模板列表'}


def api_template_delete(body):
    name = safe_basename(body.get('name') or '')
    if not name:
        return 400, {'ok': False, 'msg': '名称非法'}
    path = os.path.join(TEMPLATE_DIR, name)
    if not os.path.exists(path):
        return 400, {'ok': False, 'msg': '文件不存在'}
    os.remove(path)
    cfg = load_config()
    _remove_from_config(cfg, name)
    save_config(cfg)
    return 200, {'ok': True, 'msg': f'已删除 {name}(配置引用已清空)'}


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
        self.click_counts = {}      # 每个步骤的点击次数计数(供"每点N次跳转"用)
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
        try:
            if self.cfg.get('mode') == 'free':
                self._run_free()
            else:
                self._run_flow()
        except Exception as exc:
            self._running = False
            self._log(f'引擎异常，已停止: {exc}')

    def _run_free(self):
        tpls = self.cfg.get('free', {}).get('templates', [])
        if not tpls:
            self._log('自由模式未选择任何模板')
            return
        template_paths = [os.path.join(TEMPLATE_DIR, name) for name in tpls]
        clicker = HumanLikeClicker(self.backend, template_paths, click_interval=CLICK_INTERVAL,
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
            in_fallback = (state == 'FALLBACK')
            # 兜底阶段找兜底图, 正常阶段找本步目标图
            target = (step.get('missing_click') or '') if in_fallback else step['template']
            name = os.path.basename(target)
            # 找出画面上该图的所有出现位置, 随机选一个点击(多目标时不会只盯着同一个)
            template_path = os.path.join(TEMPLATE_DIR, target) if target else ''
            matches = self.backend.find_all(template_path) if template_path else []
            match = random.choice(matches) if matches else None

            # 数量判断(仅正常阶段): 画面上剩余目标数 ≤ 阈值 → 不点击, 直接跳指定步骤
            if matches and not in_fallback and step.get('count_goto') is not None:
                cnum = int(step.get('count_num') or 0)
                if len(matches) <= cnum:
                    nxt = self._next(cur, step.get('count_goto'), n)
                    self._log(f'剩余 {len(matches)} 个 {name} ≤ {cnum} 个 → 跳到步骤 {nxt + 1}')
                    cur, state, wait = nxt, 'WAITING', 0
                    self.current_step, self.state = cur + 1, state
                    rounds += 1
                    if self.max_rounds is not None and rounds >= self.max_rounds:
                        self._log('达到轮数上限, 引擎停止')
                        break
                    time.sleep(random.uniform(*CLICK_INTERVAL))
                    continue

            if match:
                x, y = humanize_point(match)
                if self.dry_run:
                    self._log(f'[试运行] 命中 {name} @({x},{y}) 置信度={match.score}')
                else:
                    self.backend.tap(x, y)
                    self._log(f'点击 {name} @({x},{y}) 置信度={match.score}')
                # 点中即推进: 立即进入下一步, 下一步的图未出现时由其自身等待/兜底逻辑处理
                if not in_fallback:
                    # 执行次数计数: 本步每点满 N 次 → 改跳指定步骤(计数周期性生效)
                    self.click_counts[cur] = self.click_counts.get(cur, 0) + 1
                every_n = int(step.get('every_count') or 0)
                if (not in_fallback and every_n and step.get('every_goto') is not None
                        and self.click_counts.get(cur, 0) % every_n == 0):
                    nxt = self._next(cur, step.get('every_goto'), n)
                    self._log(f'{name} 已执行 {every_n} 次 → 跳到步骤 {nxt + 1}')
                else:
                    goto = step.get('missing_goto') if in_fallback else step.get('success_goto')
                    nxt = self._next(cur, goto, n)
                    if in_fallback:
                        self._log(f'兜底图已点 → 进入步骤 {nxt + 1}')
                    else:
                        self._log(f'步骤 {cur + 1} 完成 → 进入步骤 {nxt + 1}')
                cur, state, wait = nxt, 'WAITING', 0
            else:
                wait += 1
                if in_fallback:
                    self._log(f'兜底图 {name} 等待 ({wait}/{self.FALLBACK_TIMEOUT})')
                    if wait >= self.FALLBACK_TIMEOUT:
                        nxt = self._next(cur, step.get('missing_goto'), n)
                        self._log(f'兜底图也未出现 → 跳到步骤 {nxt + 1}')
                        cur, state, wait = nxt, 'WAITING', 0
                else:
                    timeout = int(step.get('missing_timeout') or 0)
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
        return {'running': running, 'logs': tail, 'version': __version__,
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
                data = f.read()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')   # 禁止缓存, 保证页面与代码同步
            self.end_headers()
            self.wfile.write(data)
        elif path == '/api/templates':
            self._send(200, list_templates())
        elif path == '/api/config':
            self._send(200, load_config())
        elif path == '/api/status':
            self._send(200, CONF.status())
        elif path == '/api/template/preview':
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            name = safe_basename((qs.get('name') or [''])[0])
            if not name:
                return self._send(400, {'ok': False, 'msg': '名称非法'})
            p = os.path.join(TEMPLATE_DIR, name)
            if not os.path.exists(p):
                return self._send(404, {'ok': False, 'msg': '文件不存在'})
            with open(p, 'rb') as f:
                self._send(200, f.read(), 'image/png')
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
        elif path == '/api/template/add':
            self._send(*api_template_add(body))
        elif path == '/api/template/rename':
            self._send(*api_template_rename(body))
        elif path == '/api/template/replace':
            self._send(*api_template_replace(body))
        elif path == '/api/template/delete':
            self._send(*api_template_delete(body))
        elif path == '/api/capture':
            self._send(*api_capture(body))
        elif path == '/api/template/capture':
            self._send(*api_template_capture(body))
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