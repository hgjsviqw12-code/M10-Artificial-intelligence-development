import mindplus_init
# -*- coding: utf-8 -*-
"""
=============================================================================
 人脸识别助记系统  v4.0  （二哈识图2代 + 行空板M10 + USB音响）
=============================================================================
 运行软件 : Mind+ V2.0.7（Python 代码模式）
 硬件     : 二哈识图2代（HUSKYLENS 2 / SEN0638）、行空板M10、USB音响
 通信     : 二哈识图2代 <-- I2C --> 行空板M10（二哈单独用 Type-C 供电）

 ── 功能流程 ────────────────────────────────────────────────────────────
 1. 把二哈识图2代切换到「人脸识别」模式，对准人脸，按二哈右上角的 A 键
    （物理按键）学习人脸，出现「ID1」。
 2. 行空板M10 通过 I2C 读到这个新的 ID，语音播报「检测到新面孔，是否学习
    人脸」。
 3. 按行空板 A 键 = 学习（录入信息）：等待 3 秒倒计时后，依次录“姓名”和
    “备注”两段语音；按 B 键 = 跳过。
 4. 下次二哈再识别到该 ID 时，行空板自动播放上次录入的姓名+备注语音。
=============================================================================

【接线说明】
  * 二哈识图2代 与 行空板M10 之间用 4Pin PH2.0 对插线连接 I2C 口；
  * 二哈识图2代 务必再用一根 Type-C 线单独供电（I2C 口供电不足）；
  * USB音响 插入行空板M10 的 USB 口，并把 USB 声卡设为系统默认输出。

【软件准备】
  * Mind+ 2.0 中：扩展 -> 搜索并加载 “UNIHIKER M10” 与 “HUSKYLENS 2” 两个库。
  * 语音合成：默认用 edge-tts（自然中文音色，需联网），在 M10 终端执行:
        pip install -i https://pypi.tuna.tsinghua.edu.cn/simple edge-tts
    若不能联网，会自动降级到离线 espeak（sudo apt-get install -y espeak）。
  * 把 USB 声卡设为默认输出（alsamixer 或 /etc/asound.conf），声音才从 USB 音响出。
"""

import time
import os
import json
import sys
import glob
import hashlib
import subprocess

from unihiker import GUI, Audio
from pinpong.board import Board
from pinpong.extension.unihiker import *   # 提供 button_a / button_b / buzzer

# ==========================================================================
# 二哈识图2代库路径自动发现
# --------------------------------------------------------------------------
# 原因：Mind+ 2.0 在积木(自动生成)模式下，main.py 开头会自动带一句
#     import sys
#     sys.path.append("/root/mindplus2/.lib/thirdExtension/xxxx")
# 用来定位扩展库。但改成「手动编辑」并粘贴代码后，这句会丢失，于是
#     ModuleNotFoundError: No module named 'dfrobot_huskylensv2'
# 这里自动把 Mind+ 常见的扩展库目录加入 sys.path，手动模式也能直接运行。
# ==========================================================================
_HERE = os.path.dirname(os.path.abspath(__file__))


def _add_mindplus_lib_paths():
    """把 Mind+ 扩展库目录、当前项目目录加入 sys.path（一级）。"""
    for base in ("/root/mindplus2", "/root/mindplus"):
        for sub in (".lib/thirdExtension", ".lib/userLib", ".lib"):
            for d in glob.glob(os.path.join(base, sub, "*")):
                if os.path.isdir(d) and d not in sys.path:
                    sys.path.append(d)
    for d in (_HERE, os.path.join(_HERE, "lib")):
        if os.path.isdir(d) and d not in sys.path:
            sys.path.append(d)


def _search_lib_in_mindplus():
    """兜底：在 Mind+ 的 .lib 与项目目录里递归查找库文件。"""
    roots = [
        "/root/mindplus2/.lib", "/root/mindplus/.lib",
        "/root/mindplus2/python-block", "/root/mindplus/python-block",
    ]
    for base in roots:
        if not os.path.isdir(base):
            continue
        for pattern in ("**/dfrobot_huskylensv2.py",
                        "**/dfrobot_huskylensv2/__init__.py"):
            try:
                hits = glob.glob(os.path.join(base, pattern), recursive=True)
            except Exception:
                hits = []
            if hits:
                d = os.path.dirname(hits[0])
                if d not in sys.path:
                    sys.path.insert(0, d)
                return True
    return False


