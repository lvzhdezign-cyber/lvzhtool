import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

BASE_DIR = Path(__file__).resolve().parent
STAGED_DIR = BASE_DIR / "staged_wallpapers"


@dataclass
class DeviceInfo:
    connected: bool = False
    model: str = "Не подключён"
    ios_version: str = "—"
    udid: str = ""


def make_lvzh_logo(size: int = 54) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)

    p.setBrush(QColor("#134E4A"))
    p.setPen(QPen(QColor("#FDE68A"), 2))
    p.drawEllipse(3, 3, size - 6, size - 6)

    p.setPen(QPen(QColor("#FCA5A5"), 2))
    cx = size // 2
    p.drawLine(cx, 7, cx, 14)
    p.drawLine(cx - 3, 10, cx + 3, 10)

    p.setPen(QColor("#FFFBEB"))
    p.setFont(QFont("Segoe UI", 12, QFont.Black))
    p.drawText(pm.rect().adjusted(0, 8, 0, 0), Qt.AlignCenter, "LV")
    p.end()
    return pm


def find_pmd3() -> str | None:
    exe = shutil.which("pymobiledevice3")
    if exe:
        return exe
    candidate = Path(sys.executable).resolve().parent / "Scripts" / "pymobiledevice3.exe"
    return str(candidate) if candidate.exists() else None


def detect_ios_device() -> DeviceInfo:
    exe = find_pmd3()
    if not exe:
        return DeviceInfo(connected=False, model="Нет pymobiledevice3", ios_version="—")

    try:
        res = subprocess.run([exe, "usbmux", "list"], capture_output=True, text=True, timeout=8)
        if res.returncode != 0 or not res.stdout.strip():
            return DeviceInfo()
        items = json.loads(res.stdout)
        if not isinstance(items, list) or not items:
            return DeviceInfo()

        first = items[0]
        props = first.get("Properties", first)
        udid = str(props.get("SerialNumber") or first.get("UniqueDeviceID") or "")
        model = str(props.get("ProductType") or "iPhone")

        ios_ver = "—"
        info_res = subprocess.run([exe, "lockdown", "info"], capture_output=True, text=True, timeout=10)
        if info_res.returncode == 0 and info_res.stdout.strip():
            try:
                info_json = json.loads(info_res.stdout)
                ios_ver = str(info_json.get("ProductVersion") or "—")
                model = str(info_json.get("ProductType") or model)
            except Exception:
                for line in info_res.stdout.splitlines():
                    if "ProductVersion" in line:
                        ios_ver = line.split(":", 1)[-1].strip()
                        break

        return DeviceInfo(connected=True, model=model, ios_version=ios_ver, udid=udid)
    except Exception:
        return DeviceInfo()


