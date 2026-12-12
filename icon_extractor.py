import base64
import ctypes
import ctypes.wintypes as wt
import hashlib
import io
import os
from typing import Optional
from urllib.parse import urlparse

import requests
from PIL import Image, ImageDraw, ImageFont

from config_store import ICON_CACHE_DIR

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
ole32 = ctypes.WinDLL("ole32", use_last_error=True)

SHGFI_ICON = 0x000000100
SHGFI_LARGEICON = 0x000000000
SHGFI_SYSICONINDEX = 0x000004000
SHGFI_USEFILEATTRIBUTES = 0x000000010

SHIL_EXTRALARGE = 2
SHIL_JUMBO = 4
ILD_TRANSPARENT = 0x00000001

DIB_RGB_COLORS = 0
BI_RGB = 0

MAX_PATH = 260


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_uint8 * 8),
    ]


IID_IImageList = GUID(
    0x46EB5926,
    0x582E,
    0x4017,
    (ctypes.c_uint8 * 8)(0x9F, 0xDF, 0xE8, 0x99, 0x8D, 0xAA, 0x09, 0x50),
)


class SHFILEINFOW(ctypes.Structure):
    _fields_ = [
        ("hIcon", wt.HICON),
        ("iIcon", ctypes.c_int),
        ("dwAttributes", wt.DWORD),
        ("szDisplayName", wt.WCHAR * MAX_PATH),
        ("szTypeName", wt.WCHAR * 80),
    ]


class ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wt.BOOL),
        ("xHotspot", wt.DWORD),
        ("yHotspot", wt.DWORD),
        ("hbmMask", wt.HBITMAP),
        ("hbmColor", wt.HBITMAP),
    ]


class BITMAP(ctypes.Structure):
    _fields_ = [
        ("bmType", wt.LONG),
        ("bmWidth", wt.LONG),
        ("bmHeight", wt.LONG),
        ("bmWidthBytes", wt.LONG),
        ("bmPlanes", wt.WORD),
        ("bmBitsPixel", wt.WORD),
        ("bmBits", ctypes.c_void_p),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


shell32.SHGetFileInfoW.argtypes = [
    wt.LPCWSTR,
    wt.DWORD,
    ctypes.POINTER(SHFILEINFOW),
    wt.UINT,
    wt.UINT,
]
shell32.SHGetFileInfoW.restype = ctypes.c_size_t

shell32.SHGetImageList.argtypes = [ctypes.c_int, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
shell32.SHGetImageList.restype = ctypes.c_long

user32.PrivateExtractIconsW.argtypes = [
    wt.LPCWSTR,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.POINTER(wt.HICON),
    ctypes.POINTER(wt.UINT),
    wt.UINT,
    wt.UINT,
]
user32.PrivateExtractIconsW.restype = wt.UINT

user32.GetIconInfo.argtypes = [wt.HICON, ctypes.POINTER(ICONINFO)]
user32.GetIconInfo.restype = wt.BOOL

user32.DestroyIcon.argtypes = [wt.HICON]
user32.DestroyIcon.restype = wt.BOOL

user32.GetDC.argtypes = [wt.HWND]
user32.GetDC.restype = wt.HDC

user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.ReleaseDC.restype = ctypes.c_int

gdi32.GetObjectW.argtypes = [wt.HGDIOBJ, ctypes.c_int, ctypes.c_void_p]
gdi32.GetObjectW.restype = ctypes.c_int

gdi32.GetDIBits.argtypes = [
    wt.HDC,
    wt.HBITMAP,
    wt.UINT,
    wt.UINT,
    ctypes.c_void_p,
    ctypes.POINTER(BITMAPINFO),
    wt.UINT,
]
gdi32.GetDIBits.restype = ctypes.c_int

gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteObject.restype = wt.BOOL


def _com_release(ptr: ctypes.c_void_p) -> None:
    if not ptr:
        return
    try:
        vtable = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        release_fn = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])
        release_fn(ptr)
    except Exception:
        pass


def _imagelist_get_icon(ilist_ptr: ctypes.c_void_p, index: int) -> Optional[int]:
    if not ilist_ptr:
        return None
    try:
        vtable = ctypes.cast(ilist_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        # IImageList::GetIcon is vtable index 10
        get_icon_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_uint,
            ctypes.POINTER(wt.HICON),
        )(vtable[10])
        hicon = wt.HICON()
        hr = get_icon_fn(ilist_ptr, index, ILD_TRANSPARENT, ctypes.byref(hicon))
        if hr == 0 and hicon.value:
            return int(hicon.value)
    except Exception:
        pass
    return None