_add_mindplus_lib_paths()

# ---- 导入二哈识图2代库 ----
try:
    import dfrobot_huskylensv2 as _hl
except ImportError:
    _hl = None
    if _search_lib_in_mindplus():
        try:
            import dfrobot_huskylensv2 as _hl
        except ImportError:
            _hl = None

if _hl is None:
    print("=" * 64)
    print("✗ 未找到 dfrobot_huskylensv2 库！")
    print("  这是 Mind+「手动编辑」代码模式没有加载扩展库路径造成的。")
    print("  请任选一种方法：")
    print("  1) 在 Mind+ 弹出的「缺少依赖库」提示里点【是】，")
    print("     在库管理里安装/加载「HUSKYLENS 2」扩展库后重新运行；")
    print("  2) 左下角【扩展】-> 模块扩展 -> 搜索「HuskyLens 2」")
    print("     -> 下载并加载，再重新运行；")
    print("  3) 若积木模式能正常运行，把自动生成代码开头的")
    print("     sys.path.append(\"/root/mindplus2/.lib/thirdExtension/xxx\")")
    print("     一行复制到本文件顶部再运行。")
    print("=" * 64)
    raise SystemExit(1)


def _find_husky_class(module):
    """自动识别库里二哈的 I2C 类名（兼容不同版本写法）。"""
    for _n in dir(module):
        if "husk" in _n.lower() and "i2c" in _n.lower() \
                and isinstance(getattr(module, _n), type):
            return getattr(module, _n)
    for _n in dir(module):
        if "husk" in _n.lower() and isinstance(getattr(module, _n), type):
            return getattr(module, _n)
    return None


_HUSKY_I2C_CLASS = _find_husky_class(_hl)
_ALGO_FACE = getattr(_hl, "ALGORITHM_FACE_RECOGNITION", 1)

if _HUSKY_I2C_CLASS is None:
    print("=" * 64)
    print("✗ dfrobot_huskylensv2 已导入，但没找到二哈的 I2C 类！")
    print("  模块文件:", getattr(_hl, "__file__", "未知"))
    print("  模块公开名字:", [n for n in dir(_hl) if not n.startswith("_")])
    print("  请把上面两行信息发给我，我据此修正。")
    print("=" * 64)
    raise SystemExit(1)

# 绑定成后面代码里用到的名字，保持其余代码不变
HuskylensV2_I2C = _HUSKY_I2C_CLASS
ALGORITHM_FACE_RECOGNITION = _ALGO_FACE

# ============================ 配置 ============================
NAME_RECORD_SECONDS  = 3       # 录“姓名”时长（秒）
NOTE_RECORD_SECONDS  = 5       # 录“备注”时长（秒）
WAIT_BEFORE_RECORD   = 3       # 按下 A 键后倒计时秒数
BUTTON_TIMEOUT       = 15      # 等待按键确认的超时（秒）
GREET_COOLDOWN       = 8       # 熟人重复播报的冷却时间（秒）

# ---- 语音合成（TTS）----
# 默认用微软 Edge 神经网络音色（免费、接近豆包的自然人声，需联网 + pip install edge-tts）
TTS_VOICE = "zh-CN-XiaoxiaoNeural"   # 晓晓女声；男声可换 "zh-CN-YunxiNeural"
TTS_RATE  = "+0%"                     # 语速：+10% 更快 / -10% 更慢

# ---- 音量 ----
VOLUME_PERCENT = 70                   # 输出音量（%），通过 amixer 设置

DB_PATH    = "/root/face_system_offline/"
VOICE_PATH = os.path.join(DB_PATH, "voices")
INFO_FILE  = os.path.join(DB_PATH, "face_info.json")

# 若 /root 不可写，回退到脚本所在目录（兼容不同运行环境）
try:
    os.makedirs(VOICE_PATH, exist_ok=True)
except OSError:
    DB_PATH    = os.path.join(os.path.dirname(os.path.abspath(__file__)), "face_system_offline")
    VOICE_PATH = os.path.join(DB_PATH, "voices")
    INFO_FILE  = os.path.join(DB_PATH, "face_info.json")
    os.makedirs(VOICE_PATH, exist_ok=True)

