"""Independent OS zbar barcode decode for test only, no runtime dependency."""
import ctypes as C
from ctypes.util import find_library

def decode_pgm(path):
    header,dims,maxval,raw=path.read_bytes().split(b"\n",3)
    assert header==b"P5" and maxval==b"255"
    w,h=map(int,dims.split());assert 0<w<=3000 and w==h and len(raw)==w*h
    lib=C.CDLL(find_library("zbar") or "libzbar.so.0")
    def api(name,result,*args):
        f=getattr(lib,name);f.restype=result;f.argtypes=list(args);return f
    vp=C.c_void_p;uint=C.c_uint
    scanner=api("zbar_image_scanner_create",vp)()
    image=api("zbar_image_create",vp)()
    try:
        assert scanner and image
        assert api("zbar_image_scanner_set_config",C.c_int,vp,C.c_int,C.c_int,C.c_int)(scanner,0,0,1)==0
        api("zbar_image_set_format",None,vp,C.c_ulong)(image,int.from_bytes(b"Y800","little"))
        api("zbar_image_set_size",None,vp,uint,uint)(image,w,h)
        pixels=C.create_string_buffer(raw)
        api("zbar_image_set_data",None,vp,vp,C.c_ulong,vp)(image,C.cast(pixels,vp),len(raw),None)
        assert api("zbar_scan_image",C.c_int,vp,vp)(scanner,image)==1
        symbol=api("zbar_image_first_symbol",vp,vp)(image);assert symbol
        length=api("zbar_symbol_get_data_length",uint,vp)(symbol)
        data=api("zbar_symbol_get_data",vp,vp)(symbol)
        return C.string_at(data,length)
    finally:
        if image:api("zbar_image_destroy",None,vp)(image)
        if scanner:api("zbar_image_scanner_destroy",None,vp)(scanner)
