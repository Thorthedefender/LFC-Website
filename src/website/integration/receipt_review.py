"""Shared exact receipt/line consistency checks for attendee badge forms."""
from lfc_foundation.values import parse_id

def _validate_recorded_receipt(value):
    """A structurally valid provider payload need not describe a coherent receipt."""
    def amount(row,key):
        number=row[key]
        if type(number) is not int or not 0<=number<=9007199254740991:
            raise ValueError("INCONSISTENT_RECEIPT")
        return number

    subtotal,discount,tax,fee,total,captured,refunded,net=(
        amount(value,key) for key in ("subtotal_minor","discount_minor","tax_minor","fee_minor",
                                     "total_minor","captured_minor","refunded_minor","net_paid_minor"))
    payment=value["payment_status"]
    coherent_payment=(payment=="not-required" and total==captured==refunded==0
        or payment=="captured" and total>0 and captured==total and refunded<captured
        or payment=="refunded" and total>0 and captured==total and refunded==captured)
    if (value["status"]!="confirmed" or value["currency"]!="USD" or discount>subtotal
        or subtotal-discount+tax+fee!=total or captured-refunded!=net or not coherent_payment):
        raise ValueError("INCONSISTENT_RECEIPT")
    items=value["items"]
    if type(items) is not list or len(items)>20:raise ValueError("INCONSISTENT_RECEIPT")
    line_subtotals=line_discounts=0
    for item in items:
        if type(item) is not dict or not 1<=amount(item,"quantity")<=10:
            raise ValueError("INCONSISTENT_RECEIPT")
        sub,disc,line_total=(amount(item,key) for key in ("subtotal_minor","discount_minor","total_minor"))
        if disc>sub or sub-disc!=line_total:raise ValueError("INCONSISTENT_RECEIPT")
        line_subtotals+=sub;line_discounts+=disc
    if items and (line_subtotals!=subtotal or line_discounts!=discount):
        raise ValueError("INCONSISTENT_RECEIPT")


def _reviewed_badge_lines(value,lines):
    """Hold actions when two owning observations cannot be compared safely.

    Both owning responses order lines by hold ID, but receipt line items
    deliberately do not expose hold IDs. Compare their quantity sequence,
    the order reference and state; final eligibility remains with Reg.
    """
    if (type(lines) is not dict or set(lines)!={"order_id","state","lines"}
            or lines["order_id"]!=value["order_id"] or lines["state"]!=value["status"]):
        return None
    rows=lines["lines"]
    if type(rows) is not list or len(rows)>20:return None
    refs=[]
    for line in rows:
        if (type(line) is not dict or set(line)!={"hold_id","quantity"}
                or type(line["quantity"]) is not int or not 1<=line["quantity"]<=10):
            return None
        try:refs.append(parse_id(line["hold_id"]))
        except ValueError:return None
    if refs!=sorted(set(refs)):return None
    items=value["items"]
    if (type(items) is not list or len(items)>20 or
            any(type(item) is not dict or type(item.get("quantity")) is not int for item in items)
            or [row["quantity"] for row in rows]!=[item["quantity"] for item in items]):
        return None
    return rows


def confirmed_badge_rows(client,session,order_id):
    """Read current owning receipt and line facts; never use local cart IDs."""
    value=client.receipt(session.token,session.reg_session,order_id)
    if type(value) is not dict or value.get("order_id")!=order_id or value.get("receipt_available") is not True:
        return None
    _validate_recorded_receipt(value)
    if value["refunded_minor"]!=0:return None
    lines=client.command(session.token,"order-lines",session.bind({"order_id":order_id}))
    return _reviewed_badge_lines(value,lines)