# 离线语音包目录：存放预生成的播报 mp3，运行时纯本地播放
TTS_PACK_DIR = os.path.join(DB_PATH, "tts_pack")
os.makedirs(TTS_PACK_DIR, exist_ok=True)


# ---- 离线语音包：提示语句列表 + 自动生成 ----
def _build_prompt_list():
    """所有需要播报的语句（固定句 + 编号/次数）。"""
    fixed = [
        "系统启动",
        "三秒后开始录音，请说出此人的姓名",
        "录音失败，请重试",
        "姓名是",
        "对吗",
        "重新录入",
        "三秒后开始录音，请说出备注信息",
        "姓名",
        "备注",
        "确认保存吗",
        "已取消",
        "保存成功",
        "已跳过",
        "这是熟人",
        "系统关闭",
        # 倒计时语音
        "3", "2", "1", "开始",
        # A/B 按键提示语音
        "按A键确认，按B键再录一遍",
        "按A键保存，按B键取消",
        "按A键学习，按B键跳过",
    ]
    texts = list(fixed)
    for i in range(1, 31):
        texts.append(f"检测到新面孔，编号{i}，是否学习人脸")
    return texts


def _tts_filename(text):
    return os.path.join(TTS_PACK_DIR,
                        hashlib.md5(text.encode("utf-8")).hexdigest() + ".mp3")


def _voice_pack_ready():
    for t in _build_prompt_list():
        if not os.path.exists(_tts_filename(t)):
            return False
    return True


