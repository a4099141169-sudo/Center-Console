import ctypes
import ctypes.wintypes as wt
import threading
import time
from typing import Callable, Optional, Tuple

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)

PTR_SIZE = ctypes.sizeof(ctypes.c_void_p)
LONG_PTR = ctypes.c_int64 if PTR_SIZE == 8 else ctypes.c_int32

# Constants
GWL_EXSTYLE = -20
GWLP_HWNDPARENT = -8

WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000

HWND_BOTTOM = wt.HWND(1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_HIDEWINDOW = 0x0080

WM_SHOWWINDOW = 0x0018
WM_WINDOWPOSCHANGING = 0x0046
WM_NCLBUTTONDOWN = 0x00A1
WM_SYSCOMMAND = 0x0112

HTCAPTION = 2
SC_MINIMIZE = 0xF020
SW_PARENTCLOSING = 1
SW_RESTORE = 9

SPI_GETWORKAREA = 0x0030
UOI_NAME = 2

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMWCP_ROUND = 2
DWMSBT_NONE = 1

WCA_ACCENT_POLICY = 19
ACCENT_DISABLED = 0
ACCENT_ENABLE_TRANSPARENTGRADIENT = 2
ACCENT_ENABLE_BLURBEHIND = 3
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wt.LONG),
        ("top", wt.LONG),
        ("right", wt.LONG),
        ("bottom", wt.LONG),
    ]


class MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


class WINDOWPOS(ctypes.Structure):
    _fields_ = [
        ("hwnd", wt.HWND),
        ("hwndInsertAfter", wt.HWND),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("cx", ctypes.c_int),
        ("cy", ctypes.c_int),
        ("flags", wt.UINT),
    ]


class ACCENT_POLICY(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint32),
        ("AnimationId", ctypes.c_int),
    ]


class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

