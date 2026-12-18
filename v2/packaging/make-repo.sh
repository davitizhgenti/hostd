#!/bin/sh
# make-repo.sh DIR [KEY-ID]: makes DIR (holding hostd_*.deb) an apt repository
# that apt reads as "URIs: <url of DIR>, Suites: ./". Keeps the five newest
# versions, so an update can go back to the one before. With a GnuPG key ID,
# signs it (InRelease); without one it is for tests (Trusted: yes).
set -eu
dir=$1
key=${2:-}
cd "$dir"
ls -1 hostd_*.deb | sort -V | head -n -5 | xargs -r rm -f
apt-ftparchive packages . > Packages
gzip -9 -k -f Packages
apt-ftparchive -o APT::FTPArchive::Release::Origin=hostd -o APT::FTPArchive::Release::Label=hostd release . > Release
if [ -n "$key" ]; then
    gpg --batch --yes --local-user "$key" --clearsign -o InRelease Release
fi
