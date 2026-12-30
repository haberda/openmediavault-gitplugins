#!/bin/bash
# Test on a real openmediavault, in a throwaway VM: it installs packages and
# changes the configuration. Run as root with this plugin installed.
#
#   updates.sh [1|2|3]    only this part, about 90 seconds each
#
# Makes a small plugin in a local git repository, serves it with a plain web
# server, and goes through its life: add, install, update with apt, a build
# that wants to download, a moved tag, going back, a branch, a folder, and
# ready-made packages of releases.
set -u
export DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8
. /etc/default/openmediavault
[ -e /etc/omv-gitplugins-testvm ] || { echo "Only for a test VM: touch /etc/omv-gitplugins-testvm" >&2; exit 1; }
PART=${1:-123}
W=$(mktemp -d); G=$W/www/demo; P=openmediavault-gitdemo; FAILED=0
trap 'kill $WEB 2>/dev/null; rm -rf "$W"' EXIT
chmod 755 "$W"

ok() { echo "ok   $1"; }
bad() { echo "FAIL $1"; FAILED=1; }
is() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1: got '${2:0:400}', expected '$3'"; fi; }
has() { if [[ "$2" == *"$3"* ]]; then ok "$1"; else bad "$1: '$3' is not in '${2:0:600}'"; fi; }
rpc() { omv-rpc -u admin GitPlugins "$1" "${2:-"{}"}" 2>&1 | sed 's:\\/:/:g'; }
row() { omv-gitplugins list | jq -r --arg p "$P" --arg f "$1" '.[] | select(.package == $p) | .[$f]'; }
installed() { dpkg-query -W -f '${Version}' $P 2>/dev/null; }
# add URL [JSON with other values]
add() { rpc set "$(jq -nc --arg u "$1" --arg n "$OMV_CONFIGOBJECT_NEW_UUID" --argjson x "${2:-"{}"}" \
    '{uuid:$n,url:$u,branch:"",subdir:"",prerelease:false,network:false,buildonly:false,trust:true} + $x')"; }
run() { omv-gitplugins run "$1" "$(row uuid)" 2>&1; }
settle() { sleep 2; for _ in $(seq 120); do systemctl is-active -q omv-gitplugins-update.service || [ "$(systemctl show -P ActiveState omv-gitplugins-update.service)" = activating ] || return 0; sleep 1; done; }

git() { command git -c user.name=t -c user.email=t@example.org -c init.defaultBranch=main "$@"; }
# release VERSION [extra line of debian/rules] [folder]
release() {
    local d=$G/${3:-.}
    mkdir -p "$d/debian/source"
    printf 'Source: %s\nMaintainer: T <t@example.org>\nBuild-Depends: debhelper-compat (= 13)\n\nPackage: %s\nArchitecture: all\nDepends: openmediavault, ${misc:Depends}\nDescription: Demo\n Text.\n' $P $P >"$d/debian/control"
    printf '#!/usr/bin/make -f\n%%:\n\tdh $@\n%b' "${2:-}" >"$d/debian/rules"; chmod 755 "$d/debian/rules"
    printf '%s (%s) unstable; urgency=low\n\n  * Change in %s.\n\n -- T <t@example.org>  Wed, 30 Dec 2026 12:00:00 +0000\n\n' $P "$1" "$1" |
        cat - "$d/debian/changelog" >"$W/c" 2>/dev/null; mv "$W/c" "$d/debian/changelog"
    (cd "$G" && git add -A && git commit -qm "$1" && git tag -f "v${1//\~/_}" >/dev/null && git update-server-info)
}

mkdir -p "$G"; (cd "$G" && git init -q)
(cd "$W/www" && exec python3 -m http.server --bind 127.0.0.1 8099 >/dev/null 2>&1) & WEB=$!
URL=http://127.0.0.1:8099/demo/.git
sleep 1