_SUBCLASS_CS_SRC = """
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

public class SnapGuideOverlay : Form {
    private static readonly Color KeyColor = Color.FromArgb(1, 0, 1);
    private List<int> _xLines = new List<int>();
    private List<int> _yLines = new List<int>();
    private Color _lineColor = Color.FromArgb(120, 210, 255);

    public SnapGuideOverlay(Rectangle bounds, Color lineColor) {
        FormBorderStyle = FormBorderStyle.None;
        ShowInTaskbar = false;
        TopMost = true;
        StartPosition = FormStartPosition.Manual;
        Bounds = bounds;
        BackColor = KeyColor;
        TransparencyKey = KeyColor;
        _lineColor = Color.FromArgb(255, lineColor.R, lineColor.G, lineColor.B);
        SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer, true);
    }

    protected override bool ShowWithoutActivation {
        get { return true; }
    }

    protected override CreateParams CreateParams {
        get {
            CreateParams cp = base.CreateParams;
            cp.ExStyle |= 0x00000020; // WS_EX_TRANSPARENT (click-through)
            cp.ExStyle |= 0x00000080; // WS_EX_TOOLWINDOW
            cp.ExStyle |= 0x08000000; // WS_EX_NOACTIVATE
            return cp;
        }
    }

    public void SetGuides(List<int> xLines, List<int> yLines) {
        bool changed = (_xLines.Count != xLines.Count) || (_yLines.Count != yLines.Count);
        if (!changed) {
            for (int i = 0; i < xLines.Count; i++) {
                if (_xLines[i] != xLines[i]) { changed = true; break; }
            }
        }
        if (!changed) {
            for (int i = 0; i < yLines.Count; i++) {
                if (_yLines[i] != yLines[i]) { changed = true; break; }
            }
        }
        if (!changed) return;
        _xLines = new List<int>(xLines);
        _yLines = new List<int>(yLines);
        Invalidate();
        Update();
    }

    protected override void OnPaint(PaintEventArgs e) {
        base.OnPaint(e);
        if (_xLines.Count == 0 && _yLines.Count == 0) return;
        e.Graphics.SmoothingMode = SmoothingMode.None;
        using (Pen pen = new Pen(_lineColor, 1.5f)) {
            pen.DashStyle = DashStyle.Custom;
            pen.DashPattern = new float[] { 7f, 5f };
            int w = ClientSize.Width;
            int h = ClientSize.Height;
            foreach (int sx in _xLines) {
                int lx = sx - Left;
                if (lx >= 0 && lx <= w) {
                    int drawX = Math.Max(1, Math.Min(w - 2, lx));
                    e.Graphics.DrawLine(pen, drawX, 0, drawX, h);
                }
            }
            foreach (int sy in _yLines) {
                int ly = sy - Top;
                if (ly >= 0 && ly <= h) {
                    int drawY = Math.Max(1, Math.Min(h - 2, ly));
                    e.Graphics.DrawLine(pen, 0, drawY, w, drawY);
                }
            }
        }
    }
}

public class DeskPinSubclass : NativeWindow {
    private const int GWL_EXSTYLE = -20;
    private const int GWLP_HWNDPARENT = -8;
    private const long WS_EX_TOOLWINDOW = 0x00000080L;
    private const long WS_EX_APPWINDOW = 0x00040000L;

    private const int WM_SHOWWINDOW = 0x0018;
    private const int WM_WINDOWPOSCHANGING = 0x0046;
    private const int WM_SYSCOMMAND = 0x0112;
    private const int SC_MINIMIZE = 0xF020;
    private const int SW_PARENTCLOSING = 1;
    private const int SW_RESTORE = 9;
    private const uint SWP_NOSIZE = 0x0001;
    private const uint SWP_NOMOVE = 0x0002;
    private const uint SWP_NOZORDER = 0x0004;
    private const uint SWP_NOACTIVATE = 0x0010;
    private const uint SWP_HIDEWINDOW = 0x0080;

    [StructLayout(LayoutKind.Sequential)]
    private struct WINDOWPOS {
        public IntPtr hwnd;
        public IntPtr hwndInsertAfter;
        public int x;
        public int y;
        public int cx;
        public int cy;
        public uint flags;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct POINT {
        public int X;
        public int Y;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct RECT {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    private delegate bool EnumWindowsProc(IntPtr hwnd, IntPtr lParam);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool GetCursorPos(out POINT lpPoint);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);

    [DllImport("user32.dll")]
    private static extern short GetAsyncKeyState(int vKey);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool IsIconic(IntPtr hWnd);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);

    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr FindWindowW(string lpClassName, string lpWindowName);

    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr FindWindowExW(IntPtr hwndParent, IntPtr hwndChildAfter, string lpszClass, string lpszWindow);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern int GetClassNameW(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

    [DllImport("user32.dll", EntryPoint = "GetWindowLongPtrW", SetLastError = true)]
    private static extern IntPtr GetWindowLongPtr64(IntPtr hWnd, int nIndex);

    [DllImport("user32.dll", EntryPoint = "GetWindowLongW", SetLastError = true)]
    private static extern IntPtr GetWindowLong32(IntPtr hWnd, int nIndex);

    [DllImport("user32.dll", EntryPoint = "SetWindowLongPtrW", SetLastError = true)]
    private static extern IntPtr SetWindowLongPtr64(IntPtr hWnd, int nIndex, IntPtr dwNewLong);

    [DllImport("user32.dll", EntryPoint = "SetWindowLongW", SetLastError = true)]
    private static extern IntPtr SetWindowLong32(IntPtr hWnd, int nIndex, IntPtr dwNewLong);

    private static IntPtr GetWinLong(IntPtr hWnd, int nIndex) {
        return IntPtr.Size == 8 ? GetWindowLongPtr64(hWnd, nIndex) : GetWindowLong32(hWnd, nIndex);
    }

    private static IntPtr SetWinLong(IntPtr hWnd, int nIndex, IntPtr val) {
        return IntPtr.Size == 8 ? SetWindowLongPtr64(hWnd, nIndex, val) : SetWindowLong32(hWnd, nIndex, val);
    }

    private static IntPtr FindDesktopHost() {
        IntPtr progman = FindWindowW("Progman", null);
        if (progman != IntPtr.Zero) {
            if (FindWindowExW(progman, IntPtr.Zero, "SHELLDLL_DefView", null) != IntPtr.Zero) {
                return progman;
            }
        }
        IntPtr found = IntPtr.Zero;
        EnumWindows(delegate(IntPtr h, IntPtr lp) {
            StringBuilder sb = new StringBuilder(64);
            GetClassNameW(h, sb, sb.Capacity);
            if (sb.ToString() == "WorkerW") {
                if (FindWindowExW(h, IntPtr.Zero, "SHELLDLL_DefView", null) != IntPtr.Zero) {
                    found = h;
                    return false;
                }
            }
            return true;
        }, IntPtr.Zero);
        return found != IntPtr.Zero ? found : progman;
    }

    public volatile bool Closing = false;
    private Timer _watchdogTimer;
    private IntPtr _lastHost = IntPtr.Zero;

    public void StartWatchdog() {
        if (_watchdogTimer == null) {
            _watchdogTimer = new Timer();
            _watchdogTimer.Interval = 3000;
            _watchdogTimer.Tick += OnWatchdogTick;
        }
        _watchdogTimer.Start();
    }

    public void StopWatchdog() {
        if (_watchdogTimer != null) {
            _watchdogTimer.Stop();
            _watchdogTimer.Dispose();
            _watchdogTimer = null;
        }
    }

    private void OnWatchdogTick(object sender, EventArgs e) {
        if (Closing || Handle == IntPtr.Zero) return;
        if (IsIconic(Handle)) {
            ShowWindow(Handle, SW_RESTORE);
        }
        long exStyle = GetWinLong(Handle, GWL_EXSTYLE).ToInt64();
        long targetStyle = (exStyle | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW;
        if (targetStyle != exStyle) {
            SetWinLong(Handle, GWL_EXSTYLE, new IntPtr(targetStyle));
        }
        IntPtr host = FindDesktopHost();
        if (host != IntPtr.Zero && host != Handle && host != _lastHost) {
            _lastHost = host;
            if (GetWinLong(Handle, GWLP_HWNDPARENT) != host) {
                SetWinLong(Handle, GWLP_HWNDPARENT, host);
            }
        }
        SetWindowPos(Handle, new IntPtr(1), 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
    }

    public bool RunDragSnapLoop(int[] peerFlatRects, int snapGap, int snapThreshold, int guideR, int guideG, int guideB) {
        if (Closing || Handle == IntPtr.Zero) return false;
        POINT startPt;
        RECT startRc;
        if (!GetCursorPos(out startPt) || !GetWindowRect(Handle, out startRc)) return false;

        int winW = startRc.Right - startRc.Left;
        int winH = startRc.Bottom - startRc.Top;
        int lastX = startRc.Left;
        int lastY = startRc.Top;
        bool dragged = false;
        SnapGuideOverlay overlay = null;

        Rectangle vScreen = SystemInformation.VirtualScreen;
        int peerCount = (peerFlatRects != null) ? (peerFlatRects.Length / 4) : 0;

        try {
            while ((GetAsyncKeyState(0x01) & 0x8000) != 0 && !Closing) {
                POINT cur;
                if (!GetCursorPos(out cur)) break;
                int dx = cur.X - startPt.X;
                int dy = cur.Y - startPt.Y;

                if (!dragged) {
                    if (Math.Abs(dx) < 3 && Math.Abs(dy) < 3) {
                        Application.DoEvents();
                        System.Threading.Thread.Sleep(8);
                        continue;
                    }
                    dragged = true;
                    Color guideColor = Color.FromArgb(255, Math.Max(0, Math.Min(255, guideR)), Math.Max(0, Math.Min(255, guideG)), Math.Max(0, Math.Min(255, guideB)));
                    overlay = new SnapGuideOverlay(vScreen, guideColor);
                    overlay.Show();
                }

                int rawX = startRc.Left + dx;
                int rawY = startRc.Top + dy;
                int finalX = rawX;
                int finalY = rawY;

                Screen scr = Screen.FromPoint(new Point(cur.X, cur.Y));
                Rectangle work = scr.WorkingArea;
                Rectangle bounds = scr.Bounds;
                int edgeThreshold = Math.Max(snapThreshold, (int)Math.Round(snapThreshold * 1.45));
                bool altDown = (GetAsyncKeyState(0x12) & 0x8000) != 0;

                if (!altDown) {
                    int bestDx = edgeThreshold + 1;
                    int snapX = rawX;
                    bool hasSnapX = false;

                    int[] edgeXTargets = new int[] {
                        work.Left,
                        work.Right - winW,
                        bounds.Left,
                        bounds.Right - winW
                    };
                    foreach (int tx in edgeXTargets) {
                        int d = Math.Abs(tx - rawX);
                        if (d <= edgeThreshold && d < bestDx) {
                            bestDx = d;
                            snapX = tx;
                            hasSnapX = true;
                        }
                    }

                    int workCenterX = work.Left + (work.Width - winW) / 2;
                    int dCx = Math.Abs(workCenterX - rawX);
                    if (dCx <= snapThreshold && dCx < bestDx) {
                        bestDx = dCx;
                        snapX = workCenterX;
                        hasSnapX = true;
                    }

                    for (int i = 0; i < peerCount; i++) {
                        int pL = peerFlatRects[i * 4];
                        int pR = peerFlatRects[i * 4 + 2];
                        int[] pXTargets = new int[] {
                            pL,
                            pR - winW,
                            (pL + pR - winW) / 2,
                            pR,
                            pL - winW,
                            pR + snapGap,
                            pL - snapGap - winW
                        };
                        foreach (int tx in pXTargets) {
                            int d = Math.Abs(tx - rawX);
                            if (d <= snapThreshold && d < bestDx) {
                                bestDx = d;
                                snapX = tx;
                                hasSnapX = true;
                            }
                        }
                    }
                    if (hasSnapX) finalX = snapX;

                    int bestDy = edgeThreshold + 1;
                    int snapY = rawY;
                    bool hasSnapY = false;

                    int[] edgeYTargets = new int[] {
                        work.Top,
                        work.Bottom - winH,
                        bounds.Top,
                        bounds.Bottom - winH
                    };
                    foreach (int ty in edgeYTargets) {
                        int d = Math.Abs(ty - rawY);
                        if (d <= edgeThreshold && d < bestDy) {
                            bestDy = d;
                            snapY = ty;
                            hasSnapY = true;
                        }
                    }

                    int workCenterY = work.Top + (work.Height - winH) / 2;
                    int dCy = Math.Abs(workCenterY - rawY);
                    if (dCy <= snapThreshold && dCy < bestDy) {
                        bestDy = dCy;
                        snapY = workCenterY;
                        hasSnapY = true;
                    }

                    for (int i = 0; i < peerCount; i++) {
                        int pT = peerFlatRects[i * 4 + 1];
                        int pB = peerFlatRects[i * 4 + 3];
                        int[] pYTargets = new int[] {
                            pT,
                            pB - winH,
                            (pT + pB - winH) / 2,
                            pB,
                            pT - winH,
                            pB + snapGap,
                            pT - snapGap - winH
                        };
                        foreach (int ty in pYTargets) {
                            int d = Math.Abs(ty - rawY);
                            if (d <= snapThreshold && d < bestDy) {
                                bestDy = d;
                                snapY = ty;
                                hasSnapY = true;
                            }
                        }
                    }
                    if (hasSnapY) finalY = snapY;
                }

                // Clamp to virtual screen
                finalX = Math.Max(vScreen.Left, Math.Min(finalX, vScreen.Right - Math.Min(winW, 120)));
                finalY = Math.Max(vScreen.Top, Math.Min(finalY, vScreen.Bottom - Math.Min(winH, 80)));

                // Compute long-distance CAD X/Y guide lines
                List<int> xGuides = new List<int>();
                List<int> yGuides = new List<int>();
                int myCx = finalX + winW / 2;
                int myCy = finalY + winH / 2;
                int myR = finalX + winW;
                int myB = finalY + winH;

                int workCx = work.Left + work.Width / 2;
                int workCy = work.Top + work.Height / 2;
                if (Math.Abs(myCx - workCx) <= 1) xGuides.Add(workCx);
                if (Math.Abs(myCy - workCy) <= 1) yGuides.Add(workCy);
                if (Math.Abs(finalX - work.Left) <= 1 && !xGuides.Contains(work.Left)) xGuides.Add(work.Left);
                if (Math.Abs(finalX - bounds.Left) <= 1 && !xGuides.Contains(bounds.Left)) xGuides.Add(bounds.Left);
                if (Math.Abs(myR - work.Right) <= 1 && !xGuides.Contains(work.Right)) xGuides.Add(work.Right);
                if (Math.Abs(myR - bounds.Right) <= 1 && !xGuides.Contains(bounds.Right)) xGuides.Add(bounds.Right);
                if (Math.Abs(finalY - work.Top) <= 1 && !yGuides.Contains(work.Top)) yGuides.Add(work.Top);
                if (Math.Abs(finalY - bounds.Top) <= 1 && !yGuides.Contains(bounds.Top)) yGuides.Add(bounds.Top);
                if (Math.Abs(myB - work.Bottom) <= 1 && !yGuides.Contains(work.Bottom)) yGuides.Add(work.Bottom);
                if (Math.Abs(myB - bounds.Bottom) <= 1 && !yGuides.Contains(bounds.Bottom)) yGuides.Add(bounds.Bottom);

                for (int i = 0; i < peerCount; i++) {
                    int pL = peerFlatRects[i * 4];
                    int pT = peerFlatRects[i * 4 + 1];
                    int pR = peerFlatRects[i * 4 + 2];
                    int pB = peerFlatRects[i * 4 + 3];
                    int pCx = (pL + pR) / 2;
                    int pCy = (pT + pB) / 2;

                    if (Math.Abs(finalX - pL) <= 1 || Math.Abs(myR - pL) <= 1) {
                        if (!xGuides.Contains(pL)) xGuides.Add(pL);
                    }
                    if (Math.Abs(finalX - pR) <= 1 || Math.Abs(myR - pR) <= 1) {
                        if (!xGuides.Contains(pR)) xGuides.Add(pR);
                    }
                    if (Math.Abs(myCx - pCx) <= 1) {
                        if (!xGuides.Contains(pCx)) xGuides.Add(pCx);
                    }
                    if (Math.Abs(finalY - pT) <= 1 || Math.Abs(myB - pT) <= 1) {
                        if (!yGuides.Contains(pT)) yGuides.Add(pT);
                    }
                    if (Math.Abs(finalY - pB) <= 1 || Math.Abs(myB - pB) <= 1) {
                        if (!yGuides.Contains(pB)) yGuides.Add(pB);
                    }
                    if (Math.Abs(myCy - pCy) <= 1) {
                        if (!yGuides.Contains(pCy)) yGuides.Add(pCy);
                    }
                }

                if (overlay != null) {
                    overlay.SetGuides(xGuides, yGuides);
                }

                if (finalX != lastX || finalY != lastY) {
                    SetWindowPos(Handle, new IntPtr(1), finalX, finalY, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE);
                    lastX = finalX;
                    lastY = finalY;
                }
                Application.DoEvents();
                System.Threading.Thread.Sleep(8);
            }
        } finally {
            if (overlay != null) {
                try { overlay.Hide(); overlay.Dispose(); } catch { }
            }
        }
        return dragged;
    }

    public void RunResizeLoop(string edge, int minW, int minH, int maxW, int maxH) {
        if (Closing || Handle == IntPtr.Zero) return;
        POINT startPt;
        RECT startRc;
        if (!GetCursorPos(out startPt) || !GetWindowRect(Handle, out startRc)) return;

        int startW = startRc.Right - startRc.Left;
        int startH = startRc.Bottom - startRc.Top;
        int lastX = startRc.Left, lastY = startRc.Top, lastW = startW, lastH = startH;

        bool hasLeft = edge.Contains("left");
        bool hasRight = edge.Contains("right");
        bool hasTop = edge.Contains("top");
        bool hasBottom = edge.Contains("bottom");

        while ((GetAsyncKeyState(0x01) & 0x8000) != 0 && !Closing) {
            POINT cur;
            if (!GetCursorPos(out cur)) break;
            int dx = cur.X - startPt.X;
            int dy = cur.Y - startPt.Y;

            int x = startRc.Left;
            int y = startRc.Top;
            int w = startW;
            int h = startH;

            if (hasRight) {
                w = Math.Max(minW, Math.Min(maxW, startW + dx));
            } else if (hasLeft) {
                w = Math.Max(minW, Math.Min(maxW, startW - dx));
                x = startRc.Right - w;
            }

            if (hasBottom) {
                h = Math.Max(minH, Math.Min(maxH, startH + dy));
            } else if (hasTop) {
                h = Math.Max(minH, Math.Min(maxH, startH - dy));
                y = startRc.Bottom - h;
            }

            if (x != lastX || y != lastY || w != lastW || h != lastH) {
                SetWindowPos(Handle, new IntPtr(1), x, y, w, h, SWP_NOACTIVATE);
                lastX = x;
                lastY = y;
                lastW = w;
                lastH = h;
            }
            Application.DoEvents();
            System.Threading.Thread.Sleep(8);
        }
    }

    protected override void WndProc(ref Message m) {
        if (m.Msg == WM_SYSCOMMAND) {
            if (((long)m.WParam & 0xFFF0) == SC_MINIMIZE) {
                return;
            }
        } else if (m.Msg == WM_SHOWWINDOW) {
            if (m.WParam == IntPtr.Zero && (long)m.LParam == SW_PARENTCLOSING) {
                return;
            }
        } else if (m.Msg == WM_WINDOWPOSCHANGING) {
            if (!Closing && m.LParam != IntPtr.Zero) {
                WINDOWPOS wp = (WINDOWPOS)Marshal.PtrToStructure(m.LParam, typeof(WINDOWPOS));
                if ((wp.flags & SWP_HIDEWINDOW) == 0) {
                    wp.hwndInsertAfter = new IntPtr(1);
                    wp.flags &= ~SWP_NOZORDER;
                    Marshal.StructureToPtr(wp, m.LParam, false);
                }
            }
        }
        base.WndProc(ref m);
    }
}
"""

