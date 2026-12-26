import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from PyQt5.QtCore import QThread, pyqtSignal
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
PACKS_DIR = BASE_DIR / "packs"


class NuggetRunner(QThread):
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(int)

    def __init__(self, nugget_path: str, pack_path: str, extra_args: list[str]):
        super().__init__()
        self.nugget_path = nugget_path
        self.pack_path = pack_path
        self.extra_args = extra_args

    def run(self):
        target = Path(self.nugget_path)
        if not target.exists():
            self.log_signal.emit(f"[ERR] Не найден путь к Nugget: {target}")
            self.finished_signal.emit(1)
            return

        if target.suffix.lower() == ".py":
            cmd = [sys.executable, str(target)]
        else:
            cmd = [str(target)]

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
        except Exception as exc:
            self.log_signal.emit(f"[ERR] Ошибка запуска: {exc}")
            self.finished_signal.emit(1)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("lvzhtool — iOS Nugget Wrapper")
        self.resize(840, 520)
        self.worker = None

        root = QWidget()
        lay = QVBoxLayout(root)

        # Путь к Nugget (.exe или main.py / cli.py)
        row1 = QHBoxLayout()
        self.nugget_edit = QLineEdit()
        self.nugget_edit.setPlaceholderText("Путь к Nugget (например tools/nugget/main.py или Nugget.exe)")
        btn_nugget = QPushButton("Nugget...")
        btn_nugget.clicked.connect(self.pick_nugget)
        row1.addWidget(self.nugget_edit)
        row1.addWidget(btn_nugget)
        lay.addLayout(row1)

        # Путь к паку обоев/твиков
        row2 = QHBoxLayout()
        self.pack_edit = QLineEdit()
        self.pack_edit.setPlaceholderText("Папка или файл пака (PosterBoard / твики)")
        btn_pack = QPushButton("Пак...")
        btn_pack.clicked.connect(self.pick_pack)
        row2.addWidget(self.pack_edit)
        row2.addWidget(btn_pack)
        lay.addLayout(row2)

        # Кнопки проверок и запуска
        row3 = QHBoxLayout()
        btn_check = QPushButton("Проверить USB / pymobiledevice3")
        btn_check.clicked.connect(self.check_device)

        self.btn_apply = QPushButton("Запустить Nugget")
        self.btn_apply.clicked.connect(self.run_nugget)

        row3.addWidget(btn_check)
        row3.addWidget(self.btn_apply)
        lay.addLayout(row3)

        warn = QLabel(
            "Важно: обёртка не меняет пароль экрана iOS и не обходит ограничения прошивки. "
            "Перед запуском сделай полный бэкап."
        )
        warn.setWordWrap(True)
        lay.addWidget(warn)

        self.console = QTextEdit()
        self.console.setReadOnly(True)
        lay.addWidget(self.console, stretch=1)

        self.setCentralWidget(root)
        PACKS_DIR.mkdir(parents=True, exist_ok=True)

    def log(self, text: str):
        self.console.append(f"{time.strftime('[%H:%M:%S]')} {text}")

    def pick_nugget(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбрать Nugget", "", "Executable / Python (*.exe *.py);;All (*)"
        )
        if path:
            self.nugget_edit.setText(path)

    def pick_pack(self):
        path = QFileDialog.getExistingDirectory(self, "Выбрать папку пака", str(PACKS_DIR))
        if path:
            self.pack_edit.setText(path)

    def check_device(self):
        exe = shutil.which("pymobiledevice3")
        if not exe:
            self.log("[WARN] pymobiledevice3 не найден в PATH. Проверь установку в окружении.")
            return
        res = subprocess.run([exe, "usbmux", "list"], capture_output=True, text=True, timeout=10)
        out = (res.stdout or res.stderr or "").strip()
        self.log(f"[USB] код={res.returncode} | {out or 'устройства не найдены'}")

    def run_nugget(self):
        if self.worker and self.worker.isRunning():
            self.log("[WARN] Процесс уже запущен.")
            return
        nugget_path = self.nugget_edit.text().strip()
        pack_path = self.pack_edit.text().strip()
        # Флаги подставь под конкретную версию CLI нужного релиза Nugget
        extra_args = []
        self.btn_apply.setEnabled(False)
        self.worker = NuggetRunner(nugget_path, pack_path, extra_args)
        self.worker.log_signal.connect(self.log)
        self.worker.finished_signal.connect(self._on_done)
        self.worker.start()

    def _on_done(self, code: int):
        self.btn_apply.setEnabled(True)
        self.log(f"[DONE] Код завершения: {code}")


if __name__ == "__main__":
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec_())
