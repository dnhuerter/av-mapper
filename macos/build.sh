#!/bin/bash
set -eu
cd "$(dirname "$0")"
app="${1:-audiomap.app}"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/web" "$app/Contents/Resources/core"
cp web/* "$app/Contents/Resources/web/"
cp core/*.py "$app/Contents/Resources/core/"
cp ../{config,daw,detection,editorial,problems,releases,storage,timeline,workers,workspace}.py "$app/Contents/Resources/core/"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>audiomap</string>
<key>CFBundleDisplayName</key><string>audiomap</string>
<key>CFBundleIdentifier</key><string>local.avmapper.projectview</string>
<key>CFBundleExecutable</key><string>avmapper</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.1.0</string>
<key>CFBundleVersion</key><string>1</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSPrincipalClass</key><string>NSApplication</string>
<key>CFBundleIconFile</key><string>avmapper.icns</string>
</dict></plist>
PLIST
if [[ -f ../Credentials/oauth_client.json ]]; then cp ../Credentials/oauth_client.json "$app/Contents/Resources/google_client.json"; fi
if [[ -f avmapper.icns ]]; then cp avmapper.icns "$app/Contents/Resources/"; fi
swiftc -module-cache-path "$PWD/swiftcache" -O main.swift GoogleLogin.swift ProjectList.swift -o "$app/Contents/MacOS/avmapper"
codesign --force --sign - "$app"
