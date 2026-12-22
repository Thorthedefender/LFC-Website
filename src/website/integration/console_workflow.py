"""Exact form-to-owning-console adapter, no arbitrary command or input payload."""
from hmac import compare_digest
from lfc_foundation.values import new_id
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
    if command.startswith("desk-"):
        action=command.removeprefix("desk-")
        if action in ("lookup","adjust"):
            resource=body.pop("attendee_id")
        elif action=="checkin":resource=body.pop("scan_id")
        elif action=="reissue":resource=body.pop("badge_id")
        else:resource=body.pop("request_id")
        body={"action":action,"resource":resource,"body":body,"operation_id":new_id()};command="desk"
    return client.call(session.token,session.scope,command,body,session.reg_token)
