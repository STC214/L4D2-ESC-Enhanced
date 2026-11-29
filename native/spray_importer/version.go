package main

const sprayStudioVersion = "1.12.1"

// Set by the portable packager from the release tag. Standalone builds leave it empty.
var portableReleaseVersion string

func studioWindowTitle(portableTag string) string {
	if portableTag != "" {
		return "CSP Spray Studio · 便携版 " + portableTag
	}
	return "CSP Spray Studio " + sprayStudioVersion + " · Go + Win32"
}
