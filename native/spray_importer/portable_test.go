package main

import (
	"archive/zip"
	"bytes"
	"io"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func portablePayload(t *testing.T) string {
	t.Helper()
	root := t.TempDir()
	packed, err := readVPK(embeddedVPK)
	must(t, err)
	for _, p := range expectedPaths() {
		data := embeddedVPK
		if strings.HasPrefix(p, "update/") {
			data = packed[strings.TrimPrefix(p, "update/")]
		}
		must(t, atomicWrite(filepath.Join(root, filepath.FromSlash(p)), data))
	}
	must(t, atomicWrite(filepath.Join(root, filepath.FromSlash(selectorDLLPath)), embeddedSelectorDLL))
	copyTestCPair(t, root)
	return root
}

func testCPayload(t *testing.T) string {
	t.Helper()
	root := t.TempDir()
	copyTestCPair(t, root)
	return root
}

func copyTestCPair(t *testing.T, root string) {
	t.Helper()
	paths := []string{cVPKPath, cDLLPath}
	if payload := os.Getenv("CSP_PORTABLE_TEST_PAYLOAD"); payload != "" {
		for _, p := range paths {
			data, err := os.ReadFile(filepath.Join(payload, filepath.FromSlash(p)))
			must(t, err)
			must(t, atomicWrite(filepath.Join(root, filepath.FromSlash(p)), data))
		}
	} else {
		// Unversioned tests use the immutable release matching the C pins.
		release, err := zip.OpenReader("../../dist/release_v1.15.5/L4D2_Tools_Portable_v1.15.5.zip")
		must(t, err)
		defer release.Close()
		for _, p := range paths {
			f, err := release.Open("game/" + p)
			must(t, err)
			data, err := io.ReadAll(f)
			must(t, err)
			must(t, f.Close())
			must(t, atomicWrite(filepath.Join(root, filepath.FromSlash(p)), data))
		}
	}
}

func TestPortableInstallAndExactRollback(t *testing.T) {
	a := actionFixture(t)
	_, err := a.ResetDefaults()
	must(t, err)
	slots, err := os.ReadFile(filepath.Join(a.Home, "slots.json"))
	must(t, err)
	// Existing custom game VPK is a backup target, never the payload source.
	must(t, atomicWrite(filepath.Join(a.Game, "left4dead2/addons", vpkName), []byte("custom game spray")))
	must(t, atomicWrite(filepath.Join(a.Game, "left4dead2/addons", cProjectVPK), []byte("old C")))
	before := actionTree(t, a.Game)
	payload := portablePayload(t)
	plan, err := a.PlanPortableInstall(payload, true)
	must(t, err)
	if plan.Kind != "install-bundle" || len(plan.After) != 85 {
		t.Fatal("incomplete portable payload", len(plan.After))
	}
	_, err = a.ApplyGamePlan(plan, true)
	must(t, err)
	for p, expected := range plan.After {
		actual, err := readGameFile(a.Game, p)
		must(t, err)
		if actual.gameFileState != expected.gameFileState {
			t.Fatal("installed bytes differ", p)
		}
	}
	again, err := a.PlanPortableInstall(payload, true)
	must(t, err)
	if len(again.After) != 0 {
		t.Fatal("portable install not idempotent")
	}
	must(t, a.RollbackGameAction(true))
	if !reflect.DeepEqual(actionTree(t, a.Game), before) {
		t.Fatal("portable rollback differs")
	}
	current, err := os.ReadFile(filepath.Join(a.Home, "slots.json"))
	must(t, err)
	if !bytes.Equal(slots, current) {
		t.Fatal("portable install changed user's catalog")
	}
}

func TestPortableRejectsCorruptAndChangedPayload(t *testing.T) {
	a := actionFixture(t)
	before := actionTree(t, a.Game)
	payload := portablePayload(t)
	for _, p := range []string{"left4dead2/addons/" + vpkName, expectedPaths()[1], selectorDLLPath, "left4dead2/addons/" + cProjectVPK, "bin/neko/plugins/CSessionDefaults.dll"} {
		path := filepath.Join(payload, filepath.FromSlash(p))
		original, err := os.ReadFile(path)
		must(t, err)
		must(t, atomicWrite(path, []byte("not original published bytes")))
		if _, err := a.PlanPortableInstall(payload, true); err == nil {
			t.Fatal("corrupt payload accepted", p)
		}
		must(t, atomicWrite(path, original))
	}
	plan, err := a.PlanPortableInstall(payload, true)
	must(t, err)
	path := "left4dead2/addons/" + cProjectVPK
	must(t, atomicWrite(filepath.Join(a.Game, filepath.FromSlash(path)), []byte("external edit after confirmation")))
	if _, err = a.ApplyGamePlan(plan, true); err == nil {
		t.Fatal("confirmation race accepted")
	}
	before[path] = digest([]byte("external edit after confirmation"))
	if !reflect.DeepEqual(actionTree(t, a.Game), before) {
		t.Fatal("failed portable preflight changed game")
	}
}

func TestPortableAddonEnableCPreservation(t *testing.T) {
	for _, legacy := range []bool{false, true} {
		name := cProjectVPK
		if legacy {
			var err error
			name, err = legacyAddonName(name)
			must(t, err)
		}
		for _, present := range []bool{false, true} {
			raw := []byte("AddonList {\r\n\"other.vpk\" \"1\" // keep\r\n")
			if legacy {
				raw = append(raw, []byte("// "+name+"\r\n")...)
			}
			if present {
				raw = append(raw, []byte("\""+name+"\" \"0\"\r\n")...)
			}
			raw = append(raw, '}')
			after, err := patchProjectAddons(raw, false, true)
			must(t, err)
			if !bytes.Contains(after, []byte("\""+name+"\"")) || !bytes.Contains(after, []byte("\"other.vpk\" \"1\" // keep\r\n")) {
				t.Fatal("C encoding/foreign bytes changed")
			}
			again, err := patchProjectAddons(after, false, true)
			must(t, err)
			if !bytes.Equal(after, again) {
				t.Fatal("C enable not idempotent")
			}
		}
	}
}

func TestSelectorNameMigrationWithLegacyCodePage(t *testing.T) {
	gbk, err := legacyAddonName(vpkName)
	must(t, err)
	for _, sample := range []struct {
		key, comment string
	}{{vpkName, "preserve utf8"}, {gbk, gbk}} {
		raw := []byte("AddonList {\r\n// " + sample.comment + "\r\n\"" + legacyVPKName + "\" \"1\"\r\n}")
		result, err := patchProjectAddonEntries(raw, false, true, true)
		must(t, err)
		for _, want := range []string{"// " + sample.comment + "\r\n", "\"" + legacyVPKName + "\" \"0\"",
			"\"" + sample.key + "\"\t\"1\""} {
			if !bytes.Contains(result, []byte(want)) {
				t.Fatal("missing migration entry", want)
			}
		}
		repeat, err := patchProjectAddonEntries(result, false, true, true)
		must(t, err)
		if !bytes.Equal(repeat, result) {
			t.Fatal("migration not idempotent")
		}
		clean, err := patchProjectAddons(result, true)
		must(t, err)
		if bytes.Contains(clean, []byte("\""+legacyVPKName+"\"")) ||
			bytes.Contains(clean, []byte("\""+sample.key+"\"")) {
			t.Fatal("cleanup retained a selector entry")
		}
	}
}
