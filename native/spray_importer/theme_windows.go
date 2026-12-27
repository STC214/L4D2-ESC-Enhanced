package main

import (
	"fmt"
	"strings"
	"syscall"
	"unsafe"
)

type placement struct{ X, Y, W, H int }

const (
	studioMinW  = 820
	studioMinH  = 560
	studioReady = "就绪。导入素材后可构建；仅更新喷漆前请先构建，整套部署会使用当前槽位自动构建。"
)

var studioLabels = [...]string{
	"喷漆工作台", "游戏安装目录 · 自动保存", "槽位预览",
	"动画最低帧数（2～256）", "SPRAY STUDIO  /  导入素材 → 构建部署包 → 更新游戏",
	"喷漆槽位", "等比例预览", "操作状态 · 可滚动查看",
}

var studioGroups = [...]string{
	"01  导入素材 · 仅修改本地槽位",
	"02  构建与部署 · 部署前请退出游戏",
	"03  维护与恢复",
}

var studioActions = [...]struct {
	ID    int
	Title string
}{
	{101, "导入到所选槽位…"}, {106, "导入目录并排序…"}, {107, "导入喷漆 VPK（最多 2 个）…"},
	{102, "构建部署包"}, {103, sprayOnlyButtonText}, {fullDeployButtonID, fullDeployButtonText},
	{105, "打开本地数据目录"}, {108, "重置全部本地槽位…"},
	{104, "回退游戏更改…"}, {113, "清理游戏内项目…"},
}

type studioLayout struct {
	Labels                      [len(studioLabels)]placement
	Groups                      [len(studioGroups)]placement
	Buttons                     [len(studioActions)]placement
	ActionDividers              [len(studioGroups) - 1]placement
	Cards                       [6]placement
	List, Path, Status, Preview placement
	Progress, Minimum           placement
}

// Fit the workflow controls and status panel on short high-DPI work areas.
func studioFitScale(dpiScale float64, availableW, availableH int) float64 {
	if availableW <= 0 || availableH <= 0 {
		return dpiScale
	}
	return min(dpiScale, float64(availableW)/studioMinW, float64(availableH)/studioMinH)
}

func studioGeometry(w, h int) studioLayout {
	var p studioLayout
	const top, left, actionWidth = 166, 222, 374
	actionX := w - actionWidth - 16
	previewW := actionX - left - 12
	mainH := h - 266
	p.Cards = [6]placement{
		{16, 14, w - 32, 70}, {16, 94, w - 32, 60},
		{16, top, 194, mainH}, {left, top, previewW, mainH},
		{actionX, top, actionWidth, mainH}, {16, h - 92, w - 32, 78},
	}
	size := min(344, previewW-32, mainH-96)
	p.Preview = placement{left + (previewW-size)/2, top + 51, size, size}
	p.Labels = [len(studioLabels)]placement{
		{32, 22, w - 64, 34}, {30, 102, w - 284, 20},
		{left + 12, top + 12, previewW - 24, 26}, {w - 233, 102, 200, 20},
		{32, 57, w - 64, 20}, {28, top + 12, 170, 26},
		{left + 12, top + 61 + size, previewW - 24, 32}, {30, h - 86, w - 60, 19},
	}
	p.Path = placement{30, 124, w - 284, 22}
	p.Minimum = placement{w - 233, 124, 95, 22}
	p.List = placement{27, top + 44, 172, mainH - 55}
	p.Status = placement{30, h - 65, w - 60, 34}
	p.Progress = placement{30, h - 25, w - 60, 4}
	x, full := actionX+12, actionWidth-24
	half := (full - 8) / 2
	const firstRow, secondRow, buttonH = 25, 56, 28
	const groupHeight, maxSectionH = secondRow + buttonH, 184
	// Each group is centered in its third of the action card. On very tall
	// windows, center the entire band rather than stretching the gaps further.
	bandH := min(mainH, maxSectionH*len(p.Groups))
	bandY := top + (mainH-bandH)/2
	for i := range p.Groups {
		start := bandY + i*bandH/len(p.Groups)
		end := bandY + (i+1)*bandH/len(p.Groups)
		p.Groups[i] = placement{x, start + (end-start-groupHeight)/2, full, 22}
		if i > 0 {
			p.ActionDividers[i-1] = placement{x, start, full, 1}
		}
	}
	y1, y2, y3 := p.Groups[0].Y, p.Groups[1].Y, p.Groups[2].Y
	p.Buttons = [...]placement{
		{x, y1 + firstRow, half, buttonH}, {x + half + 8, y1 + firstRow, half, buttonH}, {x, y1 + secondRow, full, buttonH},
		{x, y2 + firstRow, half, buttonH}, {x + half + 8, y2 + firstRow, half, buttonH}, {x, y2 + secondRow, full, buttonH},
		{x, y3 + firstRow, half, buttonH}, {x + half + 8, y3 + firstRow, half, buttonH},
		{x, y3 + secondRow, half, buttonH}, {x + half + 8, y3 + secondRow, half, buttonH},
	}
	return p
}

