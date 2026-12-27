"""Release and roll back the portable v1.15.9 action-group layout."""

import argparse

import release_studio_v158 as release

ROOT = release.ROOT
release.TAG, release.PREVIOUS = 'v1.15.9', 'v1.15.8'
release.BASE_SHA = 'f39240ce0859747cbdfc582be19ef58198c5f4b9457d054213cc49758ef4bef3'
release.BASE = ROOT / 'dist/release_v1.15.8/L4D2_Tools_Portable_v1.15.8.zip'
release.OUT = ROOT / 'dist/release_v1.15.9/L4D2_Tools_Portable_v1.15.9.zip'
release.WORK = ROOT / 'reports/release_v1.15.9'
release.PREVIEW = release.WORK / 'studio-preview.png'
release.NOTES = 'docs/releases/v1.15.9.md'
release.DOCS = (release.NOTES, *release.DOCS[1:])
release.RELEASE_TITLE = '喷漆工作台按钮区均分'
release.LAYOUT_REVIEW = ROOT / 'tools/review_studio_layout.py'
release.EXTRA_INPUTS = (ROOT / 'tools/release_studio_v159.py', release.LAYOUT_REVIEW,
                        ROOT / 'docs/images/spray-studio-preview.png')
release.EXTRA_GO_TESTS = frozenset({'TestStudioActionGroupsBalanced', 'TestStudioButtonPaintCoversCorners',
                                    'TestStudioDividersFitAtReducedScale'})

if __name__ == '__main__':
    actions = {'package': release.package, 'preflight': release.preflight, 'publish': release.publish,
               'deploy': release.production, 'rollback': lambda: release.production(reverse=True)}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=actions)
    actions[parser.parse_args().action]()
