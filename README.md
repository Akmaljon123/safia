# Safia Pre-order & Pickup (SAD CW2 prototype)

A working high-fidelity prototype that reduces queues at Safia bakery-cafés. Customers order ahead on their phone, choose a 15-minute pickup slot, pay online and collect at a separate pickup counter by showing a 4-digit code. Each slot has a capacity limit, so the kitchen is never given more orders than it can prepare.

## Run it

Requires Python 3.10+.

```bash
python -m venv venv
venv\Scripts\activate            # Windows   (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt
python seed.py                   # creates the database with demo data (run again to reset)
python run.py                    # open http://127.0.0.1:5000
```

| Screen | URL |
|---|---|
| Customer app (use a phone-sized window) | http://127.0.0.1:5000 |
| Staff login → order queue / pickup counter / sent SMS | http://127.0.0.1:5000/staff/login |
| TV display in the branch | http://127.0.0.1:5000/display/1 |

**Staff demo login:** `malika` / `safia2026` (Safia Chilanzar)

**Test cards (simulated payment):** `4242 4242 4242 4242` is accepted; `4000 0000 0000 0002` is declined.

Sample orders are created for today's earliest slots, and one slot is fully booked to show the capacity limit. If you seed near closing time, there are no slots left today, so run it during the day.

## What it does

1. **Customer:** choose a branch → menu (sold-out items can't be added) → basket screen (change quantities) → pickup slot (full slots are disabled) → name, phone, card → paid. The status page auto-refreshes (Paid → Preparing → Ready → Collected) and shows the pickup code. The code is shown only on the phone that placed the order.
2. **Staff, order queue:** three columns: New, Preparing, Ready. "Start preparing" moves an order to Preparing; "Mark ready" moves it to Ready and sends an SMS to the customer. Late orders are highlighted.
3. **Staff, pickup counter:** type the customer's code. An order can be handed over only if it is Ready.
4. **TV display:** shows public order numbers (never codes) under Preparing and Ready. It refreshes every 10 s.
5. **Sent SMS:** a log of the messages the system would send. SMS is simulated.

## Structure

```
pickup/
  __init__.py        app factory, blueprints, "uzs" money filter
  models.py          Branch, Product, Customer, Order, OrderItem, Payment, StaffMember, SentMessage, OrderStatus
  services.py        SlotService, OrderService, PaymentGateway → SimulatedCardGateway, Notifier → SmsNotifier
  routes/            customer.py, staff.py, display.py  (Flask blueprints = controllers)
  templates/         Jinja views (customer / staff / display)
  static/style.css
seed.py              demo data
run.py               starts the server
```

Tech: Flask 3, Flask-SQLAlchemy, SQLite.
