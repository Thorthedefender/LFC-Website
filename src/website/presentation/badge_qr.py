"""Owning Reg credential presentation; QR encodes only the signed ASCII payload."""
from ..third_party.qrcodegen import QrCode

def badge_qr(credential):
    if type(credential) is not str or not 1<=len(credential)<=2048 or any(not 33<=ord(c)<=126 for c in credential):raise ValueError("INVALID_BADGE_CREDENTIAL")
    qr=QrCode.encode_binary(credential.encode("ascii"),QrCode.Ecc.MEDIUM)
    size=qr.get_size();dimension=size+8;runs=[]
    for y in range(size):
        x=0
        while x<size:
            if not qr.get_module(x,y):x+=1;continue
            start=x
            while x<size and qr.get_module(x,y):x+=1
            length=x-start
            runs.append(f"M{start+4} {y+4}h{length}v1h-{length}z")
    path="".join(runs)
    pixels=dimension*max(1,min(4,320//dimension))
    return f'<svg class="badge-qr" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dimension} {dimension}" width="{pixels}" height="{pixels}" role="img" aria-label="Signed test admission QR" shape-rendering="crispEdges"><rect width="{dimension}" height="{dimension}" fill="#fff"/><path d="{path}" fill="#000"/></svg>'
