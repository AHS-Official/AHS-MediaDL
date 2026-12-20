from PySide6.QtCore import QPropertyAnimation
from PySide6.QtWidgets import QGraphicsOpacityEffect

from utils.locales import tr


class NavigationController:
    def __init__(self, main_window):
        self.mw = main_window

    def fade_widget_transition(self, stack_widget, target_index):
        if stack_widget.currentIndex() == target_index:
            return
        target_widget = stack_widget.widget(target_index)
        if not target_widget:
            return
        effect = QGraphicsOpacityEffect(target_widget)
        target_widget.setGraphicsEffect(effect)
        stack_widget.setCurrentIndex(target_index)
        animation = QPropertyAnimation(effect, b"opacity")
        animation.setDuration(300)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        if not hasattr(self.mw, "_transitions"):
            self.mw._transitions = []
        self.mw._transitions = [
            a for a in self.mw._transitions if a.state() != QPropertyAnimation.State.Stopped
        ]

        def on_finished(w=target_widget):
            w.setGraphicsEffect(None)

        animation.finished.connect(on_finished)
        self.mw._transitions.append(animation)
        animation.start()

    def change_page(self, index, animate=True):
        # Compatibility route for older call sites: index 0 now opens the
        # add-download dialog without changing the page behind it.
        if index == 0:
            self.mw.open_add_download_dialog()
            return
        if index not in (1, 2, 3):
            return

        if animate:
            self.fade_widget_transition(self.mw.main_stack, 0)
            self.fade_widget_transition(self.mw.pages_stack, index)
        else:
            self.mw.main_stack.setCurrentIndex(0)
            self.mw.pages_stack.setCurrentIndex(index)

        self.mw.btn_nav_downloads.setChecked(index == 1)
        self.mw.btn_nav_history.setChecked(index == 2)
        self.mw.btn_nav_settings.setChecked(index == 3)

        titles = {
            1: tr("nav_downloads"),
            2: tr("nav_history"),
            3: tr("nav_settings"),
        }
        if hasattr(self.mw, "page_title_lbl"):
            self.mw.page_title_lbl.setText(titles[index])

        if index == 2 and hasattr(self.mw, "page_history"):
            self.mw.page_history.load_history_ui()

        self.mw._refresh_nav_icons()
