"""Customer pages (phone): branch → menu → basket → pickup slot → pay → status."""
from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

from ..models import Branch, Order, Product, db
from ..services import CheckoutError, OrderService, PaymentDeclined, SimulatedCardGateway, SlotService, SmsNotifier

bp = Blueprint("customer", __name__)


def _cart() -> dict[int, int]:
    return {int(k): v for k, v in session.get("cart", {}).items()}


def _save_cart(cart: dict[int, int]) -> None:
    session["cart"] = {str(k): v for k, v in cart.items() if v > 0}


def _branch() -> Branch:
    branch = db.session.get(Branch, session.get("branch_id") or 0)
    if branch is None:
        abort(redirect(url_for("customer.choose_branch")))
    return branch


@bp.get("/")
def choose_branch():
    return render_template("customer/branches.html", branches=Branch.query.order_by(Branch.name).all())


@bp.post("/branch/<int:branch_id>")
def set_branch(branch_id: int):
    if db.session.get(Branch, branch_id) is None:
        abort(404)
    if session.get("branch_id") != branch_id:
        session["cart"] = {}
    session["branch_id"] = branch_id
    return redirect(url_for("customer.menu"))


@bp.get("/menu")
def menu():
    branch = _branch()
    products = Product.query.order_by(Product.category, Product.name).all()
    categories: dict[str, list[Product]] = {}
    for p in products:
        categories.setdefault(p.category, []).append(p)
    cart = _cart()
    count = sum(cart.values())
    total = sum(db.session.get(Product, pid).price * q for pid, q in cart.items())
    return render_template("customer/menu.html", branch=branch, categories=categories, cart=cart, count=count, total=total)


@bp.post("/cart/<int:product_id>")
def update_cart(product_id: int):
    product = db.session.get(Product, product_id)
    if product is None or not product.available:
        flash("Sorry, that item is not available right now.")
        return redirect(url_for("customer.menu"))
    cart = _cart()
    delta = 1 if request.form.get("op") == "add" else -1
    cart[product_id] = min(10, max(0, cart.get(product_id, 0) + delta))
    _save_cart(cart)
    return redirect(request.form.get("next") or url_for("customer.menu"))


@bp.get("/basket")
def basket():
    branch = _branch()
    cart = _cart()
    lines = [(db.session.get(Product, pid), q) for pid, q in cart.items()]
    total = sum(p.price * q for p, q in lines)
    return render_template("customer/basket.html", branch=branch, lines=lines, total=total)


@bp.route("/checkout", methods=["GET", "POST"])
def checkout():
    branch = _branch()
    cart = _cart()
    if not cart:
        return redirect(url_for("customer.menu"))
    lines = [(db.session.get(Product, pid), q) for pid, q in cart.items()]
    total = sum(p.price * q for p, q in lines)
    slots = SlotService(branch).slots_for_day()
    form = {"name": "", "phone": "", "slot": "", "card": ""}
    error = None

    if request.method == "POST":
        form = {k: request.form.get(k, "") for k in form}
        try:
            slot_start = datetime.fromisoformat(form["slot"]) if form["slot"] else None
            if slot_start is None:
                raise CheckoutError("Please choose a pickup time.")
            service = OrderService(SimulatedCardGateway(), SmsNotifier())
            order = service.place_order(branch, cart, form["name"], form["phone"], slot_start, form["card"])
        except (CheckoutError, PaymentDeclined, ValueError) as exc:
            db.session.rollback()
            error = str(exc) if not isinstance(exc, ValueError) else "Please choose a pickup time."
            slots = SlotService(branch).slots_for_day()
        else:
            session["cart"] = {}
            session.setdefault("my_orders", [])
            session["my_orders"] = [order.number] + session["my_orders"][:4]
            return redirect(url_for("customer.order_status", number=order.number))

    return render_template("customer/checkout.html", branch=branch, lines=lines, total=total,
                           slots=slots, form=form, error=error)


@bp.get("/order/<number>")
def order_status(number: str):
    order = Order.query.filter_by(number=number).first_or_404()
    # the pickup code is only shown on the phone that placed the order
    show_code = number in session.get("my_orders", [])
    return render_template("customer/status.html", order=order, show_code=show_code)
