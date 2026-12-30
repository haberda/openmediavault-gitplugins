#!/bin/bash
# Is the repository of this plugin added to its list once, and only once? For a
# throwaway VM: it purges the plugin and its settings. Run as root.
#
#   own-repository.sh NEW.deb OLD.deb...    OLD: versions before 0.2.2
set -u
export DEBIAN_FRONTEND=noninteractive
. /etc/default/openmediavault
[ -e /etc/omv-gitplugins-testvm ] || { echo "Only for a test VM: touch /etc/omv-gitplugins-testvm" >&2; exit 1; }
P=openmediavault-gitplugins; NEW=$(realpath "$1"); shift; FAILED=0

is() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: got '$2', expected '$3'"; FAILED=1; fi; }
inst() { apt-get install -y --allow-downgrades "$(realpath "$1")" >/dev/null 2>&1 || is "install $1" failed ok; sleep 3; }
purge() { apt-get purge -y $P >/dev/null 2>&1; }
rpc() { omv-rpc -u admin GitPlugins "$1" "$2"; }
names() { omv-gitplugins list | jq -r '[.[].package] | join(",")'; }
uuid() { omv-gitplugins list | jq -r '.[0].uuid'; }

purge
inst "$NEW"; is "a new installation has it" "$(names)" $P
rpc set "$(rpc get "{\"uuid\":\"$(uuid)\"}" | jq -c '.buildonly = true | del(.package)')" >/dev/null
is "it can be edited" "$(rpc get "{\"uuid\":\"$(uuid)\"}" | jq -c '[.package, .buildonly]')" "[\"$P\",true]"
inst "$NEW"; is "it is not added twice" "$(names)" $P
rpc delete "{\"uuid\":\"$(uuid)\"}" >/dev/null
inst "$NEW"; is "it stays removed" "$(names)" ""
apt-get remove -y $P >/dev/null 2>&1
inst "$NEW"; is "also after uninstalling the plugin" "$(names)" ""
for old; do
    inst "$old"; inst "$NEW"; is "and after going back to $(basename "$old")" "$(names)" ""
done
purge
for old; do
    inst "$old"; inst "$NEW"; is "an upgrade from $(basename "$old") adds it" "$(names)" $P; purge
    inst "$old"
    rpc set "{\"uuid\":\"$OMV_CONFIGOBJECT_NEW_UUID\",\"url\":\"https://github.com/haberda/$P\",\"branch\":\"\",\"subdir\":\"\",\"prerelease\":false,\"network\":false,\"buildonly\":false,\"trust\":true}" >/dev/null
    id=$(uuid); inst "$NEW"; is "but not if the user did already" "$(names) $(uuid)" "$P $id"; purge
done
exit $FAILED
