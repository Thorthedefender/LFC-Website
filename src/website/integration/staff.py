"""Exact Staff public publication and protected operations consumers."""
from importlib.resources import files
import json,re
from lfc_foundation.communication import ApiClient,HttpTransport,RetryPolicy,CommunicationError
from lfc_foundation.contracts import compile_contract,validate_payload
from lfc_foundation.security import SecretValue,TlsClientPolicy
from lfc_foundation.values import parse_id
from ..editorial.authority import Scope
from .console import ConsoleDenied

class TaskConflict(RuntimeError):pass


def client(origin,tls,profile):
    if profile!="test" or type(tls) is not TlsClientPolicy or not re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}",origin):
        raise ValueError("TEST_STAFF_API_REQUIRED")
    return ApiClient(HttpTransport(origin,tls_policy=tls),retry=RetryPolicy(attempts=1))


class PublicStaffClient:
    def __init__(self,origin,tls,*,profile,scopes):
        if type(scopes) is not tuple or not scopes or any(type(s) is not Scope for s in scopes):
            raise ValueError("EXPLICIT_EVENT_SCOPES_REQUIRED")
        self.client=client(origin,tls,profile)
        self.scopes=scopes
        self.contract=compile_contract(json.loads(files("website.integration").joinpath("staff-public-program-v1.json").read_text()))

    def projection(self,scope,kind="program"):
        if scope not in self.scopes or kind not in ("program","vendors"):raise ValueError("SCOPE_DENIED")
        operation=self.contract.operation("getPublicProgram" if kind=="program" else "getPublicVendors")
        result=self.client.request("GET",f"/public/v1/events/{scope.event_id}/{kind}",timeout=3).value
        validate_payload(operation.responses["200"],result)
        if result["event_id"]!=scope.event_id:raise ValueError("STAFF_SCOPE_MISMATCH")
        return result


class StaffOperationsClient:
    def __init__(self,origin,tls,*,profile):
        self.client=client(origin,tls,profile)

    def dashboard(self,token,scope):
        if type(token) is not SecretValue or type(scope) is not Scope:raise ValueError("STAFF_PROOF_REQUIRED")
        result=self.client.request("GET",f"/staff/v1/orgs/{scope.org_id}/events/{scope.event_id}/logistics/dashboard",
            authorization="Bearer "+token.reveal_text(),timeout=3).value
        validate_dashboard(result,scope)
        return result

    def advance(self,token,scope,task,expected,target):
        if type(token) is not SecretValue or type(scope) is not Scope:raise ValueError("STAFF_PROOF_REQUIRED")
        parse_id(task)
        if type(expected) is not int or not 0<=expected<=999999999999999 or target not in ("in-progress","completed","cancelled"):
            raise ValueError("INVALID_TASK_TRANSITION")
        try:
            result=self.client.request("POST",f"/staff/v1/orgs/{scope.org_id}/events/{scope.event_id}/logistics/task-advance",
                payload={"task":task,"expected":expected,"target":target},authorization="Bearer "+token.reveal_text(),timeout=3).value
        except CommunicationError as exc:
            if exc.code=="HTTP_ERROR" and exc.status==403:raise ConsoleDenied("TASK_DENIED") from exc
            if exc.code=="HTTP_ERROR" and exc.status==409:raise TaskConflict("OWNING_TASK_CONFLICT") from exc
            raise
        if result!={"state":target}:raise RuntimeError("INVALID_TASK_RESULT")
        return result

    def _notice(self,token,scope,command,identifier,body,expected):
        if type(token) is not SecretValue or type(scope) is not Scope:raise ValueError("STAFF_PROOF_REQUIRED")
        parse_id(identifier)
        result=self.client.request("POST",f"/staff/v1/orgs/{scope.org_id}/events/{scope.event_id}/logistics/{command}",
            payload={"announcement":identifier,**body},authorization="Bearer "+token.reveal_text(),timeout=3).value
        if result!={"state":expected}:raise RuntimeError("INVALID_NOTICE_OUTCOME")
        return result

    def publish_notice(self,token,scope,identifier,title,body):
        if type(title) is not str or type(body) is not str or not 1<=len(title)<=100 or not 1<=len(body)<=1000:raise ValueError("INVALID_NOTICE_TEXT")
        return self._notice(token,scope,"announcement-publish",identifier,{"title":title,"body":body},"published")

    def retract_notice(self,token,scope,identifier):
        return self._notice(token,scope,"announcement-retract",identifier,{},"retracted")


def validate_dashboard(value,scope):
    if (type(value) is not dict or set(value)!={"event_id","tasks","announcements","inventory","truncated"}
            or value["event_id"]!=scope.event_id or type(value["truncated"]) is not bool):
        raise ValueError("INVALID_DASHBOARD")
    specs={"tasks":({"id","title","state","revision"},"title"),"announcements":({"id","title","body"},"title"),
           "inventory":({"id","name","total","available"},"name")}
    for collection,(keys,label) in specs.items():
        rows=value[collection]
        if type(rows) is not list or len(rows)>100:raise ValueError("INVALID_DASHBOARD")
        seen=set()
        for row in rows:
            if type(row) is not dict or set(row)!=keys or type(row[label]) is not str or not 1<=len(row[label])<=100:raise ValueError("INVALID_DASHBOARD")
            parse_id(row["id"])
            if row["id"] in seen:raise ValueError("DUPLICATE_DASHBOARD_ID")
            seen.add(row["id"])
            if collection=="tasks" and (row["state"] not in ("assigned","in-progress","completed","cancelled") or type(row["revision"]) is not int or not 0<=row["revision"]<=999999999999999):raise ValueError("INVALID_DASHBOARD")
            if collection=="announcements" and (type(row["body"]) is not str or not 1<=len(row["body"])<=1000):raise ValueError("INVALID_DASHBOARD")
            if collection=="inventory" and (type(row["total"]) is not int or type(row["available"]) is not int or not 0<=row["available"]<=row["total"]<=10000):raise ValueError("INVALID_DASHBOARD")
