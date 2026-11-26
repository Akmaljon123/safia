"""Reset the database and load demo data: branches, menu, a staff login and some of today's pre-orders.

Run:  python seed.py
"""
from datetime import timedelta

from pickup import create_app
from pickup.models import Branch, Product, StaffMember, db
from pickup.services import OrderService, SimulatedCardGateway, SlotService, SmsNotifier

BRANCHES = [
    ("Safia Chilanzar", "Bunyodkor Ave 12, Chilanzar", 8, 23),
    ("Safia Yunusabad", "Amir Temur Ave 107, Yunusabad", 8, 22),
    ("Safia Mirzo Ulugbek", "Mustaqillik Ave 59", 9, 22),
]
PRODUCTS = [
    ("Croissant", "Bakery", 14000, "🥐"), ("Pain au chocolat", "Bakery", 16000, "🥐"),
    ("Samsa with beef", "Bakery", 12000, "🥟"), ("Cinnamon roll", "Bakery", 15000, "🍥"),
    ("Medovik slice", "Cakes", 28000, "🍰"), ("Napoleon slice", "Cakes", 26000, "🍰"),
    ("Cheesecake slice", "Cakes", 32000, "🍰"), ("Éclair", "Cakes", 18000, "🧁"),
    ("Cappuccino", "Drinks", 22000, "☕"), ("Latte", "Drinks", 24000, "☕"),
    ("Green tea", "Drinks", 10000, "🍵"), ("Fresh orange juice", "Drinks", 30000, "🍊"),
    ("Chicken sandwich", "Savoury", 34000, "🥪"), ("Quiche Lorraine", "Savoury", 29000, "🥧"),
]
CUSTOMERS = [("Aziz", "90 111 22 33"), ("Dilnoza", "93 222 33 44"), ("Sardor", "97 333 44 55"),
             ("Kamola", "99 444 55 66"), ("Jasur", "90 555 66 77"), ("Madina", "91 666 77 88"),
             ("Bekzod", "94 777 88 99"), ("Nilufar", "95 888 99 00"), ("Otabek", "88 123 98 76")]


def run() -> None:
    app = create_app()
    with app.app_context():
        db.drop_all()
        db.create_all()

        branches = [Branch(name=n, address=a, opens_at=o, closes_at=c) for n, a, o, c in BRANCHES]
        db.session.add_all(branches)
        products = [Product(name=n, category=c, price=p, emoji=e) for n, c, p, e in PRODUCTS]
        products[11].available = False                      # orange juice sold out today
        db.session.add_all(products)

        for name, username, branch in [("Malika", "malika", branches[0]), ("Timur", "timur", branches[1])]:
            s = StaffMember(name=name, username=username, branch=branch)
            s.set_password("safia2026")
            db.session.add(s)
        db.session.commit()

        chilanzar = branches[0]
        slots = SlotService(chilanzar).slots_for_day()
        if len(slots) < 4:
            print("Note: it is near closing time, so few/no pickup slots are left today – sample orders skipped.")
            return

        service = OrderService(SimulatedCardGateway(), SmsNotifier())
        p = {x.name: x.id for x in products}
        baskets = [{p["Croissant"]: 2, p["Cappuccino"]: 2}, {p["Medovik slice"]: 1, p["Latte"]: 1},
                   {p["Samsa with beef"]: 3}, {p["Chicken sandwich"]: 1, p["Green tea"]: 1},
                   {p["Napoleon slice"]: 2}, {p["Cinnamon roll"]: 1, p["Cappuccino"]: 1},
                   {p["Quiche Lorraine"]: 1}, {p["Éclair"]: 4}, {p["Cheesecake slice"]: 1, p["Latte"]: 2}]
        # slot plan: first slot 3 orders, second slot FULL (5 of 5), third slot 1 order
        plan = [0, 0, 0, 1, 1, 1, 1, 1, 2]
        orders = []
        for (name, phone), basket, slot_idx in zip(CUSTOMERS, baskets, plan):
            orders.append(service.place_order(chilanzar, basket, name, phone, slots[slot_idx].start,
                                              "4242 4242 4242 4242"))
        # some are already being worked on
        for o in orders[:2]:
            service.advance(o)              # preparing
            service.advance(o)              # ready
        for o in orders[2:5]:
            service.advance(o)              # preparing

        print(f"Seeded {len(branches)} branches, {len(products)} products, {len(orders)} orders today.")
        print(f"Full slot for the demo: {slots[1].label}")
        print("Staff login: malika / safia2026  (Safia Chilanzar)")
        for o in orders[:3]:
            print(f"  {o.number}  code {o.pickup_code}  {o.status.label}")


if __name__ == "__main__":
    run()
