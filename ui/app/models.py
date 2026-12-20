"""A list the app's screens can show: items are dicts with an "id", updated one at a time."""
from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QByteArray, QModelIndex, QPersistentModelIndex, Qt, Property, Signal, Slot


class ItemModel(QAbstractListModel):
    countChanged = Signal()

    def __init__(self, roles: list[str], *, newest_first: bool = False, limit: int | None = None, key: str = "id", parent=None):
        super().__init__(parent)
        self._key, self._newest_first, self._limit = key, newest_first, limit
        self._items: list[dict] = []
        names = ["uid", *roles]   # "id" can't be used in QML, so the key is called uid there
        self._roles = {int(Qt.ItemDataRole.UserRole) + 1 + i: QByteArray(n.encode()) for i, n in enumerate(names)}
        self._by_role = {r: bytes(n).decode() for r, n in self._roles.items()}

    # --- what Qt asks ------------------------------------------------------------------------------

    def roleNames(self) -> dict:
        return self._roles

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = int(Qt.ItemDataRole.DisplayRole)):
        if not index.isValid() or not 0 <= index.row() < len(self._items):
            return None
        name = self._by_role.get(role)
        item = self._items[index.row()]
        return item.get(self._key) if name == "uid" else item.get(name) if name else None

    @Property(int, notify=countChanged)
    def count(self) -> int:
        return len(self._items)

    @Slot(int, result="QVariant")
    def get(self, row: int):
        return self._items[row] if 0 <= row < len(self._items) else None

    # --- changes -------------------------------------------------------------------------------------

    def items(self) -> list[dict]:
        return list(self._items)

    def reset(self, items) -> None:
        self.beginResetModel()
        self._items = [dict(i) for i in items if isinstance(i, dict)]
        if self._newest_first:
            self._items.reverse()
        if self._limit and len(self._items) > self._limit:   # keep the newest
            self._items = self._items[:self._limit] if self._newest_first else self._items[-self._limit:]
        self.endResetModel()
        self.countChanged.emit()

    def refresh(self, items) -> None:
        """Like reset, but if it's still the same list, only the rows that changed are drawn again: the list keeps its place,
        and a click isn't lost because its row was just replaced."""
        new = [dict(i) for i in items if isinstance(i, dict)]
        if [i.get(self._key) for i in new] != [i.get(self._key) for i in self._items]:
            return self.reset(new)
        for item, old in zip(new, self.items()):
            if item != old:
                self.upsert(item)

    def upsert(self, item: dict) -> None:
        key = item.get(self._key)
        row = next((n for n, i in enumerate(self._items) if i.get(self._key) == key), None)
        if row is not None:
            self._items[row] = dict(item)
            at = self.index(row)
            self.dataChanged.emit(at, at)
            return
        row = 0 if self._newest_first else len(self._items)
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.insert(row, dict(item))
        self.endInsertRows()
        if self._limit and len(self._items) > self._limit:
            last = 0 if not self._newest_first else len(self._items) - 1
            self.beginRemoveRows(QModelIndex(), last, last)
            self._items.pop(last)
            self.endRemoveRows()
        self.countChanged.emit()

    def remove(self, key) -> None:
        row = next((n for n, i in enumerate(self._items) if i.get(self._key) == key), None)
        if row is not None:
            self.beginRemoveRows(QModelIndex(), row, row)
            self._items.pop(row)
            self.endRemoveRows()
            self.countChanged.emit()