_CACHED_SUBCLASS_ASM = None


def _create_native_subclass():
    """Compile once in-memory and instantiate a pure-.NET NativeWindow subclass (no GIL on WndProc)."""
    global _CACHED_SUBCLASS_ASM
    if _CACHED_SUBCLASS_ASM is None:
        import clr

        clr.AddReference("System")
        clr.AddReference("System.Drawing")
        clr.AddReference("System.Windows.Forms")
        from Microsoft.CSharp import CSharpCodeProvider
        from System.CodeDom.Compiler import CompilerParameters

        cp = CompilerParameters()
        cp.GenerateInMemory = True
        cp.ReferencedAssemblies.Add("System.dll")
        cp.ReferencedAssemblies.Add("System.Drawing.dll")
        cp.ReferencedAssemblies.Add("System.Windows.Forms.dll")
        provider = CSharpCodeProvider()
        res = provider.CompileAssemblyFromSource(cp, _SUBCLASS_CS_SRC)
        if res.Errors.Count > 0:
            errs = "; ".join(str(e.ErrorText) for e in res.Errors)
            raise RuntimeError(f"DeskPinSubclass compile error: {errs}")
        _CACHED_SUBCLASS_ASM = res.CompiledAssembly
    return _CACHED_SUBCLASS_ASM.CreateInstance("DeskPinSubclass")

