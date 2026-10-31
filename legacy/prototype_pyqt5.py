import sys
from PyQt5.QtWidgets import (QApplication, QWidget, QPushButton, QHBoxLayout,
                              QColorDialog, QSlider, QLabel, QSystemTrayIcon,
                              QMenu, QAction, QShortcut, QStyle)
from PyQt5.QtCore import Qt, QRect
from PyQt5.QtGui import QPainter, QPen, QColor, QKeySequence


class FloatingWindow(QWidget):
    """悬浮窗 - 用于快速唤醒绘图界面"""

    def __init__(self, canvas=None, app=None):
        super().__init__()
        self.canvas = canvas
        self.app = app
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)

        screen = QApplication.primaryScreen().geometry()
        self.setGeometry(screen.right() - 100, screen.top() + 100, 60, 60)

        self.btn = QPushButton("📝", self)
        self.btn.setGeometry(0, 0, 60, 60)
        self.btn.setStyleSheet("""
            QPushButton {
                background-color: rgba(74, 144, 226, 0.8);
                border-radius: 30px;
                font-size: 24px;
                color: white;
            }
            QPushButton:hover {
                background-color: rgba(74, 144, 226, 1);
            }
        """)
        self.btn.clicked.connect(self.toggle_canvas)

        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.show_context_menu)

    def toggle_canvas(self):
        if self.canvas:
            self.canvas.toggle_visibility()

    def show_context_menu(self, pos):
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: white;
                border-radius: 5px;
                padding: 5px;
            }
            QMenu::item {
                padding: 8px 15px;
                color: #333;
            }
            QMenu::item:selected {
                background-color: #e74c3c;
                color: white;
            }
        """)

        clear_action = menu.addAction("🗑️ 清屏")
        clear_action.triggered.connect(self.clear_screen)

        exit_action = menu.addAction("❌ 退出程序")
        exit_action.triggered.connect(self.quit_program)

        menu.exec_(self.btn.mapToGlobal(pos))

    def clear_screen(self):
        if self.canvas:
            self.canvas.clear_canvas()

    def quit_program(self):
        if self.app:
            self.app.quit_app()


class DrawingCanvas(QWidget):
    """绘图画布 - 最优方案：实体窗口 + 极低透明度"""

    def __init__(self):
        super().__init__()

        # 设置窗口标志
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)

        # 关键：使用窗口级透明度（不是像素透明）
        self.setWindowOpacity(0.02)  # 2% 不透明度，几乎完全透明但能拦截鼠标

        self.showFullScreen()

        self.drawing = False
        self.last_point = None
        self.pen_color = QColor(Qt.red)
        self.pen_width = 3
        self.eraser_mode = False
        self.lines = []
        self.toolbar = None

        self.init_ui()

    def init_ui(self):
        """初始化 UI 组件"""
        # 初始化工具栏
        self.toolbar = QWidget(self)
        self.toolbar.setFixedHeight(60)
        self.toolbar.setStyleSheet("""
            QWidget {
                background-color: rgba(50, 50, 50, 0.9);
                border-radius: 10px;
            }
        """)

        layout = QHBoxLayout(self.toolbar)
        layout.setContentsMargins(10, 5, 10, 5)

        self.color_btn = QPushButton("🎨 颜色", self.toolbar)
        self.color_btn.clicked.connect(self.choose_color)
        self.color_btn.setStyleSheet("color: white; padding: 5px 10px;")
        layout.addWidget(self.color_btn)

        layout.addWidget(QLabel("笔粗:", self.toolbar))
        self.width_slider = QSlider(Qt.Horizontal, self.toolbar)
        self.width_slider.setRange(1, 50)
        self.width_slider.setValue(self.pen_width)
        self.width_slider.valueChanged.connect(self.update_pen_width)
        self.width_slider.setFixedWidth(100)
        layout.addWidget(self.width_slider)

        self.width_label = QLabel(f"{self.pen_width}px", self.toolbar)
        self.width_label.setStyleSheet("color: white;")
        layout.addWidget(self.width_label)

        self.eraser_btn = QPushButton("🧹 橡皮擦", self.toolbar)
        self.eraser_btn.setCheckable(True)
        self.eraser_btn.clicked.connect(self.toggle_eraser)
        self.eraser_btn.setStyleSheet("color: white; padding: 5px 10px;")
        layout.addWidget(self.eraser_btn)

        clear_btn = QPushButton("🗑️ 清屏", self.toolbar)
        clear_btn.clicked.connect(self.clear_canvas)
        clear_btn.setStyleSheet("color: white; padding: 5px 10px;")
        layout.addWidget(clear_btn)

        hide_btn = QPushButton("👁️ 隐藏", self.toolbar)
        hide_btn.clicked.connect(self.hide_canvas)
        hide_btn.setStyleSheet("color: white; padding: 5px 10px;")
        layout.addWidget(hide_btn)

        exit_btn = QPushButton("❌ 退出", self.toolbar)
        exit_btn.clicked.connect(self.quit_application)
        exit_btn.setStyleSheet("color: white; padding: 5px 10px;")
        layout.addWidget(exit_btn)

        layout.addStretch()

        # 设置工具栏位置
        screen = QApplication.primaryScreen().geometry()
        self.toolbar.setGeometry(100, screen.height() - 80, 800, 60)
        self.toolbar.raise_()

    def choose_color(self):
        color = QColorDialog.getColor(self.pen_color, self)
        if color.isValid():
            self.pen_color = color
            self.eraser_mode = False
            self.eraser_btn.setChecked(False)

    def update_pen_width(self, value):
        self.pen_width = value
        self.width_label.setText(f"{value}px")

    def toggle_eraser(self):
        self.eraser_mode = self.eraser_btn.isChecked()

    def clear_canvas(self):
        self.lines = []
        self.update()

    def hide_canvas(self):
        self.hide()

    def quit_application(self):
        QApplication.quit()

    def toggle_visibility(self):
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.activateWindow()
            if self.toolbar:
                self.toolbar.show()
                self.toolbar.raise_()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # 直接绘制线条，不填充背景
        for line in self.lines:
            points, color, width = line
            if len(points) < 2:
                continue

            pen = QPen(color, width)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)

            for i in range(len(points) - 1):
                painter.drawLine(points[i], points[i + 1])

    def mousePressEvent(self, event):
        # 如果点击在工具栏上，忽略
        if self.toolbar and self.toolbar.geometry().contains(event.pos()):
            return

        if event.button() == Qt.LeftButton:
            self.drawing = True
            self.last_point = event.pos()
            if self.eraser_mode:
                self.lines.append(([self.last_point], QColor(0, 0, 0, 0), self.pen_width * 2))
            else:
                self.lines.append(([self.last_point], self.pen_color, self.pen_width))

    def mouseMoveEvent(self, event):
        if self.toolbar and self.toolbar.geometry().contains(event.pos()):
            return

        if self.drawing and self.last_point:
            current_point = event.pos()
            self.lines[-1][0].append(current_point)
            self.last_point = current_point
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drawing = False
            self.last_point = None

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.hide_canvas()
        elif event.key() == Qt.Key_C:
            self.clear_canvas()


class DesktopNotesApp:
    """桌面笔记应用程序"""

    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)

        self.tray_icon = QSystemTrayIcon()
        self.tray_icon.setIcon(self.app.style().standardIcon(QStyle.SP_ComputerIcon))
        self.tray_icon.setToolTip("桌面笔记 - 点击唤醒")

        tray_menu = QMenu()
        show_action = QAction("显示/隐藏", triggered=self.toggle_canvas)
        tray_menu.addAction(show_action)
        quit_action = QAction("退出", triggered=self.quit_app)
        tray_menu.addAction(quit_action)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self.tray_activated)
        self.tray_icon.show()

        self.canvas = DrawingCanvas()
        self.floating_window = FloatingWindow(self.canvas, self)
        self.floating_window.show()

        self.shortcut = QShortcut(QKeySequence("Ctrl+Alt+D"), self.floating_window)
        self.shortcut.activated.connect(self.toggle_canvas)

        self.canvas.hide()

    def toggle_canvas(self):
        self.canvas.toggle_visibility()

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.toggle_canvas()

    def quit_app(self):
        self.tray_icon.hide()
        self.app.quit()

    def run(self):
        return self.app.exec_()


if __name__ == "__main__":
    app = DesktopNotesApp()
    sys.exit(app.run())