def _get_bitmap_bgra(hdc: int, hbmp: int, width: int, height: int) -> bytes:
    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = width
    bmi.bmiHeader.biHeight = -height  # top-down DIB
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = BI_RGB
    buf = ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(hdc, wt.HBITMAP(hbmp), 0, height, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
    return buf.raw


def _hicon_to_pil(hicon: int) -> Optional[Image.Image]:
    """Convert a Win32 HICON into a clean RGBA PIL Image."""
    ii = ICONINFO()
    if not user32.GetIconInfo(wt.HICON(hicon), ctypes.byref(ii)):
        return None
    hdc = user32.GetDC(None)
    try:
        bm = BITMAP()
        if ii.hbmColor:
            gdi32.GetObjectW(ii.hbmColor, ctypes.sizeof(bm), ctypes.byref(bm))
            w, h = bm.bmWidth, abs(bm.bmHeight)
            if w <= 0 or h <= 0:
                return None
            color_raw = _get_bitmap_bgra(hdc, ii.hbmColor, w, h)
            img = Image.frombuffer("RGBA", (w, h), color_raw, "raw", "BGRA", 0, 1).copy()

            # Check if alpha channel is completely 0 (legacy icons rely on hbmMask)
            alpha = img.getchannel("A")
            if alpha.getextrema() == (0, 0) and ii.hbmMask:
                mask_raw = _get_bitmap_bgra(hdc, ii.hbmMask, w, h)
                mask_img = Image.frombuffer("RGBA", (w, h), mask_raw, "raw", "BGRA", 0, 1)
                # White (255) in AND mask means transparent; black (0) means opaque
                inv_alpha = mask_img.getchannel("R").point(lambda p: 0 if p > 128 else 255)
                img.putalpha(inv_alpha)
            return img
        elif ii.hbmMask:
            gdi32.GetObjectW(ii.hbmMask, ctypes.sizeof(bm), ctypes.byref(bm))
            w, h = bm.bmWidth, abs(bm.bmHeight) // 2
            if w <= 0 or h <= 0:
                return None
            mask_raw = _get_bitmap_bgra(hdc, ii.hbmMask, w, h * 2)
            full = Image.frombuffer("RGBA", (w, h * 2), mask_raw, "raw", "BGRA", 0, 1)
            and_mask = full.crop((0, 0, w, h)).getchannel("R")
            xor_mask = full.crop((0, h, w, h * 2))
            inv_alpha = and_mask.point(lambda p: 0 if p > 128 else 255)
            xor_mask.putalpha(inv_alpha)
            return xor_mask
        return None
    finally:
        if hdc:
            user32.ReleaseDC(None, hdc)
        if ii.hbmColor:
            gdi32.DeleteObject(ii.hbmColor)
        if ii.hbmMask:
            gdi32.DeleteObject(ii.hbmMask)


def _normalize_icon_canvas(img: Image.Image, target_box: int = 84, canvas_size: int = 96) -> Image.Image:
    """Trim oversized transparent borders (common on SHIL_JUMBO) and center on 96x96 canvas."""
    rgba = img.convert("RGBA")
    bbox = rgba.getbbox()
    if bbox:
        cropped = rgba.crop(bbox)
    else:
        cropped = rgba

    cw, ch = cropped.size
    if cw == 0 or ch == 0:
        return Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))

    scale = min(target_box / cw, target_box / ch)
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    ox = (canvas_size - nw) // 2
    oy = (canvas_size - nh) // 2
    canvas.paste(resized, (ox, oy), resized)
    return canvas


def _resolve_shortcut_target(path: str) -> str:
    """If path is a .lnk file, return icon source or target path via WScript.Shell."""
    if not path.lower().endswith(".lnk"):
        return path
    try:
        import win32com.client

        shell = win32com.client.Dispatch("WScript.Shell")
        sc = shell.CreateShortcut(path)
        icon_loc = str(getattr(sc, "IconLocation", "") or "").split(",")[0].strip()
        if icon_loc and os.path.exists(icon_loc):
            return icon_loc
        target = str(getattr(sc, "TargetPath", "") or "").strip()
        if target and os.path.exists(target):
            return target
    except Exception:
        pass
    return path


