"""按需解码浏览器无法预览的 HEIC。原始文件只进入内存。"""
from io import BytesIO

from PIL import Image


def decode_heic(data: bytes) -> bytes:
    if not data or len(data) > 3 * 1024 * 1024:
        raise ValueError("请选择 3 MB 以内的 HEIC 照片或改用 JPG。")
    try:
        import pillow_heif
    except (ImportError, OSError):
        raise ValueError("该站点暂不支持 HEIC 解码，请改用 JPG。") from None

    try:
        # 独立解码，避免全局注册 Pillow 插件改变常规照片上传路径。
        if pillow_heif.get_file_mimetype(data) not in ("image/heic", "image/heif"):
            raise ValueError
        source = pillow_heif.open_heif(data)
        width, height = source.size
        if min(width, height) < 1 or width * height > 40_000_000:
            raise ValueError
        # libheif 应用容器方向。只取主图，统一使用白底，与前端 canvas 保持一致。
        image = source.to_pillow()
        image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        clean = Image.new("RGB", image.size, "white")
        clean.paste(image, mask=image.getchannel("A") if "A" in image.getbands() else None)
        out = BytesIO()
        clean.save(out, "JPEG", quality=90)
        return out.getvalue()
    except (EOFError, IndexError, OSError, RuntimeError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValueError("HEIC 图像过大或无法解码，请改用较小的 JPG。") from None
