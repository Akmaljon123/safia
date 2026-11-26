"""Business logic: pickup slots, checkout, payment and notifications."""
from __future__ import annotations

import random
import re
import secrets
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta

from .models import Branch, Customer, Order, OrderItem, OrderStatus, Payment, Product, SentMessage, db

SLOT_MINUTES = 15


# ---------------------------------------------------------------- slots
@dataclass
class Slot:
    start: datetime
    booked: int
    capacity: int

    @property
    def remaining(self) -> int:
        return max(0, self.capacity - self.booked)

    @property
    def is_full(self) -> bool:
        return self.remaining == 0

    @property
    def label(self) -> str:
        end = self.start + timedelta(minutes=SLOT_MINUTES)
        return f"{self.start:%H:%M}–{end:%H:%M}"


class SlotService:
    """Spreads pre-orders over 15-minute pickup slots so no slot gets more orders than the branch can prepare."""

    def __init__(self, branch: Branch, now: datetime | None = None):
        self.branch = branch
        self.now = now or datetime.now()

    def earliest_start(self) -> datetime:
        t = self.now + timedelta(minutes=self.branch.prep_minutes)
        minute = (t.minute // SLOT_MINUTES + 1) * SLOT_MINUTES if t.minute % SLOT_MINUTES else t.minute
        base = t.replace(minute=0, second=0, microsecond=0)
        return base + timedelta(minutes=minute)

    def slots_for_day(self, day: datetime | None = None) -> list[Slot]:
        day = (day or self.now).replace(hour=0, minute=0, second=0, microsecond=0)
        first = day.replace(hour=self.branch.opens_at)
        last = day.replace(hour=self.branch.closes_at) - timedelta(minutes=SLOT_MINUTES)
        earliest = self.earliest_start()
        booked = self._booked_counts(first, last)
        slots, t = [], max(first, earliest)
        while t <= last:
            slots.append(Slot(t, booked.get(t, 0), self.branch.orders_per_slot))
            t += timedelta(minutes=SLOT_MINUTES)
        return slots

    def is_bookable(self, start: datetime) -> bool:
        if start < self.earliest_start():
            return False
        return any(s.start == start and not s.is_full for s in self.slots_for_day(start))

    def _booked_counts(self, first: datetime, last: datetime) -> dict[datetime, int]:
        rows = (db.session.query(Order.slot_start, db.func.count(Order.id))
                .filter(Order.branch_id == self.branch.id, Order.slot_start.between(first, last))
                .group_by(Order.slot_start).all())
        return {start: n for start, n in rows}


# ---------------------------------------------------------------- payment
class PaymentDeclined(Exception):
    pass


class PaymentGateway(ABC):
    """Card payment provider. The prototype uses a simulator; a real bank API would implement the same interface."""

    @abstractmethod
    def charge(self, card_number: str, amount: int) -> str:
        """Returns a payment reference or raises PaymentDeclined."""


class SimulatedCardGateway(PaymentGateway):
    DECLINED_CARD = "4000000000000002"

    def charge(self, card_number: str, amount: int) -> str:
        digits = re.sub(r"\D", "", card_number)
        if len(digits) != 16 or not self._luhn_ok(digits):
            raise PaymentDeclined("The card number is not valid.")
        if digits == self.DECLINED_CARD:
            raise PaymentDeclined("The bank declined this card. Try another card.")
        return "PAY-" + secrets.token_hex(5).upper()

    @staticmethod
    def _luhn_ok(digits: str) -> bool:
        total = 0
        for i, ch in enumerate(reversed(digits)):
            d = int(ch)
            if i % 2:
                d = d * 2 - 9 if d > 4 else d * 2
            total += d
        return total % 10 == 0


# ---------------------------------------------------------------- notifications
class Notifier(ABC):
    @abstractmethod
    def send(self, phone: str, text: str) -> None: ...


class SmsNotifier(Notifier):
    """Writes to the outbox instead of calling a real SMS provider."""

    def send(self, phone: str, text: str) -> None:
        db.session.add(SentMessage(channel="SMS", recipient=phone, text=text))


# ---------------------------------------------------------------- orders
class CheckoutError(Exception):
    pass


class OrderService:
    def __init__(self, gateway: PaymentGateway, notifier: Notifier):
        self.gateway = gateway
        self.notifier = notifier

    @staticmethod
    def normalise_phone(raw: str) -> str | None:
        digits = re.sub(r"\D", "", raw or "")
        if len(digits) == 9:
            digits = "998" + digits
        return "+" + digits if re.fullmatch(r"998\d{9}", digits) else None

    def place_order(self, branch: Branch, cart: dict[int, int], name: str, phone: str,
                    slot_start: datetime, card_number: str) -> Order:
        if not cart:
            raise CheckoutError("Your basket is empty.")
        if not name.strip():
            raise CheckoutError("Please enter your name.")
        phone_n = self.normalise_phone(phone)
        if phone_n is None:
            raise CheckoutError("Please enter a valid Uzbek mobile number, e.g. 90 123 45 67.")
        if not SlotService(branch).is_bookable(slot_start):
            raise CheckoutError("Sorry, that pickup time is no longer available. Please choose another slot.")

        items = []
        for pid, qty in cart.items():
            product = db.session.get(Product, pid)
            if product is None or not product.available:
                raise CheckoutError("An item in your basket is no longer available.")
            items.append(OrderItem(product=product, quantity=qty, unit_price=product.price))
        total = sum(i.line_total for i in items)

        reference = self.gateway.charge(card_number, total)      # may raise PaymentDeclined

        customer = Customer.query.filter_by(phone=phone_n).first()
        if customer is None:
            customer = Customer(name=name.strip(), phone=phone_n)
            db.session.add(customer)
        order = Order(number=self._next_number(), pickup_code=self._new_code(branch),
                      branch=branch, customer=customer, slot_start=slot_start, items=items)
        order.payment = Payment(amount=total, card_last4=re.sub(r"\D", "", card_number)[-4:], reference=reference)
        db.session.add(order)
        db.session.flush()
        self.notifier.send(phone_n, f"Safia: order {order.number} is paid. Pickup {slot_start:%H:%M} at "
                                    f"{branch.name}. Your pickup code: {order.pickup_code}.")
        db.session.commit()
        return order

    def advance(self, order: Order) -> None:
        status = order.advance()
        if status is OrderStatus.READY:
            self.notifier.send(order.customer.phone, f"Safia: order {order.number} is ready! Show code "
                                                     f"{order.pickup_code} at the pickup counter.")
        db.session.commit()

    @staticmethod
    def find_for_pickup(branch: Branch, code: str) -> Order | None:
        code = re.sub(r"\D", "", code or "")
        return (Order.query.filter_by(branch_id=branch.id, pickup_code=code)
                .filter(Order.status != OrderStatus.COLLECTED)
                .order_by(Order.slot_start).first())

    @staticmethod
    def _new_code(branch: Branch) -> str:
        """4-digit code that no other not-yet-collected order at this branch is using."""
        active = {o.pickup_code for o in Order.query.filter(Order.branch_id == branch.id,
                                                           Order.status != OrderStatus.COLLECTED)}
        while True:
            code = f"{random.randint(0, 9999):04d}"
            if code not in active:
                return code

    @staticmethod
    def _next_number() -> str:
        last = db.session.query(db.func.max(Order.id)).scalar() or 0
        return f"P-{101 + last}"