func rgb(r, g, b uint8) uintptr { return uintptr(r) | uintptr(g)<<8 | uintptr(b)<<16 }

var studioBG = rgb(10, 16, 29)
var studioCard = rgb(17, 28, 48)
var studioBorder = rgb(34, 49, 72)
var studioText = rgb(226, 235, 246)
var studioMuted = rgb(143, 161, 185)
var studioAccent = rgb(40, 211, 182)
var studioBrush, editBrush uintptr
var titleFont, captionFont, smallFont uintptr
var previewArea placement
var importedCount int
var studioPaints int
var paintedActions = map[uint32]bool{}
var paintedList bool
var paintedListFocus bool
var fullDeployHovered bool
var fullDeploySubclassProc uintptr
var studioComctl = syscall.NewLazyDLL("comctl32.dll")
var studioDefSubclass = studioComctl.NewProc("DefSubclassProc")

const fullDeployButtonID = 109

type mouseTrackRequest struct {
	Size, Flags uint32
	Window      uintptr
	HoverTime   uint32
}

func watchFullDeployButton(hwnd uintptr) bool {
	if fullDeploySubclassProc == 0 {
		fullDeploySubclassProc = syscall.NewCallback(fullDeploySubclass)
	}
	result, _, _ := studioComctl.NewProc("SetWindowSubclass").Call(hwnd, fullDeploySubclassProc, 1, 0)
	return result != 0
}

func fullDeploySubclass(hwnd uintptr, message uint32, wparam, lparam, subclassID, _ uintptr) uintptr {
	nextHover := fullDeployHovered
	switch message {
	case 0x0200: // WM_MOUSEMOVE (including captured moves outside the button)
		x, y := int32(int16(lparam)), int32(int16(lparam>>16))
		var area rect
		call("GetClientRect", hwnd, uintptr(unsafe.Pointer(&area)))
		nextHover = call("IsWindowEnabled", hwnd) != 0 && x >= 0 && y >= 0 && x < area.Right && y < area.Bottom
		if nextHover && !fullDeployHovered {
			request := mouseTrackRequest{Size: uint32(unsafe.Sizeof(mouseTrackRequest{})), Flags: 2, Window: hwnd} // TME_LEAVE
			nextHover = call("TrackMouseEvent", uintptr(unsafe.Pointer(&request))) != 0
		}
	case 0x02a3: // WM_MOUSELEAVE
		nextHover = false
	case 0x000a: // WM_ENABLE
		if wparam == 0 {
			nextHover = false
		}
	case 0x0082: // WM_NCDESTROY
		fullDeployHovered = false
		studioComctl.NewProc("RemoveWindowSubclass").Call(hwnd, fullDeploySubclassProc, subclassID)
	}
	if nextHover != fullDeployHovered && message != 0x0082 {
		fullDeployHovered = nextHover
		call("InvalidateRect", hwnd, 0, 0)
	}
	result, _, _ := studioDefSubclass.Call(hwnd, uintptr(message), wparam, lparam)
	return result
}

func uiFont(size, weight int) uintptr {
	h, _, _ := gdi.NewProc("CreateFontW").Call(uintptr(int64(-px(size))), 0, 0, 0, uintptr(weight), 0, 0, 0, 1, 0, 0, 5, 0, uintptr(unsafe.Pointer(utf("Microsoft YaHei UI"))))
	return h
}

