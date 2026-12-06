"""Home dashboard with role-appropriate figures and to-do counts."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QVBoxLayout

from ...security import Perm
from ...services import reports
from ..widgets import Page, run_service


class Card(QFrame):
    def __init__(self, label: str, on_click: Callable[[], None] | None = None):
        super().__init__()
        self.setObjectName("Card")
        self.setMinimumHeight(96)
        self.on_click = on_click
        if on_click:
            self.setCursor(Qt.PointingHandCursor)
        lay = QVBoxLayout(self)
        self.value = QLabel("-")
        self.value.setObjectName("CardValue")
        self.label = QLabel(label)
        self.label.setObjectName("CardLabel")
        self.label.setWordWrap(True)
        lay.addWidget(self.value)
        lay.addWidget(self.label)

    def set(self, value: str, alert: bool = False) -> None:
        self.value.setText(value)
        self.value.setStyleSheet("color:#B91C1C;" if alert else "")

    def mousePressEvent(self, e):  # noqa: N802
        if self.on_click:
            self.on_click()
        super().mousePressEvent(e)


class DashboardPage(Page):
    title = "Dashboard"

    def __init__(self, ctx, navigate: Callable[[str], None], parent=None):
        super().__init__(ctx, parent)
        self.greeting = QLabel()
        self.greeting.setStyleSheet("font-size: 12pt;")
        self.layout_.addWidget(self.greeting)
        grid = QGridLayout()
        grid.setSpacing(14)
        self.layout_.addLayout(grid)
        self.layout_.addStretch(1)
        self.cards: dict[str, Card] = {}
        c = ctx.can
        specs = []
        if c(Perm.VIEW_SALES_ORDERS):
            specs += [("orders_awaiting_approval", "Orders awaiting approval", "Customer Orders"),
                      ("orders_to_pick", "Approved orders to pick", "Customer Orders"),
                      ("orders_to_dispatch", "Picked orders to dispatch", "Customer Orders")]
            if c(Perm.CREATE_INVOICES):
                specs.append(("orders_to_invoice", "Dispatched orders to invoice", "Customer Orders"))
        if c(Perm.VIEW_PURCHASE_ORDERS):
            specs += [("pos_awaiting_approval", "Purchase orders awaiting approval", "Purchase Orders"),
                      ("pos_to_receive", "Purchase orders to receive", "Purchase Orders")]
        if c(Perm.VIEW_STOCK):
            specs += [("low_stock", "Products at/below reorder level", "Reports"),
                      ("expiring_soon", "Batches expiring soon", "Reports"),
                      ("expired_on_hand", "Expired batches still in stock", "Stock")]
        if c(Perm.VIEW_INVOICES):
            specs += [("outstanding_total", f"Outstanding receivables ({ctx.currency})", "Invoices"),
                      ("overdue_total", f"Overdue ({ctx.currency})", "Invoices"),
                      ("sales_this_month", f"Invoiced this month ({ctx.currency})", "Invoices")]
        for i, (key, label, target) in enumerate(specs):
            card = Card(label, (lambda t=target: navigate(t)))
            self.cards[key] = card
            grid.addWidget(card, i // 4, i % 4)

    def refresh(self):
        self.greeting.setText(f"Welcome, <b>{self.ctx.user.full_name}</b> "
                              f"<span style='color:#5F6B66'>({self.ctx.user.role.label})</span>")
        d = run_service(self, reports.dashboard, self.ctx.user)
        if d is None:
            return
        alerts = {"expired_on_hand", "overdue_total", "low_stock"}
        for key, card in self.cards.items():
            v = getattr(d, key)
            if key in ("outstanding_total", "overdue_total", "sales_this_month"):
                text = self.ctx.money(v or 0)
                if key == "overdue_total" and d.overdue_count:
                    card.label.setText(f"Overdue ({self.ctx.currency}) - {d.overdue_count} invoice(s)")
            else:
                text = f"{v:,}"
            card.set(text, alert=key in alerts and bool(v))
