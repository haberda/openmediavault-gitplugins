#!/bin/sh
# This file is part of openmediavault-gitplugins.
#
# @license   MIT, see /usr/share/doc/openmediavault-gitplugins/copyright
# @copyright Copyright (c) 2026 openmediavault-gitplugins contributors

set -e

. /usr/share/openmediavault/scripts/helper-functions

if ! omv_config_exists "/config/services/gitplugins"; then
    omv_config_add_node "/config/services" "gitplugins"
    omv_config_add_key "/config/services/gitplugins" "autocheck" "1"
    omv_config_add_key "/config/services/gitplugins" "autobuild" "1"
    omv_config_add_node "/config/services/gitplugins" "repositories"
fi

exit 0