func initStudio() func() {
	studioBrush, _, _ = gdi.NewProc("CreateSolidBrush").Call(studioCard)
	editBrush, _, _ = gdi.NewProc("CreateSolidBrush").Call(rgb(24, 39, 61))
	titleFont, captionFont, smallFont = uiFont(26, 700), uiFont(16, 600), uiFont(13, 400)
	return func() {
		for _, h := range []uintptr{studioBrush, editBrush, titleFont, captionFont, smallFont} {
			if h != 0 {
				gdi.NewProc("DeleteObject").Call(h)
			}
		}
	}
}

func fillArea(dc uintptr, r rect, colour uintptr) {
	brush, _, _ := gdi.NewProc("CreateSolidBrush").Call(colour)
	call("FillRect", dc, uintptr(unsafe.Pointer(&r)), brush)
	gdi.NewProc("DeleteObject").Call(brush)
}

func roundArea(dc uintptr, r rect, colour, border uintptr, radius int) {
	brush, _, _ := gdi.NewProc("CreateSolidBrush").Call(colour)
	pen, _, _ := gdi.NewProc("CreatePen").Call(0, 1, border)
	oldBrush, _, _ := gdi.NewProc("SelectObject").Call(dc, brush)
	oldPen, _, _ := gdi.NewProc("SelectObject").Call(dc, pen)
	gdi.NewProc("RoundRect").Call(dc, uintptr(r.Left), uintptr(r.Top), uintptr(r.Right), uintptr(r.Bottom), uintptr(px(radius)), uintptr(px(radius)))
	gdi.NewProc("SelectObject").Call(dc, oldPen)
	gdi.NewProc("SelectObject").Call(dc, oldBrush)
	gdi.NewProc("DeleteObject").Call(pen)
	gdi.NewProc("DeleteObject").Call(brush)
}

func logicalRect(p placement) rect {
	return rect{int32(px(p.X)), int32(px(p.Y)), int32(px(p.X + p.W)), int32(px(p.Y + p.H))}
}

func studioDividerRect(p placement) rect {
	r := logicalRect(p)
	r.Bottom = max(r.Bottom, r.Top+1)
	return r
}

func studioPaint(dc uintptr) {
	var r rect
	call("GetClientRect", window, uintptr(unsafe.Pointer(&r)))
	w, h := logicalSize(r.Right, r.Bottom)
	studioScene(dc, w, h)
}

func studioScene(dc uintptr, w, h int) {
	studioPaints++
	r := logicalRect(placement{0, 0, w, h})
	fillArea(dc, r, studioBG)
	layout := studioGeometry(w, h)
	for _, card := range layout.Cards {
		roundArea(dc, logicalRect(card), studioCard, studioBorder, 14)
	}
	for _, p := range []placement{layout.Path, layout.Minimum, layout.Preview} {
		roundArea(dc, logicalRect(placement{p.X - 3, p.Y - 3, p.W + 6, p.H + 6}), rgb(24, 39, 61), studioBorder, 8)
	}
	for _, p := range layout.ActionDividers {
		fillArea(dc, studioDividerRect(p), studioBorder)
	}
	fillArea(dc, logicalRect(placement{17, 29, 3, 38}), studioAccent)
}

func drawText(dc uintptr, value string, r rect, colour, face uintptr, center bool) {
	old, _, _ := gdi.NewProc("SelectObject").Call(dc, face)
	gdi.NewProc("SetTextColor").Call(dc, colour)
	gdi.NewProc("SetBkMode").Call(dc, 1)
	flags := uintptr(4 | 32 | 0x800 | 0x8000)
	if center {
		flags |= 1
	}
	call("DrawTextW", dc, uintptr(unsafe.Pointer(utf(value))), ^uintptr(0), uintptr(unsafe.Pointer(&r)), flags)
	gdi.NewProc("SelectObject").Call(dc, old)
}

// Win32 DRAWITEMSTRUCT is supplied by the owner-draw control notification.
type drawItem struct {
	Kind, ID, Item, Action, State uint32
	Window, DC                    uintptr
	Area                          rect
	Data                          uintptr
}

func studioItemFocus(state uint32) bool { return state&16 != 0 && state&0x200 == 0 }

