"""Exact form-to-owning-console adapter, no arbitrary command or input payload."""
from hmac import compare_digest
from lfc_foundation.values import new_id,parse_id
from ..presentation.console import FORMS,NUMERIC,BOOL


def invoke_form(client,session,section,fields):
    command=fields.get("command")
    allowed={key:(permission,expected) for key,permission,expected,_ in FORMS.get(section,())}
    if command not in allowed or set(fields)!={"csrf","command",*allowed[command][1]} or not compare_digest(fields["csrf"],session.csrf):
        raise ValueError("INVALID_FORM")
    body={k:fields[k] for k in allowed[command][1]}
    for key,value in tuple(body.items()):
        if key in NUMERIC:
            if not value.isascii() or not value.isdigit() or len(value)>15:raise ValueError("INVALID_NUMBER")
            body[key]=int(value)
        if key in BOOL:
            if value not in ("true","false"):raise ValueError("INVALID_BOOLEAN")
            body[key]=value=="true"
    if command=="desk-refund-request":
        # Existing exact request command only. A new transport operation is
        # not a new owning refund when the staff reuses the request reference.
        resource=body["request_id"];payment=body["payment_id"];amount=body["amount_minor"]
        if any(str(parse_id(x))!=x for x in (resource,payment)) or type(amount) is not int or not 1<=amount<=999999999999999:
            raise ValueError("INVALID_REFUND_REQUEST")
        payload={"action":"refund-request","resource":resource,"body":{"payment_id":payment,"amount_minor":amount},"operation_id":new_id()}
        envelope=client.call(session.token,session.scope,"desk",payload,session.reg_token)
        if type(envelope) is not dict or type(envelope.get("delivery")) is not str:
            raise RuntimeError("INVALID_REFUND_RECEIPT")
        delivery=envelope["delivery"];state=None
        if delivery=="responded":
            row=envelope.get("result")
            if set(envelope)!={"delivery","result"} or type(row) is not dict or set(row)!={"status"} or type(row["status"]) is not str or row["status"] not in ("requested","approved","submitted","settled","conflict","unavailable"):
                raise RuntimeError("INVALID_REFUND_RECEIPT")
            state=row["status"]
        elif set(envelope)!={"delivery"} or delivery not in ("pending","unknown","rejected","conflict"):
            raise RuntimeError("INVALID_REFUND_RECEIPT")
        return {"refund_request":resource,"payment":payment,"amount_minor":amount,"delivery":delivery,"state":state}
    if command.startswith("desk-"):
        action=command.removeprefix("desk-")
        if action in ("lookup","adjust"):
            resource=body.pop("attendee_id")
        elif action=="checkin":resource=body.pop("scan_id")
        elif action=="reissue":resource=body.pop("badge_id")
        else:resource=body.pop("request_id")
        body={"action":action,"resource":resource,"body":body,"operation_id":new_id()};command="desk"
    if section=="applications":
        for key in ("application","pool") if command=="vendor-apply" else ("application",):
            if str(parse_id(body[key]))!=body[key]:raise ValueError("INVALID_APPLICATION_REFERENCE")
        result=client.call(session.token,session.scope,command,body,session.reg_token)
        if type(result) is not dict or set(result)!={"state"} or result["state"] not in ("pending","approved","rejected","conflict","unavailable"):
            raise RuntimeError("INVALID_APPLICATION_RECEIPT")
        # Console returns state only. The exact reference is the submitted
        # request identity, not a separate assertion of allocation or payment.
        return {"application":body["application"],"submission":command,"state":result["state"]}
    return client.call(session.token,session.scope,command,body,session.reg_token)
