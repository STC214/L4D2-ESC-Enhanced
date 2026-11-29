package main

import (
	"math"
	"testing"
	"unsafe"
)

func TestStudioGeometryBounds(t *testing.T) {
	for _, size := range [][2]int{{904, 611}, {964, 661}, {1264, 741}, {1904, 1001}} {
		w, h := size[0], size[1]
		p := studioGeometry(w, h)
		if len(p.Buttons) != 10 || p.Buttons[9].Y+p.Buttons[9].H >= h-80 || p.Buttons[9].Y+p.Buttons[9].H >= p.Status.Y {
			t.Fatal("reset button overlaps card/status", size, p.Buttons[7])
		}
		all := append([]placement{p.List, p.Path, p.Status, p.Preview, p.Progress, p.Minimum}, p.Labels[:]...)
		if p.Progress.Y <= p.Preview.Y+p.Preview.H || p.Progress.Y+p.Progress.H >= p.Status.Y || p.Minimum.X <= p.Path.X+p.Path.W {
			t.Fatal("import progress/settings overlap", size)
		}
		all = append(all, p.Buttons[:]...)
		for _, r := range all {
			if r.X < 0 || r.Y < 0 || r.W <= 0 || r.H <= 0 || r.X+r.W > w || r.Y+r.H > h {
				t.Fatal(size, r)
			}
		}
		if p.Preview.W != p.Preview.H || p.Preview.X+p.Preview.W >= p.Buttons[0].X {
			t.Fatal("preview/button overlap", size)
		}
		if p.List.Y+p.List.H >= p.Status.Y {
			t.Fatal("list/status overlap", size)
		}
		for i := 1; i < len(p.Buttons); i++ {
			if p.Buttons[i-1].Y+p.Buttons[i-1].H >= p.Buttons[i].Y {
				t.Fatal("buttons overlap")
			}
		}
	}
}

func TestStudioTextContrast(t *testing.T) {
	luminance := func(c uintptr) float64 {
		var channels [3]float64
		for i := range channels {
			v := float64((c>>uint(8*i))&255) / 255
			if v <= .04045 {
				channels[i] = v / 12.92
			} else {
				channels[i] = math.Pow((v+.055)/1.055, 2.4)
			}
		}
		return .2126*channels[0] + .7152*channels[1] + .0722*channels[2]
	}
	pairs := [][2]uintptr{{studioText, studioCard}, {studioMuted, studioCard}, {studioBG, studioAccent}, {studioBG, rgb(31, 181, 157)}, {studioText, rgb(39, 60, 88)}}
	for _, state := range []struct {
		flags   uint32
		hovered bool
	}{{0, false}, {0, true}, {1, true}} {
		base, ink, _ := studioActionColors(fullDeployButtonID, state.flags, state.hovered)
		pairs = append(pairs, [2]uintptr{ink, base})
	}
	for _, pair := range pairs {
		a, b := luminance(pair[0]), luminance(pair[1])
		if a < b {
			a, b = b, a
		}
		if (a+.05)/(b+.05) < 4.5 {
			t.Fatal("insufficient text contrast", pair)
		}
	}
}

func TestFullDeployButtonAmberStates(t *testing.T) {
	for _, item := range []struct {
		state   uint32
		hovered bool
		want    uintptr
	}{
		{0, false, rgb(121, 80, 31)}, {0, true, rgb(137, 92, 43)},
		{1, true, rgb(99, 61, 22)}, {1 | 4, true, rgb(24, 35, 52)},
	} {
		base, _, _ := studioActionColors(fullDeployButtonID, item.state, item.hovered)
		if base != item.want {
			t.Fatal(item, base)
		}
	}
	base, _, _ := studioActionColors(103, 0, true)
	if base != studioAccent {
		t.Fatal("spray-only button's existing style changed")
	}
	_, _, focus := studioActionColors(fullDeployButtonID, 16, false)
	_, _, noFocus := studioActionColors(fullDeployButtonID, 16|0x200, false)
	if focus == noFocus {
		t.Fatal("keyboard focus cue missing")
	}
	if unsafe.Sizeof(mouseTrackRequest{}) != 24 || unsafe.Offsetof(mouseTrackRequest{}.Window) != 8 {
		t.Fatal("TRACKMOUSEEVENT x64 ABI mismatch")
	}
}

func TestDrawItemNativeABI(t *testing.T) {
	var item drawItem
	if unsafe.Sizeof(item) != 64 || unsafe.Offsetof(item.Window) != 24 || unsafe.Offsetof(item.DC) != 32 || unsafe.Offsetof(item.Area) != 40 || unsafe.Offsetof(item.Data) != 56 {
		t.Fatal("DRAWITEMSTRUCT x64 ABI mismatch")
	}
}

func TestListKeyboardFocusCue(t *testing.T) {
	for _, c := range []struct {
		State   uint32
		Visible bool
	}{{0, false}, {1, false}, {16, true}, {17, true}, {16 | 0x200, false}} {
		if studioItemFocus(c.State) != c.Visible {
			t.Fatal(c)
		}
	}
}
