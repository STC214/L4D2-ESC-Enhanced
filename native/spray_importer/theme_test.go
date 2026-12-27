package main

import (
	"math"
	"testing"
	"unsafe"
)

func TestStudioGeometryBounds(t *testing.T) {
	contains := func(a, b placement) bool {
		return b.W > 0 && b.H > 0 && b.X >= a.X && b.Y >= a.Y && b.X+b.W <= a.X+a.W && b.Y+b.H <= a.Y+a.H
	}
	overlaps := func(a, b placement) bool {
		return a.X < b.X+b.W && b.X < a.X+a.W && a.Y < b.Y+b.H && b.Y < a.Y+a.H
	}
	for _, size := range [][2]int{{studioMinW, studioMinH}, {904, 611}, {1040, 680}, {1264, 741}, {1904, 1001}} {
		w, h := size[0], size[1]
		p := studioGeometry(w, h)
		cards := [][]placement{
			{p.Labels[0], p.Labels[4]},
			{p.Labels[1], p.Path, p.Labels[3], p.Minimum},
			{p.Labels[5], p.List},
			{p.Labels[2], p.Preview, p.Labels[6]},
			append(append([]placement{}, p.Groups[:]...), p.Buttons[:]...),
			{p.Labels[7], p.Status, p.Progress},
		}
		for i, card := range p.Cards {
			if !contains(placement{0, 0, w, h}, card) {
				t.Fatal("card outside client", size, card)
			}
			for _, previous := range p.Cards[:i] {
				if overlaps(card, previous) {
					t.Fatal("overlapping cards", size, previous, card)
				}
			}
			for j, control := range cards[i] {
				if !contains(card, control) {
					t.Fatal("control outside card", size, i, control)
				}
				for _, previous := range cards[i][:j] {
					if overlaps(control, previous) {
						t.Fatal("overlapping controls", size, i, control, previous)
					}
				}
			}
		}
		if p.Preview.W != p.Preview.H {
			t.Fatal("preview must stay square", size)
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
	for _, action := range studioActions {
		for _, state := range []uint32{0, 1, 4, 16} {
			base, ink, _ := studioActionColors(uint32(action.ID), state, true)
			pairs = append(pairs, [2]uintptr{ink, base})
		}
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

func TestStudioWorkAreaScale(t *testing.T) {
	for _, c := range []struct {
		requested, want float64
		w, h            int
	}{
		{1, 1, 1280, 680}, {1.5, 1.5, 1600, 1000},
		{1.5, 620.0 / studioMinH, 1240, 620},
		{1.5, 900.0 / studioMinW, 900, 950},
		{1.25, 1.25, 0, 0},
	} {
		if got := studioFitScale(c.requested, c.w, c.h); got != c.want {
			t.Fatalf("work area %dx%d at %.2f produced %f; want %f", c.w, c.h, c.requested, got, c.want)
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
	build, _, _ := studioActionColors(102, 0, false)
	spray, _, _ := studioActionColors(103, 0, false)
	full, _, _ := studioActionColors(fullDeployButtonID, 0, false)
	if build != studioAccent || spray == full || spray == build || full == build {
		t.Fatal("local build, spray update and full deploy must look distinct")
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
