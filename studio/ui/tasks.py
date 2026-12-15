"""The GUI receives immutable results on its event loop. Workers never access widgets."""
from PySide6.QtCore import QObject, Signal, QRunnable, Slot, Qt, QThreadPool
from studio.engine.process import Cancelled, Control


class Runner(QRunnable):
    def __init__(self, bus, number, work, control):
        super().__init__()
        self.bus, self.number, self.work, self.control = bus, number, work, control

    def send(self, key, payload):
        try:
            self.bus.emit(self.number, key, payload)
        except RuntimeError:
            if not self.control.cancelled.is_set():
                raise

    def run(self):
        try:
            result = self.work(self.control, self.send)
            self.send("done", result)
        except Cancelled:
            self.send("cancelled", None)
        except Exception as exc:
            self.send("error", str(exc) or type(exc).__name__)


class Tasks(QObject):
    received = Signal(int, str, object)

    def __init__(self, parent):
        super().__init__(parent)
        self.active = {}
        self.sequence = 0
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(4)
        self.images = QThreadPool(self)
        self.images.setMaxThreadCount(2)
        self.received.connect(self.receive, Qt.QueuedConnection)

    def submit(self, work, callback, image=False):
        control = Control()
        self.sequence += 1
        self.active[self.sequence] = (control, callback)
        runner = Runner(self.received, self.sequence, work, control)
        (self.images if image else self.pool).start(runner)
        return control

    @Slot(int, str, object)
    def receive(self, n, key, value):
        if n not in self.active:
            return
        control, callback = self.active[n]
        if key in ("done", "error", "cancelled"):
            del self.active[n]
        callback(key, value)

    def close(self):
        self.images.clear()
        self.pool.clear()
        for control, _ in self.active.values():
            control.cancel()
        self.active.clear()
        self.pool.waitForDone(1500)
        self.images.waitForDone(600)