func studioDraw(item *drawItem) bool {
	if item.Kind == 4 { // ODT_BUTTON
		paintedActions[item.ID] = true
		studioAction(item.DC, item.Area, item.ID, item.State, windowText(item.Window))
		return true
	}
	if item.Kind == 2 { // ODT_LISTBOX
		paintedList = true
		if item.Item == 0xffffffff {
			return true
		}
		base := studioCard
		if item.State&1 != 0 {
			base = rgb(22, 62, 68)
		}
		fillArea(item.DC, item.Area, base)
		if studioItemFocus(item.State) {
			paintedListFocus = true
			focus := item.Area
			focus.Left += 2
			focus.Top += 2
			focus.Right -= 2
			focus.Bottom -= 2
			roundArea(item.DC, focus, base, studioAccent, 6)
		}
		r := item.Area
		r.Left += int32(px(8))
		r.Right = r.Left + int32(px(32))
		drawText(item.DC, fmt.Sprintf("%02d", item.Item+1), r, studioAccent, captionFont, true)
		n := send(item.Window, 0x18a, uintptr(item.Item), 0)
		if n > 32768 {
			return true
		}
		buffer := make([]uint16, n+1)
		send(item.Window, 0x189, uintptr(item.Item), uintptr(unsafe.Pointer(&buffer[0])))
		title := syscall.UTF16ToString(buffer)
		if parts := strings.SplitN(title, "    ", 2); len(parts) == 2 {
			title = parts[1]
		}
		r.Left += int32(px(42))
		r.Right = item.Area.Right - int32(px(8))
		drawText(item.DC, title, r, studioText, smallFont, false)
		if item.State&1 != 0 {
			r = item.Area
			r.Right = r.Left + int32(px(3))
			fillArea(item.DC, r, studioAccent)
		}
		return true
	}
	return false
}

func studioActionColors(id, state uint32, hovered bool) (base, ink, border uintptr) {
	base, ink, border = rgb(29, 45, 68), studioText, studioBorder
	if id == 102 {
		base, ink = studioAccent, studioBG
	}
	if id == 103 {
		base, ink, border = rgb(22, 62, 68), rgb(176, 245, 231), rgb(46, 106, 107)
	}
	if id == 108 || id == 113 {
		base, ink, border = rgb(58, 40, 54), rgb(255, 209, 204), rgb(106, 63, 71)
	}
	if state&1 != 0 {
		switch id {
		case 102:
			base = rgb(31, 181, 157)
		case 103:
			base = rgb(34, 83, 85)
		case 108, 113:
			base = rgb(83, 49, 62)
		default:
			base = rgb(39, 60, 88)
		}
	}
	if state&4 != 0 {
		base, ink = rgb(24, 35, 52), studioMuted
	}
	if studioItemFocus(state) {
		border = studioAccent
	}
	if id == fullDeployButtonID && state&4 == 0 {
		base, ink, border = rgb(121, 80, 31), rgb(255, 255, 255), rgb(174, 124, 64)
		if state&1 != 0 {
			base = rgb(99, 61, 22)
		} else if hovered {
			base = rgb(137, 92, 43)
		}
		if studioItemFocus(state) {
			border = rgb(240, 192, 130)
		}
	}
	return
}

func studioAction(dc uintptr, area rect, id, state uint32, title string) {
	base, ink, border := studioActionColors(id, state, fullDeployHovered)
	// Owner-draw receives a rectangular surface; RoundRect leaves its corners untouched.
	fillArea(dc, area, studioCard)
	roundArea(dc, area, base, border, 10)
	drawText(dc, title, area, ink, font, true)
}

func studioControlColour(dc, hwnd uintptr, edit bool) uintptr {
	gdi.NewProc("SetBkMode").Call(dc, 1)
	colour := studioText
	if hwnd == labels[1] || hwnd == labels[3] || hwnd == labels[4] || hwnd == labels[6] || hwnd == labels[7] {
		colour = studioMuted
	}
	gdi.NewProc("SetTextColor").Call(dc, colour)
	if edit {
		gdi.NewProc("SetBkColor").Call(dc, rgb(24, 39, 61))
		return editBrush
	}
	gdi.NewProc("SetBkColor").Call(dc, studioCard)
	return studioBrush
}

func darkTitlebar() {
	one := uint32(1)
	syscall.NewLazyDLL("dwmapi.dll").NewProc("DwmSetWindowAttribute").Call(window, 20, uintptr(unsafe.Pointer(&one)), 4)
}