def _generate_voice_pack():
    missing = [t for t in _build_prompt_list() if not os.path.exists(_tts_filename(t))]
    if not missing:
        return
    print(f"生成/补齐离线语音包（缺 {len(missing)} 条，请稍候）...")
    ok = 0
    for t in missing:
        try:
            subprocess.run(
                ["edge-tts", "--voice", TTS_VOICE, "--rate", TTS_RATE,
                 "--text", t, "--write-media", _tts_filename(t)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=60, check=True,
            )
            ok += 1
        except FileNotFoundError:
            print("  未安装 edge-tts！")
            print("  执行: pip install -i https://pypi.tuna.tsinghua.edu.cn/simple edge-tts")
            print("  然后重新运行本程序，会自动补齐语音包。")
            break
        except Exception as e:
            print(f"  生成中断: {e}（已生成 {ok}/{len(missing)} 条）")
            print("  请检查网络后重新运行本程序，会自动续生成。")
            break
    print(f"离线语音包补齐完成：{ok}/{len(missing)} 条")

# ============================ 初始化 ============================
print("=" * 70)
print("人脸识别助记系统 v4.0（二哈识图2代 + 行空板M10）")
print("=" * 70)

Board().begin()          # 初始化 pinpong 协处理器（含 I2C）
gui = GUI()              # 行空板屏幕
audio_engine = Audio()   # 行空板音频（录音/播放）

# 设置输出音量（USB 音响走 ALSA；Master/Speaker/PCM 按实际声卡自动命中）
for _ctrl in ("Master", "Speaker", "PCM"):
    subprocess.run(["amixer", "sset", _ctrl, f"{VOLUME_PERCENT}%"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(f"✓ 输出音量已设为 {VOLUME_PERCENT}%")


# ============================ 二哈识图2代连接 ============================
def connect_huskylens():
    """通过 I2C 连接二哈识图2代，并切换到人脸识别算法。"""
    for i in range(5):
        try:
            husky = HuskylensV2_I2C()          # I2C 通信（库内默认地址 0x50）
            ok = husky.knock()                  # 握手确认
            if ok is False:
                raise RuntimeError("knock 无响应")
            husky.switchAlgorithm(ALGORITHM_FACE_RECOGNITION)   # 切换人脸识别
            time.sleep(0.5)
            print("✓ 二哈识图2代连接成功（I2C）")
            return husky
        except Exception as e:
            print(f"  连接失败第{i + 1}次: {e}，重试...")
            time.sleep(1)
    return None


huskylens = connect_huskylens()
if not huskylens:
    print("✗ 二哈识图2代连接失败，请检查 I2C 接线与独立供电。")
    raise SystemExit(1)


# ============================ 音频 + 按键 ============================
class Assistant:
    """封装：语音合成(edge-tts)、录音、播放、提示音、按键确认。"""

    def speak(self, text):
        """播报优先级：本地语音包 > edge-tts 在线 > espeak 兜底。"""
        print(f"[TTS] {text}")
        # 1) 本地语音包（纯离线，音质 = 生成时选定的音色）
        f = _tts_filename(text)
        if os.path.exists(f):
            try:
                audio_engine.play(f)
                return
            except Exception as e:
                print(f"  [语音包播放失败] {e}")
        # 2) edge-tts 在线合成
        if self._edge_speak(text):
            return
        # 3) espeak 兜底
        self._espeak(text)

    def _edge_speak(self, text):
        """用 Edge 神经网络语音合成并播放（需联网 + pip install edge-tts）。"""
        tmp_mp3 = "/tmp/face_system_tts.mp3"
        try:
            subprocess.run(
                ["edge-tts", "--voice", TTS_VOICE, "--rate", TTS_RATE,
                 "--text", text, "--write-media", tmp_mp3],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=30, check=True,
            )
            if os.path.exists(tmp_mp3) and os.path.getsize(tmp_mp3) > 0:
                audio_engine.play(tmp_mp3)          # 从 USB 音响播出
                return True
        except Exception as e:
            print(f"  [edge-tts 失败，降级 espeak] {e}")
        return False

    def _espeak(self, text):
        """离线机械音兜底；espeak 也缺失时仅打印。"""
        for cmd in (["espeak", "-v", "zh", "-s", "150", text],
                    ["espeak-ng", "-v", "zh", "-s", "150", text]):
            try:
                subprocess.run(cmd, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=10)
                break
            except FileNotFoundError:
                continue          # 尝试下一个命令
            except Exception:
                break             # 命令存在但执行出错，不再重试
        time.sleep(0.2)

    def beep(self):
        """短促提示音（板载蜂鸣器），失败不影响流程。"""
        try:
            buzzer.pitch(1000, 1)
        except Exception:
            pass

    def countdown(self, n=WAIT_BEFORE_RECORD):
        """倒计时语音提示（报 3、2、1、开始，代替蜂鸣器）。"""
        for i in range(n, 0, -1):
            print(f"{i}...", end="", flush=True)
            self.speak(str(i))
            time.sleep(0.6)
        print("开始!")
        self.speak("开始")
        time.sleep(0.2)

    def record(self, filename, seconds):
        """用行空板麦克风录音。成功返回 True。"""
        try:
            audio_engine.record(filename, seconds)   # 阻塞式录音
            return os.path.exists(filename)
        except Exception as e:
            print(f"[录音失败] {e}")
            return False

    def play(self, filename):
        """播放语音文件（wav）。"""
        if not os.path.exists(filename):
            print(f"✗ 文件不存在: {filename}")
            return
        print(f"[播放] {filename}")
        try:
            audio_engine.play(filename)              # 阻塞式播放
        except Exception as e:
            print(f"[播放失败] {e}")

    def wait_for_button(self, prompt="", timeout=BUTTON_TIMEOUT):
        """等待行空板按键：A=确认(True)  B=取消(False)。超时默认取消。"""
        if prompt:
            print(f">>> {prompt}")
            self.speak(prompt)          # 语音播报 A/B 按键提示
        start = time.time()
        while time.time() - start < timeout:
            if button_a.is_pressed():
                self.beep()
                time.sleep(0.3)
                print("✓ A键: 确认")
                return True
            if button_b.is_pressed():
                self.beep()
                time.sleep(0.3)
                print("✗ B键: 取消")
                return False
            time.sleep(0.05)
        print("⚠ 超时，默认取消")
        return False


asst = Assistant()

# ---- 语音包检查：缺失就自动生成（一次性），就绪后播报为本地快速播放 ----
if _voice_pack_ready():
    print("✓ 离线语音包已就绪，播报为本地快速播放")
else:
    _generate_voice_pack()


# ============================ 人脸数据库 ============================
class FaceDB:
    """本地 JSON 数据库：记录每个人脸 ID 对应的语音文件名。"""

    def __init__(self):
        self.file = INFO_FILE
        self.data = self.load()

    def load(self):
        if os.path.exists(self.file):
            try:
                with open(self.file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def save(self):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)

    def add_face(self, fid):
        self.data[str(fid)] = {
            "name_file": f"face_{fid}_name.wav",
            "note_file": f"face_{fid}_note.wav",
            "created": time.strftime("%Y-%m-%d %H:%M:%S"),
            "count": 0,
        }
        self.save()

    def has_info(self, fid):
        """该 ID 是否已完整录入姓名+备注语音。"""
        info = self.data.get(str(fid))
        if not info:
            return False
        return (os.path.exists(os.path.join(VOICE_PATH, info["name_file"])) and
                os.path.exists(os.path.join(VOICE_PATH, info["note_file"])))

    def inc_count(self, fid):
        if str(fid) in self.data:
            self.data[str(fid)]["count"] = self.data[str(fid)].get("count", 0) + 1
            self.save()
            return self.data[str(fid)]["count"]
        return 0


db = FaceDB()


# ============================ GUI 界面 ============================
gui.clear()
gui.draw_text(x=120, y=10,  text="人脸识别助记系统", font_size=18, color="blue",  origin="center")
gui.draw_text(x=120, y=40,  text="二哈识图2代 + M10", font_size=10, color="gray", origin="center")
status  = gui.draw_text(x=120, y=70,  text="就绪",       font_size=14, color="green",  origin="center")
face_id = gui.draw_text(x=120, y=110, text="等待识别...", font_size=22, color="black",  origin="center")
info    = gui.draw_text(x=120, y=160, text="",           font_size=13, color="blue",   origin="center")
hint    = gui.draw_text(x=120, y=210, text="A=是  B=否", font_size=12, color="red",    origin="center")
stats   = gui.draw_text(x=120, y=260, text=f"已录入: {len(db.data)} 人",
                        font_size=11, color="purple", origin="center")
gui.draw_text(x=120, y=290, text="听到倒计时后再说话", font_size=10, color="orange", origin="center")


# ============================ 核心功能 ============================
def read_face_state():
    """
    读取二哈识图2代当前画面。
    返回 (是否有人脸, 人脸ID)。未学习的人脸 ID 为 0。
    """
    try:
        huskylens.getResult(ALGORITHM_FACE_RECOGNITION)
        if not huskylens.available(ALGORITHM_FACE_RECOGNITION):
            return False, 0
        num = huskylens.getCachedResultNum(ALGORITHM_FACE_RECOGNITION)
        if num <= 0:
            return False, 0
        # 优先取画面中心的人脸
        center = huskylens.getCachedCenterResult(ALGORITHM_FACE_RECOGNITION)
        if center is not None:
            cid = int(getattr(center, "ID", 0) or 0)
            if cid > 0:
                return True, cid
        # 中心人脸未学习时，找画面中第一张已学习的人脸
        for i in range(int(num)):
            r = huskylens.getCachedResultByIndex(ALGORITHM_FACE_RECOGNITION, i)
            if r is not None:
                rid = int(getattr(r, "ID", 0) or 0)
                if rid > 0:
                    return True, rid
        return True, 0          # 有人脸，但都未学习
    except Exception:
        return False, 0


def record_face_info(cur_id):
    """录入某个人脸 ID 的姓名与备注语音。"""
    print(f"\n>>> 录入 ID {cur_id}")

    # ---- 录姓名 ----
    status.config(text="录入姓名", color="blue")
    hint.config(text="听到提示后说话", color="red")
    asst.speak("三秒后开始录音，请说出此人的姓名")
    asst.countdown(WAIT_BEFORE_RECORD)

    name_file = os.path.join(VOICE_PATH, f"face_{cur_id}_name.wav")
    if not asst.record(name_file, NAME_RECORD_SECONDS):
        asst.speak("录音失败，请重试")
        return False

    asst.speak("姓名是")
    asst.play(name_file)
    asst.speak("对吗")
    hint.config(text="A=对  B=重录", color="red")
    if not asst.wait_for_button("按A键确认，按B键再录一遍"):
        if os.path.exists(name_file):
            os.remove(name_file)
        asst.speak("重新录入")
        return record_face_info(cur_id)

    # ---- 录备注 ----
    status.config(text="录入备注", color="blue")
    hint.config(text="听到提示后说话", color="red")
    asst.speak("三秒后开始录音，请说出备注信息")
    asst.countdown(WAIT_BEFORE_RECORD)

    note_file = os.path.join(VOICE_PATH, f"face_{cur_id}_note.wav")
    if not asst.record(note_file, NOTE_RECORD_SECONDS):
        asst.speak("录音失败，请重试")
        if os.path.exists(name_file):
            os.remove(name_file)
        return False

    # ---- 最终确认 ----
    asst.speak("姓名")
    asst.play(name_file)
    asst.speak("备注")
    asst.play(note_file)
    asst.speak("确认保存吗")
    hint.config(text="A=保存  B=取消", color="red")
    if not asst.wait_for_button("按A键保存，按B键取消"):
        for f in (name_file, note_file):
            if os.path.exists(f):
                os.remove(f)
        asst.speak("已取消")
        hint.config(text="A=是  B=否")
        return False

    db.add_face(cur_id)
    asst.speak("保存成功")
    status.config(text="✓ 录入成功", color="green")
    hint.config(text="A=是  B=否")
    stats.config(text=f"已录入: {len(db.data)} 人")
    print(f"✓ ID {cur_id} 录入完成")
    return True


def handle_new_face(cur_id):
    """检测到新学的人脸 ID（尚未录入信息）：询问是否学习/录入。"""
    print(f"\n>>> 新面孔 ID {cur_id}")
    status.config(text=f"新面孔 ID{cur_id}", color="orange")
    face_id.config(text=f"ID: {cur_id}", color="orange")
    hint.config(text="A=学习  B=跳过", color="red")

    asst.speak(f"检测到新面孔，编号{cur_id}，是否学习人脸")
    if asst.wait_for_button("按A键学习，按B键跳过"):
        return record_face_info(cur_id)
    asst.speak("已跳过")
    status.config(text="已跳过", color="gray")
    hint.config(text="A=是  B=否")
    return False


def greet_familiar_face(cur_id):
    """播报已录入的熟人信息（不记录、不播报见面次数）。"""
    info_data = db.data.get(str(cur_id))
    if not info_data:
        return
    print(f"\n>>> 熟人 ID {cur_id}")

    status.config(text="✓ 熟人", color="green")
    face_id.config(text=f"ID: {cur_id}", color="green")

    asst.speak("这是熟人")
    asst.play(os.path.join(VOICE_PATH, info_data["name_file"]))
    asst.play(os.path.join(VOICE_PATH, info_data["note_file"]))

    info.config(text="已识别", color="blue")


# ============================ 主循环 ============================
print("\n系统启动！")
print("  A键 = 确认/是    B键 = 取消/否")
print("  录语音时请听到倒计时结束后再说话")
asst.speak("系统启动")
asst.beep()

last_face_id  = 0
last_greet_ts = 0.0

try:
    while True:
        has_face, cur_id = read_face_state()

        if has_face and cur_id > 0:
            # ---- 已学习的人脸 ----
            if db.has_info(cur_id):
                # 熟人：播报（同一个人不反复播报，冷却后再播）
                if cur_id != last_face_id or (time.time() - last_greet_ts) > GREET_COOLDOWN:
                    greet_familiar_face(cur_id)
                    last_face_id  = cur_id
                    last_greet_ts = time.time()
                else:
                    status.config(text="熟人(已播报)", color="green")
            else:
                # 新学的人脸，尚未录入信息
                if cur_id != last_face_id:
                    handle_new_face(cur_id)
                    last_face_id = cur_id

        elif has_face:
            # ---- 有人脸但未学习（ID=0）----
            face_id.config(text="人脸(未学习)", color="orange")
            status.config(text="请在二哈上按A键学习", color="orange")
            info.config(text="")
            last_face_id = 0

        else:
            # ---- 无人脸 ----
            face_id.config(text="等待识别...", color="gray")
            status.config(text="扫描中...", color="gray")
            info.config(text="")
            last_face_id = 0

        time.sleep(0.15)

except KeyboardInterrupt:
    print("\n程序退出")
    asst.speak("系统关闭")

except Exception as e:
    print(f"\n✗ 异常: {e}")
    import traceback
    traceback.print_exc()