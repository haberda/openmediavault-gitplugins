#!/bin/sh
# This file is part of openmediavault-gitplugins.
#
# @license   MIT, see /usr/share/doc/openmediavault-gitplugins/copyright
# @copyright Copyright (c) 2026 openmediavault-gitplugins contributors

set -e

. /usr/share/openmediavault/scripts/helper-functions

if ! omv_config_exists "/config/services/gitplugins"; then
    omv_config_add_node "/config/services" "gitplugins"
    # A node of its own: OMV can not save an object that also contains the list.
    omv_config_add_node "/config/services/gitplugins" "settings"
    omv_config_add_key "/config/services/gitplugins/settings" "autocheck" "1"
    omv_config_add_key "/config/services/gitplugins/settings" "autobuild" "1"
    omv_config_add_node "/config/services/gitplugins" "repositories"
fi

exit 0
