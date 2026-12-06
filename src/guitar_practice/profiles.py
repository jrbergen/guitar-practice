"""User selection and profile management widgets."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QInputDialog,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from .store import Profile, Store
from .widgets import button, label, panel, row


class ProfilePicker(QComboBox):
    def __init__(self, accessible_name: str) -> None:
        super().__init__()
        self.setAccessibleName(accessible_name)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(10)
        self.currentTextChanged.connect(self.setToolTip)

    def populate(self, profiles: list[Profile], selected: Profile) -> None:
        with QSignalBlocker(self):
            self.clear()
            for profile in profiles:
                self.addItem(profile.name, profile.id)
            self.setCurrentIndex(self.findData(selected.id))
        self.setToolTip(selected.name)


class StartupProfileDialog(QDialog):
    def __init__(self, profiles: list[Profile], selected: Profile, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Choose practice user")
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        layout = QVBoxLayout(self)
        layout.addWidget(label(f"Last used user · {selected.name}", "section", wrap=True))
        layout.addWidget(
            label("Confirm who is practicing. Statistics are saved for the selected user.", wrap=True)
        )
        self.picker = ProfilePicker("Practice user")
        self.picker.populate(profiles, selected)
        form = QFormLayout()
        form.addRow("Practice user", self.picker)
        layout.addLayout(form)
        self.confirm_button = button("Continue as selected user", True)
        self.confirm_button.setDefault(True)
        self.confirm_button.clicked.connect(self.accept)
        layout.addWidget(self.confirm_button)

    def reject(self) -> None:
        # Escape and window-manager dismissal must leave the user choice pending.
        pass

    def closeEvent(self, event: QCloseEvent) -> None:
        event.ignore()


class ProfileSettings(QWidget):
    def __init__(
        self,
        store: Store,
        select_user: Callable[[int], None],
        reset_statistics: Callable[[int, bool], None],
    ) -> None:
        super().__init__()
        self.store = store
        self.select_user = select_user
        self.reset_statistics = reset_statistics
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        frame, contents = panel()
        layout.addWidget(frame)
        add = button("New user…")
        add.clicked.connect(self.add_user)
        heading = row(label("Users and statistics", "section", wrap=True))
        heading.addStretch()
        heading.addWidget(add)
        contents.addLayout(heading)
        self.picker = ProfilePicker("User whose statistics to reset")
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.addRow("Reset statistics for", self.picker)
        contents.addLayout(form)
        today = button("Reset today…")
        history = button("Reset all history…")
        today.clicked.connect(lambda: self.confirm_reset(today_only=True))
        history.clicked.connect(lambda: self.confirm_reset(today_only=False))
        actions = row(today, history)
        actions.addStretch()
        contents.addLayout(actions)
        self.status = label(style="status", wrap=True)
        self.status.hide()
        contents.addWidget(self.status)

    def update_profiles(self, profiles: list[Profile], active: Profile) -> None:
        self.picker.populate(profiles, active)
        self.status.hide()

    def add_user(self) -> None:
        name, accepted = QInputDialog.getText(self, "New practice user", "User name")
        if not accepted:
            return
        try:
            profile = self.store.create_profile(name)
        except ValueError as error:
            self.status.setText(str(error))
            self.status.show()
            return
        self.select_user(profile.id)
        self.status.setText(f"{profile.name} is now the active user.")
        self.status.show()

    def confirm_reset(self, *, today_only: bool) -> None:
        profile = self.store.profile(self.picker.currentData())
        scope = "today’s statistics" if today_only else "all practice history"
        action = "Reset today" if today_only else "Reset all history"
        confirm = QMessageBox(self)
        confirm.setIcon(QMessageBox.Icon.Warning)
        confirm.setWindowTitle(action)
        confirm.setTextFormat(Qt.TextFormat.PlainText)
        confirm.setText(f"Delete {scope} for {profile.name}?")
        confirm.setInformativeText("This cannot be undone.")
        reset = confirm.addButton(action, QMessageBox.ButtonRole.DestructiveRole)
        cancel = confirm.addButton(QMessageBox.StandardButton.Cancel)
        confirm.setDefaultButton(cancel)
        confirm.setEscapeButton(cancel)
        confirm.exec()
        if confirm.clickedButton() is reset:
            self.reset_statistics(profile.id, today_only)
            self.status.setText(f"Statistics reset for {profile.name}.")
            self.status.show()
