"""Frame-relative control locations and unambiguous OCR label lookup."""

import io
import re
import struct

from .device import PNG_MAGIC


REFERENCE_SIZE = (1264, 1680)
# Icon-only controls on the Oasis reference layout. Text controls use OCR.
ICON_POINTS = {
    ("kmux", "settings_tab"): (1155, 165),
    ("kmux", "overlay_close"): (1170, 248),
    ("kfin", "settings_gear"): (1162, 198),
    ("kfin", "home_button"): (73, 198),
}


def frame_size(png):
    if not png.startswith(PNG_MAGIC) or len(png) < 24 or png[12:16] != b"IHDR":
        raise AssertionError("framebuffer is not a PNG with dimensions")
    width, height = struct.unpack(">II", png[16:24])
    if width <= 0 or height <= 0:
        raise AssertionError("invalid framebuffer dimensions")
    return width, height


def icon_point(png, app, control):
    """Scale a measured icon point only for the same framebuffer aspect ratio."""
    width, height = frame_size(png)
    base_width, base_height = REFERENCE_SIZE
    if abs(width / height - base_width / base_height) > .02:
        raise AssertionError("unexpected framebuffer aspect ratio for icon control")
    x, y = ICON_POINTS[app, control]
    return round(x * width / base_width), round(y * height / base_height)


def _parts(value):
    return re.findall(r"[a-z0-9]+", value.lower())


def text_points(words, phrase, region=None):
    """Return centers of same-line phrase matches, optionally within a frame_region()."""
    wanted = _parts(phrase)
    if not wanted:
        raise ValueError("empty OCR phrase")
    points = []
    for index in range(len(words) - len(wanted) + 1):
        group = words[index:index + len(wanted)]
        if [_parts(item["text"]) for item in group] != [[part] for part in wanted]:
            continue
        centers = [int(item["top"]) + int(item["height"]) // 2 for item in group]
        heights = [int(item["height"]) for item in group]
        if max(centers) - min(centers) > max(heights) // 2:
            continue
        if any(int(right["left"]) < int(left["left"]) + int(left["width"]) or
               int(right["left"]) - int(left["left"]) - int(left["width"]) >
               4 * max(int(left["height"]), int(right["height"]))
               for left, right in zip(group, group[1:])):
            continue
        x0 = min(int(item["left"]) for item in group)
        x1 = max(int(item["left"]) + int(item["width"]) for item in group)
        y0 = min(int(item["top"]) for item in group)
        y1 = max(int(item["top"]) + int(item["height"]) for item in group)
        x, y = (x0 + x1) // 2, (y0 + y1) // 2
        if region is not None:
            width, height, left, top, right, bottom = region
            if not (left * width <= x <= right * width and
                    top * height <= y <= bottom * height):
                continue
        points.append((x, y))
    return points


def text_point(words, phrase, region=None):
    points = text_points(words, phrase, region)
    if len(points) != 1:
        raise RuntimeError("expected one visible {!r}; found {}".format(phrase, len(points)))
    return points[0]


def token_points(words, token, region=None):
    """Find a single OCR word while ignoring punctuation (for stock symbols)."""
    wanted = "".join(_parts(token))
    if not wanted:
        raise ValueError("empty OCR token")
    points = []
    for item in words:
        if "".join(_parts(item["text"])) != wanted:
            continue
        x = int(item["left"]) + int(item["width"]) // 2
        y = int(item["top"]) + int(item["height"]) // 2
        if region is not None:
            width, height, left, top, right, bottom = region
            if not (left * width <= x <= right * width and
                    top * height <= y <= bottom * height):
                continue
        points.append((x, y))
    return points


def frame_region(png, left=0, top=0, right=1, bottom=1):
    """Return (width, height, left, top, right, bottom); bounds are fractions of the frame."""
    return (*frame_size(png), left, top, right, bottom)


def kpod_control(png, geometry, control):
    """Return a transport control's center and whether its selection mark is dark."""
    from PIL import Image
    image = Image.open(io.BytesIO(png)).convert("L")
    width, height = image.size
    pixels = list(image.getdata())
    if not geometry.window_rule_present(width, height, pixels):
        raise AssertionError("kpod player chrome is not visible")
    buttons = geometry.find_transport(width, height, pixels)
    if not buttons or control not in buttons:
        raise AssertionError("kpod transport row could not be measured")
    point = buttons[control]
    mark_x = point[0] - 44
    if not (0 <= mark_x < width and 0 <= point[1] < height):
        raise AssertionError("kpod selection mark is outside framebuffer")
    return point, pixels[point[1] * width + mark_x] < 80


def kpod_upnext(png, geometry):
    return kpod_control(png, geometry, "upnext")


def ksync_form_submit(png, cancel_point):
    """Return the Add button's position, a fixed offset left of Cancel."""
    width, height = frame_size(png)
    if abs(width / height - REFERENCE_SIZE[0] / REFERENCE_SIZE[1]) > .02:
        raise AssertionError("unexpected framebuffer aspect ratio for form control")
    x = cancel_point[0] - round(220 * width / REFERENCE_SIZE[0])
    y = cancel_point[1]
    if not (0 <= x < cancel_point[0] < width and 0 <= y < height):
        raise AssertionError("ksync form control is outside framebuffer")
    return x, y
