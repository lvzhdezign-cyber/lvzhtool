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
PACKS_DIR = BASE_DIR / "packs"
CONFIG_PATH = BASE_DIR / "lvzh_config.json"


@dataclass
class DeviceInfo:
    connected: bool = False
    model: str = "Не подключён"
    ios_version: str = "—"
    udid: str = ""


def make_lvzh_logo(size: int = 52) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)

    # Зимний круг-бейдж
    p.setBrush(QColor("#134E4A"))
    p.setPen(QPen(QColor("#FDE68A"), 2))
    p.drawEllipse(3, 3, size - 6, size - 6)

    # Маленькая снежинка/звезда сверху
    p.setPen(QPen(QColor("#FCA5A5"), 2))
    cx = size // 2
    p.drawLine(cx, 7, cx, 14)
    p.drawLine(cx - 3, 10, cx + 3, 10)

    # Монограмма LVZH
    p.setPen(QColor("#FFFBEB"))
    f = QFont("Segoe UI", 12, QFont.Black)
    p.setFont(f)
    p.drawText(pm.rect().adjusted(0, 8, 0, 0), Qt.AlignCenter, "LV")
    p.end()
    return pm


def detect_ios_device() -> DeviceInfo:
    exe = shutil.which("pymobiledevice3")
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