class IconExtractor:
    """Extracts and caches high-resolution PNG icons for local apps and web bookmarks."""

    def __init__(self, cache_dir: str = ICON_CACHE_DIR) -> None:
        self.cache_dir = cache_dir
        os.makedirs(self.cache_dir, exist_ok=True)
        try:
            ole32.CoInitialize(None)
        except Exception:
            pass

    def _cache_filename(self, key: str) -> str:
        digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
        return f"icon_{digest}.png"

    def get_icon_data_url(self, icon_filename: str) -> str:
        if not icon_filename:
            return ""
        full_path = os.path.join(self.cache_dir, os.path.basename(icon_filename))
        if not os.path.isfile(full_path):
            return ""
        try:
            with open(full_path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            return f"data:image/png;base64,{b64}"
        except Exception:
            return ""

    def extract_local_icon(self, path: str, force: bool = False) -> str:
        """Extract high-resolution PNG icon for a local exe/bat/ahk/lnk/folder."""
        norm_path = os.path.normpath(path)
        filename = self._cache_filename(f"local:{norm_path.lower()}")
        dest_path = os.path.join(self.cache_dir, filename)
        if not force and os.path.isfile(dest_path):
            return filename

        target = _resolve_shortcut_target(norm_path)
        img: Optional[Image.Image] = None

        # 1. Shell ImageList JUMBO (256x256) then EXTRALARGE (48x48)
        shfi = SHFILEINFOW()
        flags = SHGFI_SYSICONINDEX
        if not os.path.exists(target):
            flags |= SHGFI_USEFILEATTRIBUTES
        if shell32.SHGetFileInfoW(target, 0, ctypes.byref(shfi), ctypes.sizeof(shfi), flags):
            for shil in (SHIL_JUMBO, SHIL_EXTRALARGE):
                ilist_ptr = ctypes.c_void_p()
                hr = shell32.SHGetImageList(shil, ctypes.byref(IID_IImageList), ctypes.byref(ilist_ptr))
                if hr == 0 and ilist_ptr:
                    try:
                        hicon = _imagelist_get_icon(ilist_ptr, shfi.iIcon)
                        if hicon:
                            try:
                                candidate = _hicon_to_pil(hicon)
                                if candidate and candidate.getbbox():
                                    img = candidate
                                    break
                            finally:
                                user32.DestroyIcon(wt.HICON(hicon))
                    finally:
                        _com_release(ilist_ptr)

        # 2. PrivateExtractIconsW for executable resources
        if img is None and os.path.isfile(target):
            hicon = wt.HICON()
            icon_id = wt.UINT()
            cnt = user32.PrivateExtractIconsW(
                target, 0, 128, 128, ctypes.byref(hicon), ctypes.byref(icon_id), 1, 0
            )
            if cnt > 0 and hicon.value:
                try:
                    candidate = _hicon_to_pil(int(hicon.value))
                    if candidate and candidate.getbbox():
                        img = candidate
                finally:
                    user32.DestroyIcon(hicon)

        # 3. Classic SHGFI_ICON | SHGFI_LARGEICON
        if img is None:
            shfi2 = SHFILEINFOW()
            f2 = SHGFI_ICON | SHGFI_LARGEICON
            if not os.path.exists(target):
                f2 |= SHGFI_USEFILEATTRIBUTES
            if shell32.SHGetFileInfoW(target, 0, ctypes.byref(shfi2), ctypes.sizeof(shfi2), f2):
                if shfi2.hIcon:
                    try:
                        candidate = _hicon_to_pil(int(shfi2.hIcon))
                        if candidate and candidate.getbbox():
                            img = candidate
                    finally:
                        user32.DestroyIcon(shfi2.hIcon)

        if img is not None:
            final_img = _normalize_icon_canvas(img, target_box=84, canvas_size=96)
        else:
            label = os.path.basename(norm_path) or "App"
            final_img = self._generate_monogram_icon(label[0].upper())

        final_img.save(dest_path, format="PNG")
        return filename

    def fetch_web_favicon(self, url: str, name: str = "", force: bool = False) -> str:
        """Fetch and cache a crisp PNG favicon for a web URL."""
        parsed = urlparse(url if "://" in url else f"https://{url}")
        host = parsed.netloc or parsed.path.split("/")[0]
        scheme = parsed.scheme or "https"
        filename = self._cache_filename(f"web:{host.lower()}")
        dest_path = os.path.join(self.cache_dir, filename)
        if not force and os.path.isfile(dest_path):
            return filename

        candidates = [
            f"https://www.google.com/s2/favicons?domain={host}&sz=128",
            f"https://icons.duckduckgo.com/ip3/{host}.ico",
            f"{scheme}://{host}/favicon.ico",
        ]

        img: Optional[Image.Image] = None
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        for cand_url in candidates:
            try:
                resp = requests.get(cand_url, headers=headers, timeout=5)
                if resp.status_code != 200 or not resp.content:
                    continue
                with Image.open(io.BytesIO(resp.content)) as raw_img:
                    rgba = raw_img.convert("RGBA")
                    if rgba.width >= 16 and rgba.height >= 16 and rgba.getbbox():
                        img = rgba.copy()
                        break
            except Exception:
                continue

        if img is not None:
            final_img = _normalize_icon_canvas(img, target_box=74, canvas_size=96)
        else:
            letter = (name.strip() or host or "W")[0].upper()
            final_img = self._generate_monogram_icon(letter)

        final_img.save(dest_path, format="PNG")
        return filename

    def _generate_monogram_icon(self, letter: str) -> Image.Image:
        img = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle(
            [10, 10, 86, 86], radius=20, fill=(38, 42, 50, 230), outline=(255, 255, 255, 36), width=2
        )
        font = None
        for font_path in (
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
        ):
            if os.path.exists(font_path):
                try:
                    font = ImageFont.truetype(font_path, 38)
                    break
                except Exception:
                    pass
        if font is None:
            font = ImageFont.load_default()
        bbox = draw.textbbox((0, 0), letter, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        draw.text(
            (48 - tw / 2 - bbox[0], 48 - th / 2 - bbox[1]),
            letter,
            fill=(235, 238, 244, 240),
            font=font,
        )
        return img
