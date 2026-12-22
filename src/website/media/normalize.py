"""Audited Pillow adapter, re-encode accepted still images, strip all source metadata."""
from io import BytesIO
import warnings

MAX_INPUT=2*1024*1024
MAX_OUTPUT=8*1024*1024
MAX_PIXELS=4*1024*1024


def normalize(raw,declared):
    if type(raw) is not bytes or not 0<len(raw)<=MAX_INPUT or declared not in ("image/png","image/jpeg"):
        raise ValueError("MEDIA_INPUT_INVALID")
    # Imported only for upload; independently hash-locked optional decoder dependency.
    import PIL
    from PIL import Image,UnidentifiedImageError
    if PIL.__version__!="13.0.0":raise RuntimeError("MEDIA_DECODER_VERSION")
    expected="PNG" if declared=="image/png" else "JPEG"
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error",Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw),formats=[expected]) as probe:
                if probe.format!=expected or getattr(probe,"is_animated",False) or getattr(probe,"n_frames",1)!=1:
                    raise ValueError("MEDIA_TYPE_INVALID")
                width,height=probe.size
                if not 1<=width<=2048 or not 1<=height<=2048 or width*height>MAX_PIXELS:raise ValueError("MEDIA_DIMENSIONS")
                probe.verify()
            with Image.open(BytesIO(raw),formats=[expected]) as image:
                image.load()
                alpha=image.mode in ("RGBA","LA") or "transparency" in image.info
                mode="RGBA" if alpha else "RGB"
                # New pixel-only object, not the original decoder object/metadata.
                fresh=Image.new(mode,image.size)
                fresh.paste(image.convert(mode))
                out=BytesIO();fresh.save(out,format="PNG",compress_level=6)
                data=out.getvalue()
        if not 0<len(data)<=MAX_OUTPUT:raise ValueError("MEDIA_OUTPUT_LIMIT")
        return data,width,height
    except (UnidentifiedImageError,Image.DecompressionBombError,Image.DecompressionBombWarning,OSError,SyntaxError) as exc:
        raise ValueError("MEDIA_INVALID") from exc
