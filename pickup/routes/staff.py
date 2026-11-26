"""Staff pages: login, order queue, pickup counter."""
from datetime import datetime, timedelta
from functools import wraps

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for

from ..models import Order, OrderStatus, SentMessage, StaffMember, db
from ..services import OrderService, SimulatedCardGateway, SmsNotifier

bp = Blueprint("staff", __name__, url_prefix="/staff")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        g.staff = db.session.get(StaffMember, session.get("staff_id") or 0)
        if g.staff is None:
            return redirect(url_for("staff.login"))
        return view(*args, **kwargs)
    return wrapped


@bp.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        user = StaffMember.query.filter_by(username=request.form.get("username", "").strip()).first()
        if user and user.check_password(request.form.get("password", "")):
            session["staff_id"] = user.id
            return redirect(url_for("staff.queue"))
        error = "Wrong username or password."
    return render_template("staff/login.html", error=error)


@bp.post("/logout")
def logout():
    session.pop("staff_id", None)
    return redirect(url_for("staff.login"))


@bp.get("/queue")
@login_required
def queue():
    branch = g.staff.branch
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    orders = (Order.query.filter(Order.branch_id == branch.id, Order.slot_start >= today,
                                 Order.slot_start < today + timedelta(days=1), Order.status != OrderStatus.COLLECTED)
              .order_by(Order.slot_start, Order.id).all())
    columns = {s: [o for o in orders if o.status is s] for s in (OrderStatus.RECEIVED, OrderStatus.PREPARING, OrderStatus.READY)}
    collected_today = Order.query.filter(Order.branch_id == branch.id, Order.status == OrderStatus.COLLECTED,
                                         Order.slot_start >= today).count()
    return render_template("staff/queue.html", columns=columns, branch=branch, now=datetime.now(),
                           collected_today=collected_today)


@bp.post("/orders/<int:order_id>/advance")
@login_required
def advance(order_id: int):
    order = db.session.get(Order, order_id)
    if order and order.branch_id == g.staff.branch_id and order.status is not OrderStatus.READY:
        OrderService(SimulatedCardGateway(), SmsNotifier()).advance(order)
        if order.status is OrderStatus.READY:
            flash(f"{order.number} is ready – customer notified by SMS.")
    return redirect(url_for("staff.queue"))


@bp.route("/counter", methods=["GET", "POST"])
@login_required
def counter():
    order, error, code = None, None, ""
    if request.method == "POST":
        code = request.form.get("code", "")
        order = OrderService.find_for_pickup(g.staff.branch, code)
        if order is None:
            error = "No open order with this code. Check the code on the customer's phone."
    return render_template("staff/counter.html", order=order, error=error, code=code)


@bp.post("/counter/<int:order_id>/handover")
@login_required
def handover(order_id: int):
    order = db.session.get(Order, order_id)
    if order is None or order.branch_id != g.staff.branch_id:
        return redirect(url_for("staff.counter"))
    if order.status is not OrderStatus.READY:
        flash(f"{order.number} is not ready yet – it is '{order.status.label}'.")
        return redirect(url_for("staff.counter"))
    OrderService(SimulatedCardGateway(), SmsNotifier()).advance(order)
    flash(f"{order.number} handed over to {order.customer.name}.")
    return redirect(url_for("staff.counter"))


@bp.get("/messages")
@login_required
def messages():
    return render_template("staff/messages.html", messages=SentMessage.query.order_by(SentMessage.id.desc()).limit(30).all())
