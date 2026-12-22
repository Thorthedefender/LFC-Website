"""Foundation-backed lifecycle, local health and readiness."""
from importlib.resources import files
import json
from lfc_foundation.contracts import compile_contract, validate_payload
from lfc_foundation.framework import Application, ComponentSpec
from lfc_foundation.version import VERSION as FOUNDATION_VERSION
from . import VERSION


class ContractComponent:
    def __init__(self):
        self.contract=None

    def start(self,context):
        context.checkpoint()
        self.contract=compile_contract(json.loads(files("website").joinpath("health-contract.json").read_text()))
        if self.contract.provider!="LFC-Website":raise ValueError("Unexpected provider")

    def stop(self,context):
        self.contract=None

    def healthy(self,context):
        return self.contract is not None


class WebsiteRuntime:
    def __init__(self,config):
        self.profile=config.profile
        self.component=ContractComponent()
        self.app=Application(config)
        self.app.add_component(ComponentSpec("website-contract",self.component))

    def start(self):return self.app.start()
    def stop(self):return self.app.stop()

    def report(self,readiness=False):
        result={"service":"LFC-Website","version":VERSION,"foundation_version":FOUNDATION_VERSION,
                "ready":self.app.health()["ready"],"profile":self.profile,"network_scope":"loopback-only"}
        code=503 if readiness and not result["ready"] else 200
        if self.component.contract is not None:
            validate_payload(self.component.contract.operation("getReadiness" if readiness else "getHealth").responses[str(code)],result)
        return code,result
