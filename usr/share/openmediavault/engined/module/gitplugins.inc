<?php
/**
 * This file is part of openmediavault-gitplugins.
 *
 * @license   MIT, see /usr/share/doc/openmediavault-gitplugins/copyright
 * @copyright Copyright (c) 2026 openmediavault-gitplugins contributors
 */

/**
 * Adds the switch for the emails to System > Notification. The emails come
 * from 'omv-gitplugins update', which reads the switch itself.
 */
class OMVModuleGitPlugins extends \OMV\Engine\Module\ModuleAbstract implements
    \OMV\Engine\Module\INotification
{
    public function getName()
    {
        return "gitplugins";
    }

    public function getNotificationConfig()
    {
        return [
            [
                "id" => "gitplugins",
                "type" => gettext("System"),
                "title" => gettext("Git Plugins - New versions")
            ]
        ];
    }
}
