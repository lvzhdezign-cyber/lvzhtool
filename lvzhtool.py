import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "prepared_wallpapers"


class AdbWorker(QThread):
    log_signal = pyqtSignal(str)
    done_signal = pyqtSignal()

    def __init__(self, mode: str, image_path: str = "", serial: str = ""):
        super().__init__()
        self.mode = mode
        self.image_path = image_path
        self.serial = serial

    def _adb(self, args: list[str]) -> tuple[int, str]:
        adb = shutil.which("adb")
        if not adb:
            return 1, "adb не найден в PATH"
        cmd = [adb]
        if self.serial:
            cmd += ["-s", self.serial]
        cmd += args
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        out = (res.stdout or res.stderr or "").strip()
        return res.returncode, out

    def run(self):
        if self.mode == "check":
            code, out = self._adb(["devices", "-l"])
            self.log_signal.emit(f"[ADB] ({code}) {out or 'пусто'}")
        elif self.mode == "push":
            src = Path(self.image_path)
            if not src.exists():
                self.log_signal.emit("[ERR] Файл обоев не найден.")
                self.done_signal.emit()
                return
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            remote = f"/sdcard/Download/lvzh_wall_{stamp}{src.suffix.lower()}"
            code, out = self._adb(["push", str(src), remote])
            if code != 0:
                self.log_signal.emit(f"[ERR] push не прошёл: {out}")
            else:
                self.log_signal.emit(f"[OK] Залито в телефон: {remote}")
                # Открываем системный экран выбора обоев (дальше подтверждение на телефоне)
                code2, out2 = self._adb(
                    ["shell", "am", "start", "-a", "android.intent.action.SET_WALLPAPER"]
                )
                self.log_signal.emit(f"[INFO] SET_WALLPAPER ({code2}): {out2 or 'открыто'}")
                meta = {"file": src.name, "remote": remote, "serial": self.serial}
                (OUT_DIR / f"last_{stamp}.json").write_text(
                    json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
                )
        self.done_signal.emit()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("lvzhtool — Android Wallpaper Push")
        self.resize(760, 460)
        self.worker = None

        root = QWidget()
        lay = QVBoxLayout(root)

        top = QHBoxLayout()
        self.serial_input = QLineEdit()
        self.serial_input.setPlaceholderText("Serial устройства (опционально, если 1 телефон)")
        btn_check = QPushButton("Проверить ADB")
        btn_check.clicked.connect(self.check_adb)
        top.addWidget(self.serial_input)
        top.addWidget(btn_check)
        lay.addLayout(top)

        pick = QHBoxLayout()
        self.path_input = QLineEdit()
        self.path_input.setPlaceholderText("Выбери картинку обоев (.png / .jpg)")
        btn_browse = QPushButton("Файл...")
        btn_browse.clicked.connect(self.browse_file)
        btn_push = QPushButton("Отправить обои")
        btn_push.clicked.connect(self.push_wallpaper)
        pick.addWidget(self.path_input)
        pick.addWidget(btn_browse)
        pick.addWidget(btn_push)
        lay.addLayout(pick)

        note = QLabel(
            "Пароль экрана по USB не поддерживается. Обои пушатся в /sdcard/Download и открывают выбор обоев."
        )
        note.setWordWrap(True)
        lay.addWidget(note)

        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        lay.addWidget(self.log_box, stretch=1)

        self.setCentralWidget(root)

    def log(self, msg: str):
        self.log_box.append(f"{time.strftime('[%H:%M:%S]')} {msg}")

    def browse_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбрать обои", "", "Images (*.png *.jpg *.jpeg *.webp)"
        )
        if path:
            self.path_input.setText(path)

    def _run(self, mode: str):
        if self.worker and self.worker.isRunning():
            self.log("[WARN] Задача уже идёт.")
            return
        self.worker = AdbWorker(
            mode=mode,
            image_path=self.path_input.text().strip(),
            serial=self.serial_input.text().strip(),
        )
        self.worker.log_signal.connect(self.log)
        self.worker.done_signal.connect(lambda: None)
        self.worker.start()

    def check_adb(self):
        self._run("check")

    def push_wallpaper(self):
        self._run("push")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec_())
