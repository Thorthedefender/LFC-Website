"""Scoped browser editor and normalized media upload forms."""
from html import escape
from .pages import layout
from .registration import hidden
from .console import safe_value
from ..integration.editorial_browser import FORMS


def editorial_browser_page(session,context,result=None):
    hints=set(context["scope_hints"])
    body='<p>Editing and publication are separately authorized by current Staff grants and Website policy. Development fixtures only.</p>'
    if result is not None:body+='<section aria-label="Authoritative result">'+safe_value(result)+'</section>'
    for command,(permission,fields) in FORMS.items():
        if permission and permission not in hints:continue
        body+='<form method="post" action="/staff/editorial">'+hidden("csrf",session.csrf)+hidden("command",command)
        for field in fields:
            ident=command+"-"+field
            body+='<label for="'+ident+'">'+escape(field.replace("_"," ").title())+'</label>'
            if field=="body":body+='<textarea required maxlength="12000" id="'+ident+'" name="body"></textarea>'
            elif field=="rights_basis":body+='<select id="'+ident+'" name="rights_basis"><option value="owned-by-lfc">Owned by LFC</option><option value="licensed-for-use">Licensed for use</option><option value="public-domain-test">Public-domain fixture</option></select>'
            else:body+='<input required maxlength="200" id="'+ident+'" name="'+field+'">'
        body+='<button class="button" type="submit">'+escape(command.replace("-"," ").title())+'</button></form>'
    if "website.content.edit" in hints:
        body+=('<form method="post" action="/staff/media-upload" enctype="multipart/form-data">'+hidden("csrf",session.csrf)+
            '<label for="media-asset">Asset ID (metadata created first)</label><input id="media-asset" name="asset" required maxlength="36">'+
            '<label for="media-file">PNG or JPEG test image (2 MiB max)</label><input id="media-file" type="file" name="file" accept="image/png,image/jpeg" required><button class="button" type="submit">Upload normalized image</button></form>')
    return layout("/staff","Editorial and media",body,realm="staff")
