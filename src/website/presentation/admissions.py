"""Staff-only read presentation of explicitly supplied owning TEST observations."""
from html import escape
from lfc_foundation.security import SecretValue
from ..integration.staff_sessions import StaffSession
from ..integration.admission_observation import validate_observation

# This is only a presentation freshness threshold, not a provider SLA.
FRESH_SECONDS=60

def panel(value,session,context,now,event_id):
    if value is None:return ""
    # Caller must have actually fetched the observation through owning Reg
    # authorization. These scope/session checks cannot replace that gate.
    opening='<section aria-label="Recorded admissions"><h2>Recorded admissions (TEST)</h2>'
    unavailable=opening+'<p>Admission observation unavailable.</p></section>'
    try:
        if (type(session) is not StaffSession or type(context) is not dict or
            type(session.reg_token) is not SecretValue or type(now) is not int or
            type(session.expires) is not int or type(context["expires_at_epoch"]) is not int or
            now>=session.expires or now>=context["expires_at_epoch"] or context["staff_mfa"] is not True or
            (context["org_id"],context["event_id"])!=(session.scope.org_id,session.scope.event_id) or
            event_id!=session.scope.event_id):return unavailable
        o,age=validate_observation(value,session.scope.org_id,session.scope.event_id,now)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return unavailable
    stamp='<p>Observed at <time datetime="'+escape(o["as_of"],quote=True)+'">'+escape(o["as_of"])+'</time>.</p>'
    if age>FRESH_SECONDS:
        return opening+stamp+'<p>Stale observation. Refresh before relying on counts.</p></section>'
    if not o["record_integrity"]:
        return opening+stamp+'<p>Record integrity unavailable; throughput counts withheld pending review.</p></section>'
    body=opening+stamp+'<div class="table-wrap"><table><caption>Registration recorded check-in activity</caption><thead><tr>'
    body+='<th scope="col">Window</th><th scope="col">Unique confirmed</th><th scope="col">Direct recorded</th><th scope="col">Offline reconciled</th><th scope="col">Duplicates</th><th scope="col">Rejected</th></tr></thead><tbody>'
    for key,label in (("last_1m","Last 1 minute"),("last_5m","Last 5 minutes"),("last_60m","Last 60 minutes"),("all","All recorded")):
        row=o["windows"][key]
        body+='<tr><th scope="row">'+label+'</th>'+''.join('<td>'+str(row[k])+'</td>' for k in (
            "unique_confirmed_badges","direct_confirmed_badges","reconciled_confirmed_badges","duplicate_rows","rejected_rows"))+'</tr>'
    body+='</tbody></table></div>'
    rate={"elevated":"Elevated direct recorded activity","not-elevated":"Direct recorded activity not elevated",
          "insufficient-baseline":"Not enough prior direct records for a rate comparison",
          "unavailable":"Rate comparison unavailable"}[o["direct_recording_rate"]["status"]]
    body+='<p><strong>'+rate+'</strong></p><p>Offline reconciled records reflect server synchronization, not arrival time. Lane breakdown and actual arrival time are unverified. These counts do not measure queue length or wait time.</p></section>'
    return body