# Explicit Win32 signatures (64-bit safe)
user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
user32.FindWindowW.restype = wt.HWND

user32.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
user32.FindWindowExW.restype = wt.HWND

user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int

user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.EnumWindows.restype = wt.BOOL

if PTR_SIZE == 8:
    user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = LONG_PTR
    user32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, LONG_PTR]
    user32.SetWindowLongPtrW.restype = LONG_PTR
    _get_window_long_ptr = user32.GetWindowLongPtrW
    _set_window_long_ptr = user32.SetWindowLongPtrW
else:
    user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = LONG_PTR
    user32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, LONG_PTR]
    user32.SetWindowLongW.restype = LONG_PTR
    _get_window_long_ptr = user32.GetWindowLongW
    _set_window_long_ptr = user32.SetWindowLongW

user32.SetWindowPos.argtypes = [
    wt.HWND,
    wt.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wt.UINT,
]
user32.SetWindowPos.restype = wt.BOOL

user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wt.BOOL

user32.IsWindow.argtypes = [wt.HWND]
user32.IsWindow.restype = wt.BOOL

user32.IsIconic.argtypes = [wt.HWND]
user32.IsIconic.restype = wt.BOOL

user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.ShowWindow.restype = wt.BOOL

user32.ReleaseCapture.argtypes = []
user32.ReleaseCapture.restype = wt.BOOL