class DeviceWorker(QThread):
    log_signal = pyqtSignal(str)
    done_signal = pyqtSignal()

    def __init__(self, mode: str, wallpaper_path: str = "", options: dict | None = None):
        super().__init__()
        self.mode = mode
        self.wallpaper_path = wallpaper_path.strip()
        self.options = options or {}

    def run(self):
        exe = find_pmd3()
        STAGED_DIR.mkdir(parents=True, exist_ok=True)

        if self.mode == "stage":
            src = Path(self.wallpaper_path)
            if not src.exists() or not src.is_file():
                self.log_signal.emit("[ERR] Выбери существующий файл обоев.")
                self.done_signal.emit()
                return
            stamp = time.strftime("%Y%m%d_%H%M%S")
            dst = STAGED_DIR / f"wall_{stamp}{src.suffix.lower()}"
            shutil.copy2(src, dst)
            manifest = {
                "timestamp": stamp,
                "source": str(src),
                "staged_file": str(dst),
                "options": self.options,
            }
            (STAGED_DIR / f"manifest_{stamp}.json").write_text(
                json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            self.log_signal.emit(f"[OK] Пак подготовлен локально: {dst.name}")
            self.log_signal.emit("[WARN] Прямая запись обоев в iOS по USB не выполнена (ограничение ОС).")

        elif self.mode == "reboot":
            if not exe:
                self.log_signal.emit("[ERR] pymobiledevice3 не найден. Установи: pip install pymobiledevice3")
                self.done_signal.emit()
                return
            self.log_signal.emit("[RUN] Отправка команды перезагрузки iPhone...")
            res = subprocess.run([exe, "diagnostics", "restart"], capture_output=True, text=True, timeout=20)
            out = (res.stdout or res.stderr or "").strip()
            if res.returncode == 0:
                self.log_signal.emit(f"[OK] Перезагрузка запущена. {out}")
            else:
                self.log_signal.emit(f"[ERR] Ребут не прошёл ({res.returncode}): {out}")

        elif self.mode == "info":
            if not exe:
                self.log_signal.emit("[ERR] pymobiledevice3 не найден.")
                self.done_signal.emit()
                return
            res = subprocess.run([exe, "lockdown", "info"], capture_output=True, text=True, timeout=15)
            out = (res.stdout or res.stderr or "").strip()
            self.log_signal.emit(out if out else f"[INFO] Код {res.returncode}")

        self.done_signal.emit()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("lvzhtool • Winter Direct")
        self.resize(960, 620)
        self.worker = None
        self._apply_style()
        self._build_ui()
        self.rescan_device()

    def _apply_style(self):
        self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #0B1618;
                color: #F3F4F6;
                font-family: "Segoe UI", Arial, sans-serif;
                font-size: 13px;
            }
            QFrame#card, QFrame#header {
                background-color: #122427;
                border: 1px solid #23464A;
                border-radius: 12px;
            }
            QLabel#title { font-size: 20px; font-weight: 900; color: #FEF3C7; }
            QLabel#sub { font-size: 12px; font-weight: 700; color: #6EE7B7; }
            QLabel#badge {
                background-color: #1A3336;
                border: 1px solid #F59E0B;
                border-radius: 8px;
                padding: 8px 12px;
                font-weight: 800;
                color: #FDE68A;
            }
            QLineEdit {
                background-color: #0A1315;
                border: 1px solid #2B5459;
                border-radius: 8px;
                padding: 8px 10px;
                color: #FFFFFF;
                font-weight: 600;
            }
            QPushButton {
                background-color: #15803D;
                border: none;
                border-radius: 8px;
                padding: 9px 14px;
                font-weight: 800;
                color: #FFFFFF;
            }
            QPushButton:hover { background-color: #16A34A; }
            QPushButton:disabled { background-color: #27373A; color: #8A9BA0; }
            QPushButton#danger { background-color: #991B1B; }
            QPushButton#danger:hover { background-color: #B91C1C; }
            QPushButton#sec { background-color: #1E3A4C; }
            QTextEdit {
                background-color: #070E10;
                border: 1px solid #23464A;
                border-radius: 10px;
                padding: 8px;
                font-family: "Consolas", monospace;
                font-size: 12px;
                color: #A7F3D0;
            }
        """)

    def _build_ui(self):
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        header = QFrame()
        header.setObjectName("header")
        hlay = QHBoxLayout(header)

        logo = QLabel()
        logo.setPixmap(make_lvzh_logo(54))
        hlay.addWidget(logo)

        tcol = QVBoxLayout()
        t = QLabel("LVZHTOOL • DIRECT iOS")
        t.setObjectName("title")
        s = QLabel("🎄 Без Nugget • Реальный ребут USB • Локальная подготовка паков")
        s.setObjectName("sub")
        tcol.addWidget(t)
        tcol.addWidget(s)
        hlay.addLayout(tcol)
        hlay.addStretch()

        self.badge = QLabel("📱 Проверка...")
        self.badge.setObjectName("badge")
        hlay.addWidget(self.badge)

        btn_scan = QPushButton("Обновить USB")
        btn_scan.setObjectName("sec")
        btn_scan.clicked.connect(self.rescan_device)
        hlay.addWidget(btn_scan)
        lay.addWidget(header)

        pick_card = QFrame()
        pick_card.setObjectName("card")
        play = QHBoxLayout(pick_card)
        self.wall_edit = QLineEdit()
        self.wall_edit.setPlaceholderText("Выбери картинку обоев (.png / .jpg) для локального манифеста")
        btn_file = QPushButton("Файл...")
        btn_file.setObjectName("sec")
        btn_file.clicked.connect(self.pick_wallpaper)
        play.addWidget(self.wall_edit)
        play.addWidget(btn_file)
        lay.addWidget(pick_card)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._tab_actions(), "❄️ Действия")
        self.tabs.addTab(self._tab_locked(), "🔒 Пароль (блок)")
        lay.addWidget(self.tabs)

        btns = QHBoxLayout()
        btn_info = QPushButton("Прочитать iPhone Info")
        btn_info.setObjectName("sec")
        btn_info.clicked.connect(lambda: self._start("info"))

        btn_stage = QPushButton("Подготовить пак локально")
        btn_stage.clicked.connect(lambda: self._start("stage"))

        btn_reboot = QPushButton("🔄 Перезагрузить iPhone")
        btn_reboot.setObjectName("danger")
        btn_reboot.clicked.connect(lambda: self._start("reboot"))

        self.action_btns = [btn_info, btn_stage, btn_reboot]
        for b in self.action_btns:
            btns.addWidget(b)
        lay.addLayout(btns)

        self.console = QTextEdit()
        self.console.setReadOnly(True)
        lay.addWidget(self.console, stretch=1)

        self.setCentralWidget(root)

    def _tab_actions(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.chk_lock = QCheckBox("Отметить в манифесте: Lock Screen")
        self.chk_home = QCheckBox("Отметить в манифесте: Home Screen")
        self.chk_reboot_after = QCheckBox("Записать флаг перезагрузки в манифест")
        for c in (self.chk_lock, self.chk_home, self.chk_reboot_after):
            lay.addWidget(c)
        return w

    def _tab_locked(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lbl = QLabel("Смена код-пароля экрана iPhone по USB заблокирована аппаратно (Secure Enclave).")
        lbl.setWordWrap(True)
        btn = QPushButton("Недоступно")
        btn.setEnabled(False)
        lay.addWidget(lbl)
        lay.addWidget(btn)
        return w

    def log(self, msg: str):
        self.console.append(f"{time.strftime('[%H:%M:%S]')} {msg}")

    def pick_wallpaper(self):
        p, _ = QFileDialog.getOpenFileName(self, "Выбрать обои", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if p:
            self.wall_edit.setText(p)

    def rescan_device(self):
        dev = detect_ios_device()
        if dev.connected:
            self.badge.setText(f"📱 {dev.model} • iOS {dev.ios_version}")
            self.log(f"[USB] Подключён {dev.model}, iOS {dev.ios_version}")
        else:
            self.badge.setText(f"📱 {dev.model} • iOS {dev.ios_version}")
            self.log(f"[USB] {dev.model}")

    def _start(self, mode: str):
        if self.worker and self.worker.isRunning():
            self.log("[WARN] Команда уже выполняется.")
            return
        for b in self.action_btns:
            b.setEnabled(False)
        opts = {
            "lock_screen": self.chk_lock.isChecked(),
            "home_screen": self.chk_home.isChecked(),
            "reboot_flag": self.chk_reboot_after.isChecked(),
        }
        self.worker = DeviceWorker(mode, self.wall_edit.text(), opts)
        self.worker.log_signal.connect(self.log)
        self.worker.done_signal.connect(self._on_done)
        self.worker.start()

    def _on_done(self):
        for b in self.action_btns:
            b.setEnabled(True)


if __name__ == "__main__":
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec_())
