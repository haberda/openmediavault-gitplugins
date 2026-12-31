#!/bin/sh
# Install or update openmediavault-gitplugins from its latest release on GitHub.
#
#   wget -qO- https://raw.githubusercontent.com/haberda/openmediavault-gitplugins/main/install.sh | sh
#
# Run it as root on openmediavault 8. It does nothing if the plugin is up to date.
#
# @license   MIT, see LICENSE
# @copyright Copyright (c) 2026 openmediavault-gitplugins contributors

set -eu

PACKAGE=openmediavault-gitplugins
REPOSITORY=haberda/openmediavault-gitplugins

stop() {
    echo "Not installed: $*" >&2
    exit 1
}

# The version of a package if it is completely installed.
installed() {
    dpkg-query -W -f '${db:Status-Status} ${Version}\n' "$1" 2>/dev/null |
        sed -n 's/^installed //p'
}

# Only encrypted, also after a redirect.
get() {
    curl -q --silent --show-error --fail --location --proto =https --proto-redir =https \
        --connect-timeout 20 --max-time 300 --retry 2 --output "$2" "$1"
}

# Prints version, size and SHA-256 of the package in the description of a release.
read_release() {
    python3 -I - "$1" "$PACKAGE" <<'PYTHON'
import json, re, sys
try:
    with open(sys.argv[1]) as f:
        release = json.load(f)
    version = re.sub("^v", "", release["tag_name"]).replace("_", "~")
    if re.fullmatch(r"[0-9][0-9A-Za-z.+~-]*", version):
        for asset in release["assets"]:
            digest = re.fullmatch(r"sha256:([0-9a-f]{64})", asset.get("digest") or "")
            # GitHub writes "." for "~" in names.
            if digest and asset["name"] == "%s_%s_all.deb" % (sys.argv[2], version.replace("~", ".")):
                print(version, release["tag_name"], asset["name"], int(asset["size"]), digest[1])
                break
except (ValueError, KeyError, TypeError, AttributeError):
    pass
PYTHON
}

# Everything is in a function that is called in the last line: if only a part
# of this script arrives, nothing is run.
main() {
    export LC_ALL=C PATH="$PATH:/usr/sbin:/sbin"

    [ "$(id -u)" = 0 ] || stop "please run this as root, for example in an SSH session of root."
    command -v dpkg-query >/dev/null || stop "this system is not openmediavault 8."
    omv=$(installed openmediavault)
    case "$omv" in
        8.*) ;;
        "") stop "this system is not openmediavault 8." ;;
        *) stop "this needs openmediavault 8, but version $omv is installed." ;;
    esac
    for tool in curl python3; do
        command -v "$tool" >/dev/null || stop "$tool is missing. Install it with: apt-get install $tool"
    done

    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    trap 'exit 130' HUP INT TERM
    chmod 755 "$tmp"        # apt reads the package as another user

    echo "Looking for the latest release ..."
    get "https://api.github.com/repos/$REPOSITORY/releases/latest" "$tmp/release" ||
        stop "GitHub could not be reached, or it refused the request. Please try again later."
    # shellcheck disable=SC2046
    set -- $(read_release "$tmp/release")
    [ $# = 5 ] || stop "the latest release has no package yet. Please try again later."
    version=$1 tag=$2 name=$3 size=$4 checksum=$5

    old=$(installed "$PACKAGE")
    if [ -n "$old" ] && dpkg --compare-versions "$old" ge "$version"; then
        echo "$PACKAGE $old is installed already. The latest release is $version."
        exit 0
    fi

    echo "Downloading $PACKAGE $version ..."
    deb="$tmp/$PACKAGE.deb"
    get "https://github.com/$REPOSITORY/releases/download/$tag/$name" "$deb" ||
        stop "the package could not be downloaded. Please try again later."
    [ "$(wc -c <"$deb")" -eq "$size" ] || stop "the download is incomplete. Please try again."
    [ "$(sha256sum <"$deb" | cut -d ' ' -f 1)" = "$checksum" ] ||
        stop "the download is damaged: its checksum is wrong. Please try again."
    found=$(dpkg-deb -W --showformat '${Package} ${Version} ${Architecture}' "$deb" 2>/dev/null) ||
        stop "the downloaded file is not a Debian package."
    [ "$found" = "$PACKAGE $version all" ] ||
        stop "the downloaded file is the wrong package: $found"

    # From here on apt must not read this script as its input. The variable
    # keeps an installed older version from starting its own check now.
    export DEBIAN_FRONTEND=noninteractive OMV_GITPLUGINS_REFRESH=1
    echo "Updating the package lists ..."
    if ! apt-get update -qq </dev/null >"$tmp/update" 2>&1; then
        cat "$tmp/update"
        echo "Some package lists could not be updated. Trying anyway ..."
    fi
    echo "Installing ..."
    apt-get install -y -o DPkg::Lock::Timeout=300 -o Dpkg::Options::=--force-confdef \
        -o Dpkg::Options::=--force-confold "$deb" </dev/null ||
        stop "apt reported the problem above. It is safe to run this again."
    [ "$(installed "$PACKAGE")" = "$version" ] || stop "apt did not install version $version."

    echo
    echo "$PACKAGE $version is installed. Reload the web interface of openmediavault"
    echo "and open System > Git Plugins. From now on the plugin updates itself together"
    echo "with the normal updates."
}

main "$@"