user32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.SendMessageW.restype = LONG_PTR

user32.SystemParametersInfoW.argtypes = [wt.UINT, wt.UINT, ctypes.c_void_p, wt.UINT]
user32.SystemParametersInfoW.restype = wt.BOOL

user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int

user32.GetDpiForWindow.argtypes = [wt.HWND]
user32.GetDpiForWindow.restype = wt.UINT

user32.GetDpiForSystem.argtypes = []
user32.GetDpiForSystem.restype = wt.UINT

user32.GetThreadDesktop.argtypes = [wt.DWORD]
user32.GetThreadDesktop.restype = wt.HANDLE

user32.GetUserObjectInformationW.argtypes = [
    wt.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wt.DWORD,
    ctypes.POINTER(wt.DWORD),
]
user32.GetUserObjectInformationW.restype = wt.BOOL

kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wt.DWORD

dwmapi.DwmExtendFrameIntoClientArea.argtypes = [wt.HWND, ctypes.POINTER(MARGINS)]
dwmapi.DwmExtendFrameIntoClientArea.restype = ctypes.c_long

dwmapi.DwmSetWindowAttribute.argtypes = [
    wt.HWND,
    wt.DWORD,
    ctypes.c_void_p,
    wt.DWORD,
]
dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long

_set_window_comp_attr = getattr(user32, "SetWindowCompositionAttribute", None)
if _set_window_comp_attr is not None:
    _set_window_comp_attr.argtypes = [wt.HWND, ctypes.POINTER(WINDOWCOMPOSITIONATTRIBDATA)]
    _set_window_comp_attr.restype = wt.BOOL


