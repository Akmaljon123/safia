"""Domain model for Safia Pre-order & Pickup."""
from __future__ import annotations

import enum
from datetime import datetime

from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


class OrderStatus(enum.Enum):
    RECEIVED = "received"      # paid, waiting to be prepared
    PREPARING = "preparing"
    READY = "ready"            # waiting at the pickup counter
    COLLECTED = "collected"

    @property
    def label(self) -> str:
        return {"received": "Received", "preparing": "Preparing",
                "ready": "Ready for pickup", "collected": "Collected"}[self.value]

    def next(self) -> "OrderStatus | None":
        order = list(OrderStatus)
        i = order.index(self)
        return order[i + 1] if i + 1 < len(order) else None


class Branch(db.Model):
    __tablename__ = "branches"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    address = db.Column(db.String(160), nullable=False)
    opens_at = db.Column(db.Integer, nullable=False, default=8)     # hour
    closes_at = db.Column(db.Integer, nullable=False, default=22)   # hour
    orders_per_slot = db.Column(db.Integer, nullable=False, default=5)
    prep_minutes = db.Column(db.Integer, nullable=False, default=15)

    orders = db.relationship("Order", back_populates="branch")
    staff = db.relationship("StaffMember", back_populates="branch")


class Product(db.Model):
    __tablename__ = "products"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    category = db.Column(db.String(40), nullable=False)
    price = db.Column(db.Integer, nullable=False)          # UZS
    emoji = db.Column(db.String(8), nullable=False, default="")
    available = db.Column(db.Boolean, nullable=False, default=True)


class Customer(db.Model):
    __tablename__ = "customers"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    phone = db.Column(db.String(20), nullable=False, unique=True)

    orders = db.relationship("Order", back_populates="customer")


class Order(db.Model):
    __tablename__ = "orders"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(10), nullable=False, unique=True)     # shown on the TV, e.g. "P-104"
    pickup_code = db.Column(db.String(4), nullable=False)              # private, shown at the counter
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id"), nullable=False)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), nullable=False)
    slot_start = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.Enum(OrderStatus), nullable=False, default=OrderStatus.RECEIVED)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    ready_at = db.Column(db.DateTime)
    collected_at = db.Column(db.DateTime)

    branch = db.relationship("Branch", back_populates="orders")
    customer = db.relationship("Customer", back_populates="orders")
    items = db.relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    payment = db.relationship("Payment", back_populates="order", uselist=False, cascade="all, delete-orphan")

    @property
    def total(self) -> int:
        return sum(i.line_total for i in self.items)

    @property
    def item_count(self) -> int:
        return sum(i.quantity for i in self.items)

    def advance(self) -> OrderStatus:
        """Move to the next status; collected orders cannot move."""
        nxt = self.status.next()
        if nxt is None:
            raise ValueError("Order is already collected.")
        self.status = nxt
        if nxt is OrderStatus.READY:
            self.ready_at = datetime.now()
        if nxt is OrderStatus.COLLECTED:
            self.collected_at = datetime.now()
        return nxt


class OrderItem(db.Model):
    __tablename__ = "order_items"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Integer, nullable=False)     # price at the moment of ordering

    order = db.relationship("Order", back_populates="items")
    product = db.relationship("Product")

    @property
    def line_total(self) -> int:
        return self.quantity * self.unit_price


class Payment(db.Model):
    __tablename__ = "payments"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, unique=True)
    amount = db.Column(db.Integer, nullable=False)
    card_last4 = db.Column(db.String(4), nullable=False)
    reference = db.Column(db.String(24), nullable=False)
    paid_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    order = db.relationship("Order", back_populates="payment")


class StaffMember(db.Model):
    __tablename__ = "staff"
    id = db.Column(db.Integer, primary_key=True)
    branch_id = db.Column(db.Integer, db.ForeignKey("branches.id"), nullable=False)
    name = db.Column(db.String(80), nullable=False)
    username = db.Column(db.String(40), nullable=False, unique=True)
    _password_hash = db.Column("password_hash", db.String(255), nullable=False)

    branch = db.relationship("Branch", back_populates="staff")

    def set_password(self, password: str) -> None:
        self._password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self._password_hash, password)


class SentMessage(db.Model):
    """Outbox of customer notifications (the prototype does not call a real SMS provider)."""
    __tablename__ = "sent_messages"
    id = db.Column(db.Integer, primary_key=True)
    channel = db.Column(db.String(20), nullable=False)
    recipient = db.Column(db.String(20), nullable=False)
    text = db.Column(db.String(300), nullable=False)
    sent_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