class NuggetRunner(QThread):
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(int)

    def __init__(self, nugget_path: str, pack_path: str, extra_args: list[str]):
        super().__init__()
        self.nugget_path = nugget_path.strip()
        self.pack_path = pack_path.strip()
        self.extra_args = extra_args

    def run(self):
        if not self.nugget_path:
            self.log_signal.emit("[ERR] Сначала выбери файл Nugget.exe или main.py.")
            self.finished_signal.emit(1)
            return

        target = Path(self.nugget_path)
        if not target.exists() or not target.is_file():
            self.log_signal.emit(f"[ERR] Некорректный путь к файлу: {target}")
            self.finished_signal.emit(1)
            return

        cmd = [sys.executable, str(target)] if target.suffix.lower() == ".py" else [str(target)]
        if self.pack_path:
            cmd += ["--pack", self.pack_path]
        cmd += self.extra_args

        self.log_signal.emit(f"[RUN] {' '.join(cmd)}")
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                self.log_signal.emit(line.rstrip())
            code = proc.wait()
            self.finished_signal.emit(code)
        except PermissionError:
            self.log_signal.emit("[ERR] WinError 5: нет прав на запуск файла.")
            self.finished_signal.emit(5)
        except Exception as exc:
            self.log_signal.emit(f"[ERR] Ошибка запуска: {exc}")
            self.finished_signal.emit(1)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("lvzhtool • Winter Nugget Edition")
        self.resize(980, 650)
        self.worker = None
        self.device = DeviceInfo()
        PACKS_DIR.mkdir(parents=True, exist_ok=True)

        self._apply_winter_style()
        self._build_ui()
        self._load_config()
        self.rescan_device()

    def _apply_winter_style(self):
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
            QLabel#brandTitle {
                font-size: 20px;
                font-weight: 900;
                color: #FEF3C7;
            }
            QLabel#brandSub {
                font-size: 12px;
                font-weight: 700;
                color: #6EE7B7;
            }
            QLabel#deviceBadge {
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
            QPushButton#secondary {
                background-color: #1E3A4C;
                border: 1px solid #3B6E8C;
            }
            QPushButton#secondary:hover { background-color: #274C63; }
            QTabWidget::pane {
                border: 1px solid #23464A;
                border-radius: 10px;
                background-color: #122427;
            }
            QTabBar::tab {
                background-color: #0E1D20;
                color: #CBD5E1;
                padding: 9px 16px;
                font-weight: 800;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                margin-right: 4px;
            }
            QTabBar::tab:selected {
                background-color: #991B1B;
                color: #FEF3C7;
            }
            QCheckBox {
                font-weight: 700;
                padding: 4px 0;
            }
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

        # Шапка с логотипом и статусом iPhone
        header = QFrame()
        header.setObjectName("header")
        hlay = QHBoxLayout(header)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(make_lvzh_logo(54))
        hlay.addWidget(logo_lbl)

        title_col = QVBoxLayout()
        t = QLabel("LVZHTOOL • WINTER EDITION")
        t.setObjectName("brandTitle")
        s = QLabel("🎄 Обои PosterBoard • Твики UI • Обёртка над Nugget")
        s.setObjectName("brandSub")
        title_col.addWidget(t)
        title_col.addWidget(s)
        hlay.addLayout(title_col)
        hlay.addStretch()

        self.device_badge = QLabel("iPhone: проверка...")
        self.device_badge.setObjectName("deviceBadge")
        hlay.addWidget(self.device_badge)

        btn_rescan = QPushButton("Обновить USB")
        btn_rescan.setObjectName("secondary")
        btn_rescan.clicked.connect(self.rescan_device)
        hlay.addWidget(btn_rescan)
        lay.addWidget(header)

        # Пути к Nugget и паку
        paths = QFrame()
        paths.setObjectName("card")
        play = QVBoxLayout(paths)

        r1 = QHBoxLayout()
        self.nugget_edit = QLineEdit()
        self.nugget_edit.setPlaceholderText("Путь к Nugget.exe или main.py")
        b1 = QPushButton("Выбрать Nugget")
        b1.setObjectName("secondary")
        b1.clicked.connect(self.pick_nugget)
        r1.addWidget(self.nugget_edit)
        r1.addWidget(b1)
        play.addLayout(r1)

        r2 = QHBoxLayout()
        self.pack_edit = QLineEdit()
        self.pack_edit.setPlaceholderText("Папка с паком обоев / твиков")
        b2 = QPushButton("Выбрать пак")
        b2.setObjectName("secondary")
        b2.clicked.connect(self.pick_pack)
        r2.addWidget(self.pack_edit)
        r2.addWidget(b2)
        play.addLayout(r2)
        lay.addWidget(paths)

        # Вкладки
        self.tabs = QTabWidget()
        self.tabs.addTab(self._tab_nugget_tweaks(), "❄️ Nugget Tweaks")
        self.tabs.addTab(self._tab_lockscreen_info(), "🔒 Passcode (Info)")
        self.tabs.addTab(self._tab_console(), "📜 Console")
        lay.addWidget(self.tabs, stretch=1)

        # Кнопка запуска
        bottom = QHBoxLayout()
        self.btn_run = QPushButton("☃️ Запустить выбранный профиль в Nugget")
        self.btn_run.clicked.connect(self.run_nugget)
        bottom.addWidget(self.btn_run)
        lay.addLayout(bottom)

        self.setCentralWidget(root)

    def _tab_nugget_tweaks(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)

        c1 = QFrame()
        c1.setObjectName("card")
        l1 = QVBoxLayout(c1)
        l1.addWidget(QLabel("<b>PosterBoard & Обои</b>"))
        self.tweaks = {
            "posterboard_wallpapers": QCheckBox("Живые / анимированные обои (PosterBoard)"),
            "dynamic_island": QCheckBox("Dynamic Island UI флаги"),
            "aod_tweaks": QCheckBox("Always-On Display опции"),
            "boot_chime": QCheckBox("Boot Chime"),
            "carrier_text": QCheckBox("Кастомный текст оператора"),
            "gestalt_flags": QCheckBox("MobileGestalt (только поддерживаемые iOS)"),
        }
        for cb in self.tweaks.values():
            l1.addWidget(cb)
        l1.addStretch()

        lay.addWidget(c1)
        return w

    def _tab_lockscreen_info(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        title = QLabel("<b>Кастомный код-пароль экрана</b>")
        title.setStyleSheet("font-size: 16px; color: #FCA5A5;")
        cl.addWidget(title)
        desc = QLabel(
            "Запись или замена код-пароля iPhone по USB с ПК не поддерживается ни в Nugget, "
            "ни в lvzhtool — пароль защищён на уровне Secure Enclave."
        )
        desc.setWordWrap(True)
        cl.addWidget(desc)
        dummy_btn = QPushButton("Заблокировано системой iOS")
        dummy_btn.setEnabled(False)
        cl.addWidget(dummy_btn)
        cl.addStretch()
        lay.addWidget(card)
        return w

    def _tab_console(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.console = QTextEdit()
        self.console.setReadOnly(True)
        lay.addWidget(self.console)
        return w

    def log(self, msg: str):
        self.console.append(f"{time.strftime('[%H:%M:%S]')} {msg}")

    def rescan_device(self):
        self.device = detect_ios_device()
        if self.device.connected:
            self.device_badge.setText(f"📱 {self.device.model} • iOS {self.device.ios_version}")
            self.log(f"[USB] Найден {self.device.model}, iOS {self.device.ios_version}")
        else:
            self.device_badge.setText(f"📱 {self.device.model} • iOS {self.device.ios_version}")
            self.log(f"[USB] {self.device.model}")

    def pick_nugget(self):
        p, _ = QFileDialog.getOpenFileName(self, "Выбрать Nugget", "", "Executables / Python (*.exe *.py)")
        if p:
            self.nugget_edit.setText(p)
            self._save_config()

    def pick_pack(self):
        p = QFileDialog.getExistingDirectory(self, "Выбрать папку пака", str(PACKS_DIR))
        if p:
            self.pack_edit.setText(p)
            self._save_config()

    def _save_config(self):
        data = {
            "nugget": self.nugget_edit.text().strip(),
            "pack": self.pack_edit.text().strip(),
        }
        CONFIG_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def _load_config(self):
        if not CONFIG_PATH.exists():
            return
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            self.nugget_edit.setText(data.get("nugget", ""))
            self.pack_edit.setText(data.get("pack", ""))
        except Exception:
            pass

    def run_nugget(self):
        if self.worker and self.worker.isRunning():
            self.log("[WARN] Процесс уже выполняется.")
            return
        self._save_config()
        selected = [k for k, cb in self.tweaks.items() if cb.isChecked()]
        extra_args = []
        if selected:
            extra_args += ["--tweaks", ",".join(selected)]

        self.btn_run.setEnabled(False)
        self.tabs.setCurrentIndex(2)
        self.worker = NuggetRunner(self.nugget_edit.text(), self.pack_edit.text(), extra_args)
        self.worker.log_signal.connect(self.log)
        self.worker.finished_signal.connect(self._on_done)
        self.worker.start()

    def _on_done(self, code: int):
        self.btn_run.setEnabled(True)
        self.log(f"[DONE] Код завершения: {code}")


if __name__ == "__main__":
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec_())