def get_current_desktop_name() -> str:
    """Return the active Win32 desktop name (e.g., 'Default' or sandbox desktop)."""
    try:
        hdesk = user32.GetThreadDesktop(kernel32.GetCurrentThreadId())
        if not hdesk:
            return "unknown"
        buf = ctypes.create_unicode_buffer(256)
        needed = wt.DWORD()
        if user32.GetUserObjectInformationW(hdesk, UOI_NAME, buf, ctypes.sizeof(buf), ctypes.byref(needed)):
            return buf.value or "unknown"
    except Exception:
        pass
    return "unknown"


def get_primary_work_area() -> Tuple[int, int, int, int]:
    """Return primary monitor working area in logical pixels: (left, top, width, height)."""
    rc = RECT()
    if not user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rc), 0):
        return (0, 0, 1280, 800)
    try:
        dpi = user32.GetDpiForSystem() or 96
    except Exception:
        dpi = 96
    scale = dpi / 96.0
    left = int(rc.left / scale)
    top = int(rc.top / scale)
    width = int((rc.right - rc.left) / scale)
    height = int((rc.bottom - rc.top) / scale)
    return (left, top, width, height)


def compute_default_position(width: int, height: int) -> Tuple[int, int]:
    """Compute a clean left-docked default position avoiding a right-side taskbar."""
    wa_left, wa_top, wa_width, wa_height = get_primary_work_area()
    x = wa_left + 20
    y = wa_top + max(16, (wa_height - height) // 2)
    return (x, y)


def _get_class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(wt.HWND(hwnd), buf, 256)
    return buf.value


def find_desktop_host() -> int:
    """
    Find the desktop shell host window (Progman or WorkerW containing SHELLDLL_DefView).
    Binding GWLP_HWNDPARENT to this window keeps the widget pinned above the desktop on Win+D.
    """
    progman = user32.FindWindowW("Progman", None)
    if progman:
        def_view = user32.FindWindowExW(progman, None, "SHELLDLL_DefView", None)
        if def_view:
            return int(progman)

    found_host = 0

    def _enum_cb(hwnd, _lparam):
        nonlocal found_host
        if _get_class_name(hwnd) == "WorkerW":
            dv = user32.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None)
            if dv:
                found_host = int(hwnd)
                return False
        return True

    cb = WNDENUMPROC(_enum_cb)
    user32.EnumWindows(cb, 0)
    if found_host:
        return found_host
    return int(progman) if progman else 0


