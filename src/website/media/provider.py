"""Explicit protected upload adapter with separate dual audience proof checks."""
from pathlib import Path
from lfc_foundation.data import LocalStore,StoreConfig
from lfc_foundation.security import SecretValue
from ..editorial.authority import Scope,EditorialAuthority,EditorialDenied
from .service import Media


class MediaProvider:
    def __init__(self,root:Path,authority,*,profile):
        if profile!="test" or not root.is_absolute() or type(authority) is not EditorialAuthority:raise ValueError("TEST_MEDIA_REQUIRED")
        self.root,self.authority=root,authority

    def invoke(self,staff,website,org,event,asset,command,payload,content_type):
        if not (self.root/"website.sqlite3").is_file():return 503,{"code":"UNAVAILABLE"}
        try:
            scope=Scope(org,event)
            with LocalStore(StoreConfig(self.root,"LFC-Website","test")) as store:
                media=Media(store,self.authority);args=(SecretValue(staff.encode()),SecretValue(website.encode()),scope,asset)
                if command=="metadata":
                    if type(payload) is not dict or set(payload)!={"title","alt_text","rights_holder","rights_basis","attribution"}:raise ValueError
                    state=media.create(*args,**payload)
                elif command=="content":
                    state=media.upload(*args,payload,content_type)
                elif command in ("publish","unpublish"):
                    if type(payload) is not dict or set(payload)!={"expected"}:raise ValueError
                    state=media.publication(*args,payload["expected"],command=="publish")
                else:raise ValueError
                return (409,{"state":state}) if state=="conflict" else (200,{"state":state})
        except EditorialDenied:return 403,{"code":"DENIED"}
        except (ValueError,TypeError):return 400,{"code":"INVALID_MEDIA"}
        except Exception:return 503,{"code":"UNAVAILABLE"}
