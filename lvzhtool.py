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
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

BASE_DIR = Path(__file__).resolve().parent
PACKS_DIR = BASE_DIR / "lvzh_packs"
CONFIG_PATH = BASE_DIR / "lvzh_config.json"


@dataclass
class DeviceInfo:
    connected: bool = False
    model: str = "Не подключён"
    ios_version: str = "—"
    udid: str = ""


def make_lvzh_logo(size: int = 56) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)

    # Ледяной градиент-круг
    p.setBrush(QColor("#1B2A4A"))
    p.setPen(QPen(QColor("#7DD3FC"), 2.5))
    p.drawEllipse(3, 3, size - 6, size - 6)

    # Зимняя искра
    p.setPen(QPen(QColor("#BAE6FD"), 2))
    cx = size // 2
    p.drawLine(cx, 6, cx, 13)
    p.drawLine(cx - 3, 10, cx + 3, 10)

    p.setPen(QColor("#F8FAFC"))
    p.setFont(QFont("Segoe UI", 14, QFont.Black))
    p.drawText(pm.rect().adjusted(0, 7, 0, 0), Qt.AlignCenter, "LV")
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
        return DeviceInfo(connected=False, model="pymobiledevice3 не установлен", ios_version="—")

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


class Worker(QThread):
    log_signal = pyqtSignal(str)
    done_signal = pyqtSignal()

    def __init__(self, mode: str, wall_path: str = "", preset: dict | None = None):
        super().__init__()
        self.mode = mode
        self.wall_path = wall_path.strip()
        self.preset = preset or {}

    def run(self):
        exe = find_pmd3()
        PACKS_DIR.mkdir(parents=True, exist_ok=True)

        if self.mode == "build_pack":
            src = Path(self.wall_path)
            if not src.exists() or not src.is_file():
                self.log_signal.emit("[ERR] Сначала выбери картинку обоев.")
                self.done_signal.emit()
                return
            stamp = time.strftime("%Y%m%d_%H%M%S")
            folder = PACKS_DIR / f"winter_pack_{stamp}"
            folder.mkdir(parents=True, exist_ok=True)
            dst = folder / f"wallpaper{src.suffix.lower()}"
            shutil.copy2(src, dst)

            pm = QPixmap(str(dst))
            dims = f"{pm.width()}x{pm.height()}" if not pm.isNull() else "unknown"
            manifest = {
                "created": stamp,
                "source": str(src),
                "wallpaper": dst.name,
                "resolution": dims,
                "preset": self.preset,
            }
            (folder / "manifest.json").write_text(
                json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            self.log_signal.emit(f"[OK] Пак собран: {folder.name} ({dims})")
            self.log_signal.emit("[INFO] Прямая запись в PosterBoard по USB не выполняется.")

        elif self.mode == "info":
            if not exe:
                self.log_signal.emit("[ERR] Нет pymobiledevice3. Для теста: pip install pymobiledevice3")
                self.done_signal.emit()
                return
            res = subprocess.run([exe, "lockdown", "info"], capture_output=True, text=True, timeout=15)
            out = (res.stdout or res.stderr or "").strip()
            self.log_signal.emit(out if out else f"[INFO] Код {res.returncode}")

        elif self.mode == "reboot":
            if not exe:
                self.log_signal.emit("[ERR] Ребут недоступен: не найден pymobiledevice3.")
                self.done_signal.emit()
                return
            self.log_signal.emit("[RUN] Отправка команды перезагрузки...")
            res = subprocess.run([exe, "diagnostics", "restart"], capture_output=True, text=True, timeout=20)
            out = (res.stdout or res.stderr or "").strip()
            if res.returncode == 0:
                self.log_signal.emit(f"[OK] Перезагрузка отправлена. {out}")
            else:
                self.log_signal.emit(f"[ERR] Ошибка ({res.returncode}): {out}")

        self.done_signal.emit()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LVZHTOOL • Frost Edition")
        self.resize(1060, 680)
        self.worker = None
        PACKS_DIR.mkdir(parents=True, exist_ok=True)
        self._apply_style()
        self._build_ui()
        self._load_config()
        self.rescan_device()

    def _apply_style(self):
        self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #0B1320;
                color: #E2E8F0;
                font-family: "Segoe UI", Arial, sans-serif;
                font-size: 13px;
            }
            QFrame#sidebar {
                background-color: #101C30;
                border-right: 1px solid #1E3A5F;
            }
            QFrame#card {
                background-color: #111F35;
                border: 1px solid #223D63;
                border-radius: 14px;
            }
            QLabel#h1 { font-size: 20px; font-weight: 900; color: #F8FAFC; }
            QLabel#sub { font-size: 12px; font-weight: 700; color: #7DD3FC; }
            QLabel#devBadge {
                background-color: #172A46;
                border: 1px solid #38BDF8;
                border-radius: 10px;
                padding: 8px 14px;
                font-weight: 800;
                color: #E0F2FE;
            }
            QListWidget#nav {
                background-color: transparent;
                border: none;
                font-weight: 800;
                font-size: 14px;
                outline: none;
            }
            QListWidget#nav::item {
                padding: 12px 14px;
                margin: 4px 8px;
                border-radius: 10px;
                color: #94A3B8;
            }
            QListWidget#nav::item:selected {
                background-color: #2563EB;
                color: #FFFFFF;
            }
            QLineEdit {
                background-color: #09101B;
                border: 1px solid #27456E;
                border-radius: 9px;
                padding: 9px 12px;
                color: #FFFFFF;
                font-weight: 600;
            }
            QPushButton {
                background-color: #0284C7;
                border: none;
                border-radius: 9px;
                padding: 10px 16px;
                font-weight: 800;
                color: #FFFFFF;
            }
            QPushButton:hover { background-color: #0EA5E9; }
            QPushButton:disabled { background-color: #1E293B; color: #64748B; }
            QPushButton#danger { background-color: #B91C1C; }
            QPushButton#danger:hover { background-color: #DC2626; }
            QCheckBox { font-weight: 700; padding: 5px 0; }
            QTextEdit {
                background-color: #070C14;
                border: 1px solid #1E3A5F;
                border-radius: 12px;
                padding: 10px;
                font-family: "Consolas", monospace;
                font-size: 12px;
                color: #BAE6FD;
            }
        """)

    def _build_ui(self):
        root = QWidget()
        main_lay = QHBoxLayout(root)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # Левый сайдбар как на второй фотке, но в зимнем стиле LVZH
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(235)
        slay = QVBoxLayout(sidebar)
        slay.setContentsMargins(10, 16, 10, 16)

        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(make_lvzh_logo(54))
        btxt = QVBoxLayout()
        t = QLabel("LVZHTOOL")
        t.setObjectName("h1")
        s = QLabel("❄️ Frost Edition")
        s.setObjectName("sub")
        btxt.addWidget(t)
        btxt.addWidget(s)
        brand.addWidget(logo)
        brand.addLayout(btxt)
        slay.addLayout(brand)
        slay.addSpacing(12)

        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        for label in [
            "🏠 Главная",
            "❄️ Обои и паки",
            "📱 Устройство USB",
            "🔒 Пароль (блок)",
            "📜 Консоль",
        ]:
            QListWidgetItem(label, self.nav)
        self.nav.setCurrentRow(0)
        self.nav.currentRowChanged.connect(self._on_nav)
        slay.addWidget(self.nav)
        slay.addStretch()

        main_lay.addWidget(sidebar)

        # Правая рабочая область
        right = QWidget()
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(16, 16, 16, 16)
        rlay.setSpacing(12)

        # Верхняя карточка устройства
        top_card = QFrame()
        top_card.setObjectName("card")
        tlay = QHBoxLayout(top_card)
        self.dev_badge = QLabel("📱 Проверка...")
        self.dev_badge.setObjectName("devBadge")
        tlay.addWidget(self.dev_badge)
        tlay.addStretch()

        btn_scan = QPushButton("Обновить USB")
        btn_scan.clicked.connect(self.rescan_device)
        tlay.addWidget(btn_scan)
        rlay.addWidget(top_card)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._page_home())
        self.pages.addWidget(self._page_wallpapers())
        self.pages.addWidget(self._page_device())
        self.pages.addWidget(self._page_locked())
        self.pages.addWidget(self._page_console())
        rlay.addWidget(self.pages, stretch=1)

        main_lay.addWidget(right, stretch=1)
        self.setCentralWidget(root)

    def _on_nav(self, idx: int):
        self.pages.setCurrentIndex(idx)

    def _page_home(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.addWidget(QLabel("<b>Зимний набор LVZH</b>"))
        lbl = QLabel(
            "• Сборка локальных паков обоев с манифестом и определением разрешения.\n"
            "• Чтение модели/версии iOS и отправка перезагрузки через pymobiledevice3.\n"
            "• Смена код-пароля экрана по USB аппаратно заблокирована."
        )
        lbl.setWordWrap(True)
        cl.addWidget(lbl)

        row = QHBoxLayout()
        b1 = QPushButton("Собрать пак обоев")
        b1.clicked.connect(lambda: self.nav.setCurrentRow(1))
        b2 = QPushButton("Перезагрузить iPhone")
        b2.setObjectName("danger")
        b2.clicked.connect(lambda: self._run("reboot"))
        row.addWidget(b1)
        row.addWidget(b2)
        cl.addLayout(row)
        cl.addStretch()
        lay.addWidget(card)
        return w

    def _page_wallpapers(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.addWidget(QLabel("<b>Подготовка зимнего пака обоев</b>"))

        row = QHBoxLayout()
        self.wall_edit = QLineEdit()
        self.wall_edit.setPlaceholderText("Выбери картинку (.png / .jpg / .webp)")
        self.wall_edit.textChanged.connect(self._save_config)
        btn = QPushButton("Файл...")
        btn.clicked.connect(self._pick_wall)
        row.addWidget(self.wall_edit)
        row.addWidget(btn)
        cl.addLayout(row)

        self.chk_lock = QCheckBox("Отметить в манифесте: Lock Screen")
        self.chk_home = QCheckBox("Отметить в манифесте: Home Screen")
        self.chk_snow = QCheckBox("Тег профиля: Winter / Frost")
        for c in (self.chk_lock, self.chk_home, self.chk_snow):
            cl.addWidget(c)

        btn_build = QPushButton("Сохранить пак в lvzh_packs/")
        btn_build.clicked.connect(lambda: self._run("build_pack"))
        cl.addWidget(btn_build)
        cl.addStretch()
        lay.addWidget(card)
        return w

    def _page_device(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.addWidget(QLabel("<b>Операции по кабелю</b>"))
        row = QHBoxLayout()
        b_info = QPushButton("Прочитать iPhone Info")
        b_info.clicked.connect(lambda: self._run("info"))
        b_reboot = QPushButton("Перезагрузить iPhone")
        b_reboot.setObjectName("danger")
        b_reboot.clicked.connect(lambda: self._run("reboot"))
        row.addWidget(b_info)
        row.addWidget(b_reboot)
        cl.addLayout(row)
        cl.addStretch()
        lay.addWidget(card)
        return w

    def _page_locked(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.addWidget(QLabel("<b>Кастомный код-пароль экрана</b>"))
        lbl = QLabel("Недоступно: запись или замена пароля iPhone по USB заблокирована Secure Enclave.")
        lbl.setWordWrap(True)
        cl.addWidget(lbl)
        btn = QPushButton("Заблокировано")
        btn.setEnabled(False)
        cl.addWidget(btn)
        cl.addStretch()
        lay.addWidget(card)
        return w

    def _page_console(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.console = QTextEdit()
        self.console.setReadOnly(True)
        lay.addWidget(self.console)
        return w

    def log(self, msg: str):
        self.console.append(f"{time.strftime('[%H:%M:%S]')} {msg}")

    def _pick_wall(self):
        p, _ = QFileDialog.getOpenFileName(self, "Выбрать обои", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if p:
            self.wall_edit.setText(p)
            self._save_config()

    def _save_config(self):
        CONFIG_PATH.write_text(
            json.dumps({"wallpaper": self.wall_edit.text().strip()}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def _load_config(self):
        if not CONFIG_PATH.exists():
            return
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            self.wall_edit.setText(data.get("wallpaper", ""))
        except Exception:
            pass

    def rescan_device(self):
        dev = detect_ios_device()
        if dev.connected:
            self.dev_badge.setText(f"📱 {dev.model} • iOS {dev.ios_version}")
            self.log(f"[USB] Подключён {dev.model}, iOS {dev.ios_version}")
        else:
            self.dev_badge.setText(f"📱 {dev.model} • iOS {dev.ios_version}")
            self.log(f"[USB] {dev.model}")

    def _run(self, mode: str):
        if self.worker and self.worker.isRunning():
            self.log("[WARN] Задача уже выполняется.")
            return
        self.nav.setCurrentRow(4)
        preset = {
            "lock_screen": self.chk_lock.isChecked(),
            "home_screen": self.chk_home.isChecked(),
            "winter_frost": self.chk_snow.isChecked(),
        }
        self.worker = Worker(mode, self.wall_edit.text(), preset)
        self.worker.log_signal.connect(self.log)
        self.worker.start()


if __name__ == "__main__":
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec_())
