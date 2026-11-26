"""Customer display (TV in the branch): order numbers being prepared and ready for pickup."""
from datetime import datetime, timedelta

from flask import Blueprint, render_template

from ..models import Branch, Order, OrderStatus, db

bp = Blueprint("display", __name__, url_prefix="/display")


@bp.get("/<int:branch_id>")
def board(branch_id: int):
    branch = db.get_or_404(Branch, branch_id)
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    base = Order.query.filter(Order.branch_id == branch.id, Order.slot_start >= today,
                              Order.slot_start < today + timedelta(days=1))
    preparing = base.filter(Order.status.in_([OrderStatus.RECEIVED, OrderStatus.PREPARING])).order_by(Order.slot_start).all()
    ready = base.filter(Order.status == OrderStatus.READY).order_by(Order.ready_at).all()
    return render_template("display/board.html", branch=branch, preparing=preparing, ready=ready, now=datetime.now())
