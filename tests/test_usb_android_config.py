"""Manifest contract for screen/display transitions; no device interaction."""
from pathlib import Path
import xml.etree.ElementTree as ET


def test_usb_viewer_handles_fold_size_orientation_and_density_changes():
    manifest = Path(__file__).resolve().parents[1] / 'prototypes/usb-h264-android/app/src/main/AndroidManifest.xml'
    android = '{http://schemas.android.com/apk/res/android}'
    activity = next(a for a in ET.parse(manifest).getroot().findall('application/activity')
                    if a.get(android + 'name') == '.ViewerActivity')
    handled = set(activity.get(android + 'configChanges').split('|'))
    assert {'orientation', 'screenSize', 'smallestScreenSize', 'screenLayout', 'density'} <= handled