echo x >"$G/README"; (cd "$G" && git add -A && git commit -qm x && git update-server-info)
has "a repository without a package is refused" "$(add $URL)" "has no debian/control"
has "a missing repository is refused" "$(add http://127.0.0.1:8099/none)" "error"
has "a link with a login is refused" "$(add http://a:b@127.0.0.1:8099/demo)" "error"
has "trust has to be confirmed" "$(add $URL '{"trust":false}')" "trust the author"
release 1.0~rc1
has "only pre-releases are explained" "$(add $URL)" "only pre-releases"
release 1.0
has "a repository can be added" "$(add $URL)" "\"package\":\"$P\""
has "but only once" "$(add $URL)" "in the list already"
is "it is not installed" "$(row status)" new
run install >"$W/log"; is "install" "$? $(installed) $(row status)" "0 1.0 ok"
has "openmediavault lists it" "$(jq -c '.[]|[.name,.repository,.installed]' /var/lib/openmediavault/apt/pluginsindex.json)" "[\"$P\",\"Git Plugins/git\",true]"

if [[ $PART == *1* ]]; then
release 1.1
apt-get update >"$W/log" 2>&1; is "apt-get update works" $? 0
settle
is "the update is built by itself" "$(row available) $(row status)" "1.1 updateready"
has "the Updates page lists it" "$(jq -r '.[]|.name+" "+.version' /var/lib/openmediavault/apt/upgradeindex.json)" "$P 1.1"
apt-get install -y --only-upgrade $P >"$W/log" 2>&1
is "apt installs it" "$(installed) $(row status)" "1.1 ok"

out=$(run rollback); is "going back" "$(installed) $(row status) $(row rollback)" "1.0 skipped "
apt-get update >/dev/null 2>&1; settle
is "the skipped version is not offered again" "$(row status) $(apt-cache policy $P | awk '/Candidate/ {print $2}')" "skipped 1.0"
fi

if [[ $PART == *2* ]]; then
release 1.2 'override_dh_auto_build:\n\tperl -MIO::Socket::INET -e '"'"'IO::Socket::INET->new("deb.debian.org:80") or die "Could not resolve host\\n"'"'"'\n'
out=$(run install); is "a build that downloads fails" "$? $(installed) $(row status)" "1 1.0 failed"
has "and says what to do" "$(row notes)" "Network access during the build"
rpc set "$(rpc get "{\"uuid\":\"$(row uuid)\"}" | jq -c '.network = true | del(.package)')" >/dev/null
out=$(run install); is "with network access it works" "$? $(installed) $(row status)" "0 1.2 ok"

release 1.3 'override_dh_auto_build:\n\tid -u; ls -ld /srv /root /home; test ! -e /etc/openmediavault; test ! -e /var/lib/openmediavault-gitplugins\n'
out=$(run install); is "a build does not see this system" "$? $(installed)" "0 1.3"
(cd "$G" && echo y >>README && git add -A && git commit -qm y && git tag -f v1.3 >/dev/null && git update-server-info)
omv-gitplugins check >/dev/null
is "a moved tag is noticed" "$(row status) $(row caninstall)" "changed false"
out=$(run install); is "and not built" $? 1
rpc accept "{\"uuid\":\"$(row uuid)\"}" >/dev/null; is "until it is accepted" "$(row status) $(row caninstall)" "update true"
out=$(run install); is "then the new commit is installed" "$? $(installed) $(row status)" "0 1.3 ok"

has "automatic builds can be turned off" "$(rpc setSettings '{"autocheck":true,"autobuild":false}')" '"autobuild":false'
release 1.4; apt-get update >/dev/null 2>&1; settle
is "without automatic builds it only tells" "$(row status) $(apt-cache policy $P | awk '/Candidate/ {print $2}')" "update 1.3"
rpc setSettings '{"autocheck":true,"autobuild":true}' >/dev/null

