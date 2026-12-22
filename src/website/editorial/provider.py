"""Explicit dual-proof test API, each call opens only Website-owned content."""
from pathlib import Path
from lfc_foundation.data import LocalStore,StoreConfig,DataError
from lfc_foundation.security import SecretValue
from .authority import Scope,EditorialDenied,EditorialAuthority
from .service import Editorial

COMMANDS={"draft":("slug","expected","title","body"),"preview":(),"publish":("expected",),"unpublish":("expected",)}


class EditorialProvider:
    def __init__(self,root:Path,authority:EditorialAuthority,*,profile):
        if profile!="test" or not root.is_absolute() or type(authority) is not EditorialAuthority:
            raise ValueError("TEST_EDITORIAL_REQUIRED")
        self.root,self.authority=root,authority

    def invoke(self,staff,website,org,event,page,command,body):
        fields=COMMANDS.get(command)
        if fields is None or type(body) is not dict or set(body)!=set(fields):return 400,{"code":"INVALID_REQUEST"}
        if not (self.root/"website.sqlite3").is_file():return 503,{"code":"UNAVAILABLE"}
        try:
            scope=Scope(org,event);st=SecretValue(staff.encode());wt=SecretValue(website.encode())
            with LocalStore(StoreConfig(self.root,"LFC-Website","test")) as store:
                editorial=Editorial(store,self.authority)
                args=(st,wt,scope,page)
                if command=="draft":result=editorial.draft(*args,body["slug"],body["expected"],body["title"],body["body"])
                elif command=="preview":result=editorial.preview(*args)
                else:result=editorial.publish(*args,body["expected"],published=command=="publish")
                if result is None:return 404,{"code":"NOT_FOUND"}
                if result=="conflict":return 409,{"code":"CONFLICT"}
                return 200,{"state":result} if type(result) is str else result
        except EditorialDenied:return 403,{"code":"DENIED"}
        except (ValueError,TypeError):return 400,{"code":"INVALID_REQUEST"}
        except (DataError,RuntimeError):return 503,{"code":"UNAVAILABLE"}
