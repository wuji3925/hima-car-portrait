"""从 #17 的 portrait_fit 和 neck_fit 提取 F11 试装所需的颈肩几何，未引入真人任务。"""
import cv2
import numpy as np
from PIL import Image


def _neck_edge(rgba, height):
    """在下巴附近寻找横贯人物的低代价路径。优先透明区和由亮到暗的下颌边。"""
    top, bottom = round(height * .77), round(height * 1.14)
    strip = rgba[top:bottom]
    alpha = strip[:, :, 3].astype(np.float32) / 255
    light = cv2.cvtColor(strip, cv2.COLOR_RGBA2GRAY).astype(np.float32)
    shade = cv2.GaussianBlur(light, (0, 0), max(.7, height / 280))
    gradient = -cv2.Sobel(shade, cv2.CV_32F, 0, 1, ksize=3) / 4
    y = np.arange(top, bottom)[:, None]
    cost = .018 + alpha * (1 - .94 * np.clip(gradient / 30, 0, 1))
    cost += ((y / height - 1.) ** 2) * (4 + 24 * alpha)
    # 从左到右的每一步最多移动两个像素，优先连续边界。
    width = rgba.shape[1]
    back = np.zeros(cost.shape, dtype=np.int8)
    total = cost[:, 0]
    for x in range(1, width):
        padded = np.pad(total, 2, constant_values=np.inf)
        choices = np.stack([padded[i:i + len(total)] + .045 * abs(i - 2) for i in range(5)])
        back[:, x] = np.argmin(choices, axis=0) - 2
        total = cost[:, x] + np.min(choices, axis=0)
    line = np.empty(width, dtype=int)
    line[-1] = int(total.argmin())
    for x in range(width - 1, 0, -1):
        line[x - 1] = line[x] + back[line[x], x]
    line += top
    join = np.where(rgba[line, np.arange(width), 3] > 128)[0]
    if len(join) < 2 or join[-1] - join[0] > height * .68:
        raise ValueError("无法确认颈部连接处")
    return line, int(np.median(join))


def _check_seam(alpha, edge, center, neck, neck_scale, margin):
    """在两层颈宽的中央一半检查覆盖，不能只靠外围单个像素连接。"""
    radius = max(1, int(len(neck) * min(1, neck_scale) / 4))
    x = np.arange(center - radius, center + radius + 1)
    y = np.rint(edge[x]).astype(int) + np.arange(-3, 4)[:, None]
    if np.min(alpha[y, x + margin]) < 192:
        raise ValueError("颈部中央接缝不透明度不足")


def _smooth(t):
    t = np.clip(t, 0., 1.)
    return t * t * (3 - 2 * t)


