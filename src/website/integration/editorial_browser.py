"""Browser-side form bridge to Website's own editorial/media authorities."""
from pathlib import Path
from hmac import compare_digest
from lfc_foundation.data import LocalStore,StoreConfig
from ..editorial.authority import EditorialAuthority
from ..editorial.service import Editorial
from ..media.service import Media

FORMS={
 "draft":("website.content.edit",("page","slug","expected","title","body")),
 "preview":("",("page",)),
 "publish":("website.content.publish",("page","expected")),
 "unpublish":("website.content.publish",("page","expected")),
 "media-metadata":("website.content.edit",("asset","title","alt_text","rights_holder","rights_basis","attribution")),
 "media-publish":("website.content.publish",("asset","expected")),
 "media-unpublish":("website.content.publish",("asset","expected")),
}


class EditorialBrowser:
    def __init__(self,root:Path,authority,*,profile):
        if profile!="test" or not root.is_absolute() or type(authority) is not EditorialAuthority:raise ValueError("TEST_EDITORIAL_REQUIRED")
        self.root,self.authority=root,authority

    def invoke(self,session,command,fields):
        if session.website_token is None or command not in FORMS or set(fields)!=set(FORMS[command][1])|{"csrf"} or not compare_digest(fields["csrf"],session.csrf):
            raise ValueError("INVALID_EDITOR_FORM")
        body={k:v for k,v in fields.items() if k!="csrf"}
        if "expected" in body:
            number=body["expected"]
            if not number.isascii() or not number.isdigit() or len(number)>9:raise ValueError("INVALID_REVISION")
            body["expected"]=int(number)
        with LocalStore(StoreConfig(self.root,"LFC-Website","test")) as store:
            args=(session.token,session.website_token,session.scope)
            if command.startswith("media-"):
                service=Media(store,self.authority);asset=body.pop("asset")
                if command=="media-metadata":state=service.create(*args,asset,**body)
                else:state=service.publication(*args,asset,body["expected"],command=="media-publish")
                return {"state":state,"asset_id":asset}
            service=Editorial(store,self.authority);page=body.pop("page")
            if command=="draft":return {"state":service.draft(*args,page,**body),"page_id":page}
            if command=="preview":return service.preview(*args,page) or {"state":"not-found"}
            return {"state":service.publish(*args,page,body["expected"],published=command=="publish"),"page_id":page}

    def upload(self,session,asset,csrf,raw,declared):
        if session.website_token is None or not compare_digest(csrf,session.csrf):raise ValueError("INVALID_EDITOR_FORM")
        with LocalStore(StoreConfig(self.root,"LFC-Website","test")) as store:
            return {"state":Media(store,self.authority).upload(session.token,session.website_token,session.scope,asset,raw,declared),"asset_id":asset}