class DesktopWindowController:
    """Controls Win32 desktop pinning, anti-minimize, acrylic glass, and dragging."""

    def __init__(self, min_width: int = 240, min_height: int = 100) -> None:
        self.form = None
        self.hwnd: int = 0
        self._desktop_host: int = 0
        self._closing: bool = False
        self._subclassed: bool = False
        self._glass_blur: bool = False
        self._min_width: int = int(min_width)
        self._min_height: int = int(min_height)
        self._native_subclass = None
        self._on_moved: Optional[Callable[[int, int], None]] = None
        self._on_bounds: Optional[Callable[[int, int, int, int], None]] = None

    def _invoke_ui(self, fn: Callable[[], None]) -> None:
        if self.form is None:
            return
        try:
            if self.form.IsDisposed:
                return
            if self.form.InvokeRequired:
                from System import Action

                self.form.Invoke(Action(fn))
            else:
                fn()
        except Exception:
            pass

    def prepare_before_show(self, form) -> None:
        """Configure Win32 extended styles before the window becomes visible (avoiding RecreateHandle)."""
        self.form = form
        self.hwnd = int(form.Handle.ToInt64())
        self._apply_toolwindow_style()

    def attach(
        self,
        form,
        on_moved_callback: Optional[Callable[[int, int], None]] = None,
        on_bounds_callback: Optional[Callable[[int, int, int, int], None]] = None,
        glass_blur: bool = False,
    ) -> None:
        """Bind to desktop host, install NativeWindow anti-minimize hooks & timer, and apply crystal glass."""
        self.form = form
        self._on_moved = on_moved_callback
        self._on_bounds = on_bounds_callback
        self._glass_blur = bool(glass_blur)
        self._closing = False

        def _do_attach():
            if self.form is None or self.form.IsDisposed:
                return
            try:
                from System.Drawing import Color

                self.form.BackColor = Color.FromArgb(0, 0, 0)
                self.form.Invalidate()
            except Exception:
                pass
            self.hwnd = int(self.form.Handle.ToInt64())
            self._apply_toolwindow_style()
            self._bind_desktop_owner()
            self._send_to_bottom()
            self.apply_acrylic(enabled=True)

            if not self._subclassed and self.hwnd:
                try:
                    if self._native_subclass is None:
                        self._native_subclass = _create_native_subclass()
                    self._native_subclass.Closing = False
                    self._native_subclass.AssignHandle(self.form.Handle)
                    self._native_subclass.StartWatchdog()
                    self._subclassed = True
                except Exception:
                    self._subclassed = False

        self._invoke_ui(_do_attach)

    def _apply_toolwindow_style(self) -> None:
        if not self.hwnd:
            return
        ex_style = _get_window_long_ptr(wt.HWND(self.hwnd), GWL_EXSTYLE)
        new_style = (ex_style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        if new_style != ex_style:
            _set_window_long_ptr(wt.HWND(self.hwnd), GWL_EXSTYLE, new_style)

    def _bind_desktop_owner(self) -> None:
        if not self.hwnd:
            return
        host = find_desktop_host()
        if host and host != self.hwnd:
            self._desktop_host = host
            current_owner = _get_window_long_ptr(wt.HWND(self.hwnd), GWLP_HWNDPARENT)
            if current_owner != host:
                _set_window_long_ptr(wt.HWND(self.hwnd), GWLP_HWNDPARENT, LONG_PTR(host))

    def _send_to_bottom(self) -> None:
        if not self.hwnd:
            return
        user32.SetWindowPos(
            wt.HWND(self.hwnd),
            HWND_BOTTOM,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )

    def apply_acrylic(self, enabled: bool = True) -> None:
        """Apply Windows 11 DWM rounded corners and Acrylic frosted glass backdrop."""
        if not self.hwnd:
            return
        hwnd = wt.HWND(self.hwnd)
        margins = MARGINS(-1, -1, -1, -1)
        dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))

        dark_mode = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark_mode), ctypes.sizeof(dark_mode)
        )

        # Clear Win11 Mica backdrop set by pywebview so it does not fight Acrylic
        backdrop = ctypes.c_int(DWMSBT_NONE)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(backdrop), ctypes.sizeof(backdrop)
        )

        corner = ctypes.c_int(DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(corner), ctypes.sizeof(corner)
        )

        if _set_window_comp_attr is not None:
            accent = ACCENT_POLICY()
            if enabled and self._glass_blur:
                accent.AccentState = ACCENT_ENABLE_BLURBEHIND
                accent.AccentFlags = 0
                accent.GradientColor = 0
            else:
                accent.AccentState = ACCENT_DISABLED
                accent.AccentFlags = 0
                accent.GradientColor = 0
            accent.AnimationId = 0

            data = WINDOWCOMPOSITIONATTRIBDATA()
            data.Attribute = WCA_ACCENT_POLICY
            data.Data = ctypes.cast(ctypes.byref(accent), ctypes.c_void_p)
            data.SizeOfData = ctypes.sizeof(accent)
            _set_window_comp_attr(hwnd, ctypes.byref(data))

    def set_glass_blur(self, enabled: bool) -> None:
        """Toggle subtle blur behind vs pure crystal-clear transparency."""
        self._glass_blur = bool(enabled)

        def _do_update():
            if not self._closing and self.hwnd:
                self.apply_acrylic(enabled=True)

        self._invoke_ui(_do_update)

    def repin(self) -> None:
        """Manually re-pin to desktop host and restore bottom Z-order + Acrylic."""

        def _do_repin():
            if self._closing or not self.hwnd:
                return
            self._apply_toolwindow_style()
            self._bind_desktop_owner()
            self._send_to_bottom()
            self.apply_acrylic(enabled=True)

        self._invoke_ui(_do_repin)

    def get_physical_rect(self) -> Optional[Tuple[int, int, int, int]]:
        """Return the window's physical (left, top, right, bottom) screen coordinates."""
        if self._closing or not self.hwnd:
            return None
        rc = RECT()
        if user32.GetWindowRect(wt.HWND(self.hwnd), ctypes.byref(rc)):
            return (rc.left, rc.top, rc.right, rc.bottom)
        return None

    def begin_drag(
        self,
        peer_rects: Optional[list] = None,
        guide_rgb: Tuple[int, int, int] = (120, 210, 255),
    ) -> Optional[Tuple[int, int]]:
        """Perform magnetic snap drag with CAD alignment guides and return new logical (x, y) if moved."""
        result: dict = {"pos": None}
        done = threading.Event()

        def _do_drag():
            try:
                if self._closing or not self.hwnd:
                    return
                dpi = user32.GetDpiForWindow(wt.HWND(self.hwnd)) or 96
                scale = dpi / 96.0
                if self._native_subclass is not None:
                    from System import Array, Int32

                    flat = []
                    for r in peer_rects or []:
                        if len(r) == 4:
                            flat.extend(int(v) for v in r)
                    arr = Array[Int32](flat) if flat else Array.CreateInstance(Int32, 0)
                    snap_gap = max(6, int(round(14 * scale)))
                    snap_threshold = max(8, int(round(14 * scale)))
                    gr, gg, gb = guide_rgb
                    self.apply_acrylic(enabled=False)
                    dragged = self._native_subclass.RunDragSnapLoop(
                        arr, snap_gap, snap_threshold, int(gr), int(gg), int(gb)
                    )
                    self.apply_acrylic(enabled=True)
                    self._send_to_bottom()
                    if not dragged:
                        return
                else:
                    self.apply_acrylic(enabled=False)
                    user32.ReleaseCapture()
                    user32.SendMessageW(wt.HWND(self.hwnd), WM_NCLBUTTONDOWN, HTCAPTION, 0)
                    self.apply_acrylic(enabled=True)
                    self._send_to_bottom()

                rc = RECT()
                if user32.GetWindowRect(wt.HWND(self.hwnd), ctypes.byref(rc)):
                    vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
                    vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
                    vw = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
                    vh = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)

                    win_w = rc.right - rc.left
                    win_h = rc.bottom - rc.top
                    clamped_left = max(vx, min(rc.left, vx + vw - min(win_w, 120)))
                    clamped_top = max(vy, min(rc.top, vy + vh - min(win_h, 80)))
                    if clamped_left != rc.left or clamped_top != rc.top:
                        user32.SetWindowPos(
                            wt.HWND(self.hwnd),
                            HWND_BOTTOM,
                            clamped_left,
                            clamped_top,
                            0,
                            0,
                            SWP_NOSIZE | SWP_NOACTIVATE,
                        )
                    logical_x = int(round(clamped_left / scale))
                    logical_y = int(round(clamped_top / scale))
                    logical_w = int(round(win_w / scale))
                    logical_h = int(round(win_h / scale))
                    result["pos"] = (logical_x, logical_y)
                    if self._on_bounds:
                        self._on_bounds(logical_x, logical_y, logical_w, logical_h)
                    elif self._on_moved:
                        self._on_moved(logical_x, logical_y)
            finally:
                done.set()

        self._invoke_ui(_do_drag)
        done.wait(timeout=30.0)
        return result["pos"]

    def begin_resize(self, edge: str) -> dict:
        """Run smooth 8-direction C# resize loop and return final logical bounds."""
        valid_edges = {
            "left",
            "right",
            "top",
            "bottom",
            "top-left",
            "top-right",
            "bottom-left",
            "bottom-right",
        }
        if edge not in valid_edges:
            return {"ok": False}

        result: dict = {"ok": False}
        done = threading.Event()

        def _do_resize():
            try:
                if self._closing or not self.hwnd or self._native_subclass is None:
                    return
                dpi = user32.GetDpiForWindow(wt.HWND(self.hwnd)) or 96
                scale = dpi / 96.0
                min_w = int(round(self._min_width * scale))
                min_h = int(round(self._min_height * scale))
                max_w = int(round(920 * scale))
                max_h = int(round(1300 * scale))

                self.apply_acrylic(enabled=False)
                self._native_subclass.RunResizeLoop(edge, min_w, min_h, max_w, max_h)
                self.apply_acrylic(enabled=True)
                self._send_to_bottom()

                rc = RECT()
                if user32.GetWindowRect(wt.HWND(self.hwnd), ctypes.byref(rc)):
                    lx = int(round(rc.left / scale))
                    ly = int(round(rc.top / scale))
                    lw = int(round((rc.right - rc.left) / scale))
                    lh = int(round((rc.bottom - rc.top) / scale))
                    result.update({"ok": True, "x": lx, "y": ly, "width": lw, "height": lh})
                    if self._on_bounds:
                        self._on_bounds(lx, ly, lw, lh)
                    elif self._on_moved:
                        self._on_moved(lx, ly)
            finally:
                done.set()

        self._invoke_ui(_do_resize)
        done.wait(timeout=30.0)
        return result

    def set_size(self, width: int, height: int, allow_shade: bool = False) -> None:
        """Programmatically resize the window in logical pixels while keeping bottom Z-order."""

        def _do_size():
            if self._closing or not self.hwnd:
                return
            dpi = user32.GetDpiForWindow(wt.HWND(self.hwnd)) or 96
            scale = dpi / 96.0
            eff_min_h = 34 if allow_shade else self._min_height
            phys_w = int(round(max(self._min_width, width) * scale))
            phys_h = int(round(max(eff_min_h, height) * scale))
            user32.SetWindowPos(
                wt.HWND(self.hwnd),
                HWND_BOTTOM,
                0,
                0,
                phys_w,
                phys_h,
                SWP_NOMOVE | SWP_NOACTIVATE,
            )

        self._invoke_ui(_do_size)

    def set_bounds(self, x: int, y: int, width: int, height: int, allow_shade: bool = False) -> None:
        """Programmatically move and resize the window in logical pixels while keeping bottom Z-order."""

        def _do_bounds():
            if self._closing or not self.hwnd:
                return
            dpi = user32.GetDpiForWindow(wt.HWND(self.hwnd)) or 96
            scale = dpi / 96.0
            eff_min_h = 34 if allow_shade else self._min_height
            phys_x = int(round(x * scale))
            phys_y = int(round(y * scale))
            phys_w = int(round(max(self._min_width, width) * scale))
            phys_h = int(round(max(eff_min_h, height) * scale))
            user32.SetWindowPos(
                wt.HWND(self.hwnd),
                HWND_BOTTOM,
                phys_x,
                phys_y,
                phys_w,
                phys_h,
                SWP_NOACTIVATE,
            )

        self._invoke_ui(_do_bounds)

    def detach(self) -> None:
        """Stop C# watchdog timer and remove NativeWindow hook cleanly before closing."""
        self._closing = True
        if self._native_subclass is not None:
            try:
                self._native_subclass.Closing = True
            except Exception:
                pass

        def _do_detach():
            if self._native_subclass is not None:
                try:
                    self._native_subclass.StopWatchdog()
                except Exception:
                    pass
                if self._subclassed:
                    try:
                        self._native_subclass.ReleaseHandle()
                    except Exception:
                        pass
                self._subclassed = False

        self._invoke_ui(_do_detach)