def _join(layer, height, target):
    width, full = layer.size
    if height < 56 or not .15 <= height / full <= .46:
        raise ValueError("头部尺寸超出颈肩校正范围")
    rgba = np.asarray(layer)
    edge, center = _neck_edge(rgba, height)
    xs = np.arange(width)
    neck = xs[rgba[edge, xs, 3] > 128]
    if neck.size < .1 * height or np.diff(neck).max() > .04 * height:
        raise ValueError("颈部轮廓不连续")
    # 下巴与颈部中心不一定在同一纵线上。用真实颈部中心做缩放锚点。
    edge = cv2.GaussianBlur(edge.astype('float32')[None, :], (0, 0), max(.7, height * .004))[0]
    pivot = float(edge[center])
    scale = (height / target - pivot) / (full - pivot)
    if not .35 <= scale <= 1.95:
        raise ValueError("身体缩放幅度过大")
    # 窄颈在缩身时适度保留宽度，肩线在衣领下方平滑过渡到全身的等比缩放。
    neck_scale = float(np.clip(.21 * height / neck.size, min(1., scale), max(1., scale)))
    neck_scale = float(np.clip(neck_scale, .84 * scale, 1.38 * scale))
    # 只在颈肩附近采用局部变换。其余区域直接等比缩放，避免压扁四肢。
    sw, sh = round(width * scale), round(full * scale)
    left, top = round(center * (1 - scale)), round(pivot * (1 - scale))
    margin = max(0, -left)
    out_w = max(width, left + sw) + margin
    out_h = top + sh
    body = Image.new("RGBa", (out_w, out_h))
    premultiplied = layer.convert("RGBa")
    body.paste(premultiplied.resize((sw, sh), Image.Resampling.LANCZOS), (left + margin, top))
    start = int(edge.min()) - 3
    end = min(out_h, round(pivot + .65 * height))
    # 上边界逐列贴合下颌，在几个像素内柔和叠合。透明区同样用预乘透明度采样。
    y, x = np.mgrid[start:end, -margin:out_w-margin].astype('float32')
    dest_edge = np.interp(x[0], xs, edge).astype('float32')
    weight = 1 - _smooth((y - pivot) / (.59 * height))
    local_scale = scale + (neck_scale - scale) * weight
    # 缩身时先保留下颌两端原有的宽度和高度，再逐渐收窄。
    # 若从切线第一行直接缩窄，斜下巴两侧可能留下悬空的三角形皮肤。
    if scale < 1:
        collar = 1 - _smooth((y - pivot - .02 * height) / (.32 * height))
        collar = collar * (1 - _smooth((np.abs(x - center) - .19 * height) / (.29 * height)))
        local_scale += collar * (1 - local_scale)
    sx = center + (x - center) / local_scale
    base_y = pivot + (y - pivot) / scale
    src_edge = np.interp(sx, xs, edge).astype('float32')
    distance = y - dest_edge
    near = 1 - _smooth((y - pivot) / (.23 * height))
    # 下颌轮廓可含发丝、领口高光等细节。仅用它遮罩，避免逐列扭曲衣领纹理。
    delta = src_edge[:1] - pivot - (dest_edge - pivot) / scale
    offset = cv2.GaussianBlur(delta, (0, 0), .055 * height)
    sy = base_y + near * (offset + .008 * height)
    if scale < 1:
        # 在颈根处先匹配原图，向外缓慢过渡，避免压扁项链或扭曲衬衫。
        sy += collar * (np.minimum(y, pivot) + np.maximum(0, y - pivot) / neck_scale - sy)
    # 肩线与下颌斜率不同，交界处沿颈部内侧向上延展，避免透明裂缝。
    on_neck = (sx >= neck[0]) & (sx <= neck[-1])
    sy = np.where(on_neck, np.maximum(sy, src_edge), sy)
    band = cv2.remap(np.asarray(premultiplied), sx, sy, cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_CONSTANT)
    # 源图的发梢和肩部之间可能只有一条透明缝，颈外不可复制发尾。
    band[(sy < src_edge) | (distance < -2)] = 0
    opacity = np.where(on_neck, 1 - .065 * np.exp(-np.maximum(0, distance) / (.035 * height)), 1)
    band[:, :, :3] = np.rint(band[:, :, :3] * opacity[:, :, None])
    body.paste((0, 0, 0, 0), (0, 0, out_w, start))
    body.paste(Image.frombytes("RGBa", (out_w, end - start), band.tobytes()), (0, start))
    result = body.convert("RGBA")
    head = rgba[:round(edge.max()) + 3].copy()
    mask = _smooth((edge - np.arange(len(head))[:, None] + 1.5) / 3)
    head[:, :, 3] = np.rint(mask * head[:, :, 3])
    result.alpha_composite(Image.fromarray(head), (margin, 0))
    _check_seam(np.asarray(result.getchannel("A")), edge, center, neck, neck_scale, margin)
    result = result.crop(result.getchannel("A").getbbox())
    visible = (np.asarray(result.getchannel("A")) > 128).astype('uint8')
    _, _, stats, _ = cv2.connectedComponentsWithStats(visible)
    if len(stats) < 2:
        raise ValueError("校正后未找到可见主体")
    main = stats[1:][np.argmax(stats[1:, cv2.CC_STAT_AREA])]
    if main[cv2.CC_STAT_HEIGHT] < .93 * result.height:
        raise ValueError("头部与躯干未连通")
    return result, {"scale": round(scale, 5), "neck_scale": round(neck_scale, 5)}