rpc delete "{\"uuid\":\"$(row uuid)\"}" >/dev/null
is "removing it from the list keeps the plugin" "$(installed) $(ls /var/lib/openmediavault-gitplugins/repo/ | grep -c gitdemo)" "1.3 0"
(cd "$G" && git checkout -qb dev); release 1.5 "" sub/dir
has "a folder of a branch can be added" "$(add $URL '{"branch":"dev","subdir":"sub/dir"}')" "$P"
out=$(run install); is "and installed" "$? $(installed | sed 's/git.*//')" "0 1.5+"
fi
if [[ $PART == *3* ]]; then
# The addresses of Gitea and Forgejo, as plain files.
rpc delete "{\"uuid\":\"$(row uuid)\"}" >/dev/null
mkdir -p "$W/www/t"; ln -s ../demo/.git "$W/www/t/demo.git"
# asset VERSION [version in the package] [its name]: attach a package to a release
asset() {
    local r=$W/deb f=${P}_$1_all.deb d=$W/www/t/demo/releases/download/v$1 a=$W/www/api/v1/repos/t/demo/releases/tags
    rm -rf "$r"; mkdir -p "$r/DEBIAN" "$r/usr/share/gitdemo" "$d" "$a"; echo ready-made >"$r/usr/share/gitdemo/origin"
    printf 'Package: %s\nVersion: %s\nArchitecture: all\nMaintainer: T <t@example.org>\nDepends: openmediavault\nDescription: Demo\n' "${3:-$P}" "${2:-$1}" >"$r/DEBIAN/control"
    dpkg-deb --root-owner-group -b "$r" "$d/$f" >/dev/null
    jq -n --arg t "v$1" --arg n "$f" --argjson s "$(stat -c %s "$d/$f")" '{tag_name:$t,draft:false,assets:[{name:$n,size:$s,browser_download_url:"http://127.0.0.1:1/x"}]}' >"$a/v$1"
}
readymade() { cat /usr/share/gitdemo/origin 2>/dev/null || echo built; }
release 2.0; asset 2.0
has "a repository with releases" "$(add ${URL%demo/.git}t/demo.git)" "$P"
rm -f /var/lib/openmediavault-gitplugins/build/chroot-*
out=$(run install); is "the ready-made package is installed" "$? $(installed) $(readymade) $(row installedorigin)" "0 2.0 ready-made release"
is "without a Debian to build in" "$(ls /var/lib/openmediavault-gitplugins/build | grep -c chroot)" 0
release 2.1; asset 2.1; apt-get update >/dev/null 2>&1; settle
is "an update is downloaded by itself" "$(row status) $(row availableorigin)" "updateready release"
apt-get install -y --only-upgrade $P >/dev/null 2>&1; is "and apt installs it" "$(installed) $(readymade)" "2.1 ready-made"
release 2.2; asset 2.2 2.2 openmediavault-other
out=$(run install); is "a package of another plugin is not used" "$? $(installed) $(readymade) $(row installedorigin)" "0 2.2 built build"
has "and the log says why" "$out" "contains openmediavault-other 2.2 instead of"
release 2.3; asset 2.3 9.9
out=$(run install); is "nor one with another version" "$? $(installed) $(readymade)" "0 2.3 built"
release 2.4
out=$(run install); is "without a release it is built" "$? $(installed) $(readymade)" "0 2.4 built"
rpc set "$(rpc get "{\"uuid\":\"$(row uuid)\"}" | jq -c '.buildonly = true | del(.package)')" >/dev/null
release 2.5; asset 2.5
out=$(run install); is "building from source can be demanded" "$? $(installed) $(readymade)" "0 2.5 built"
fi
rpc delete "{\"uuid\":\"$(row uuid)\"}" >/dev/null
apt-get purge -y $P >/dev/null 2>&1
is "no failed units" "$(systemctl --failed --plain --no-legend | grep -c gitplugins)" 0
is "nothing is left in the folder of the builds" "$(ls /var/lib/openmediavault-gitplugins/build | grep -cE '^(work|tmp)')" 0
exit $FAILED
