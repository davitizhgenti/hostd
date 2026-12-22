#!/bin/sh
# e2e-release.sh DEB VERSION good|broken: a fake GitHub release of hostd in
# /srv/gh (served at http://127.0.0.1:8099 by the e2e test): the package as
# VERSION (broken: its hostd exits at once), its SHA256SUMS, and the API's
# answers for its tag and, as the newest, for "latest".
set -eu
deb=$1 version=$2 kind=$3
url=http://127.0.0.1:8099
tag=v$(echo "$version" | tr '~' '-')
file=hostd_${version}_amd64.deb
asset=$(echo "$file" | tr '~' '.')  # as GitHub names an uploaded file: it takes no "~"
mkdir -p /srv/gh/releases/tags "/srv/gh/files/$tag"
d=$(mktemp -d)
dpkg-deb -R "$deb" "$d"
sed -i "s/^Version: .*/Version: $version/" "$d/DEBIAN/control"
[ "$kind" = good ] || printf '#!/bin/sh\nexit 1\n' > "$d/usr/bin/hostd"
dpkg-deb -b "$d" "/srv/gh/files/$tag/$file" >/dev/null
(cd "/srv/gh/files/$tag" && sha256sum "$file" > SHA256SUMS)
printf '{"tag_name": "%s", "assets": [{"name": "%s", "browser_download_url": "%s/files/%s/%s"}, {"name": "SHA256SUMS", "browser_download_url": "%s/files/%s/SHA256SUMS"}]}\n' \
    "$tag" "$asset" "$url" "$tag" "$file" "$url" "$tag" > "/srv/gh/releases/tags/$tag"
cp "/srv/gh/releases/tags/$tag" /srv/gh/releases/latest
