#!/bin/zsh
# Build the app from the command line (Xcode does the same with ⌘R / ⌘U).
#   ./build.sh            generate the Xcode project and build (Debug)
#   ./build.sh --open     ... and open the app
#   ./build.sh --test     run the logic tests (Swift vs the Python demo)
#   ./build.sh --release  Release build -> dist/SlingshotControl.app + .zip
#                         (to copy to another Mac: ../run-on-another-mac.md)
set -e
cd "$(dirname "$0")"
xcodegen generate --quiet
CONFIG=Debug
[[ "$1" == "--release" ]] && CONFIG=Release
COMMON=(-project SlingshotControl.xcodeproj -scheme SlingshotControl
        -configuration $CONFIG -derivedDataPath build -allowProvisioningUpdates)
# one destination, so xcodebuild does not warn "multiple matching
# destinations": Debug and tests for this Mac's chip, Release for any Mac
# (Apple silicon + Intel)
HERE=(-destination "platform=macOS,arch=$(uname -m)")
ANY=(-destination "generic/platform=macOS")
if [[ "$1" == "--test" ]]; then
    xcodebuild "${COMMON[@]}" "${HERE[@]}" -quiet test
    exit
fi
if [[ $CONFIG == Release ]]; then DEST=("${ANY[@]}"); else DEST=("${HERE[@]}"); fi
xcodebuild "${COMMON[@]}" "${DEST[@]}" -quiet build
APP="build/Build/Products/$CONFIG/SlingshotControl.app"
echo "Built $PWD/$APP"
if [[ "$1" == "--release" ]]; then
    # a clean copy and a zip that keeps the signature (ditto, not Finder zip)
    rm -rf dist
    mkdir dist
    ditto "$APP" dist/SlingshotControl.app
    ditto -c -k --keepParent dist/SlingshotControl.app dist/SlingshotControl.zip
    codesign --verify --deep --strict dist/SlingshotControl.app
    echo "Release: $PWD/dist/SlingshotControl.app"
    echo "         $PWD/dist/SlingshotControl.zip ($(du -h dist/SlingshotControl.zip | cut -f1))"
fi
if [[ "$1" == "--open" ]]; then
    open "$APP"
fi
