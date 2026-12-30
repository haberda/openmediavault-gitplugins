<?php
/**
 * This file is part of openmediavault-gitplugins.
 *
 * @license   MIT, see /usr/share/doc/openmediavault-gitplugins/copyright
 * @copyright Copyright (c) 2026 openmediavault-gitplugins contributors
 */

/**
 * The list of repositories and its settings. Everything else is done by
 * /usr/sbin/omv-gitplugins.
 */
class OMVRpcServiceGitPlugins extends \OMV\Rpc\ServiceAbstract
{
    const TOOL = "/usr/sbin/omv-gitplugins";
    const MODEL = "conf.service.gitplugins";
    const REPOSITORY = "conf.service.gitplugins.repository";

    public function getName()
    {
        return "GitPlugins";
    }

    public function initialize()
    {
        $this->registerMethod("getSettings");
        $this->registerMethod("setSettings");
        $this->registerMethod("getList");
        $this->registerMethod("get");
        $this->registerMethod("set");
        $this->registerMethod("delete");
        $this->registerMethod("check");
        $this->registerMethod("build");
        $this->registerMethod("install");
        $this->registerMethod("rollback");
        $this->registerMethod("accept");
        $this->registerMethod("getDetails");
        $this->registerMethod("getLog");
    }

    private function assertAdmin($context)
    {
        $this->validateMethodContext($context, ["role" => OMV_ROLE_ADMINISTRATOR]);
    }

    private function command(...$args)
    {
        return new \OMV\System\Process(self::TOOL,
            array_map(fn($arg) => escapeshellarg(strval($arg)), $args));
    }

    /**
     * Run the tool and return what it prints. Its errors are meant for the
     * user, so they are shown without the command line.
     */
    private function tool(...$args)
    {
        $cmd = $this->command(...$args);
        $cmd->setRedirect2toFile($file = tempnam(sys_get_temp_dir(), "gitplugins"));
        try {
            $cmd->setQuiet(true);
            $cmd->execute($output, $exitStatus);
            if (0 !== $exitStatus) {
                $lines = explode("\n", trim(file_get_contents($file)));
                throw new \OMV\Exception("%s", end($lines) ?: "The command failed.");
            }
        } finally {
            unlink($file);
        }
        return implode("\n", $output);
    }

    /**
     * Run the tool in the background and show its output in a dialog.
     */
    private function toolBg(...$args)
    {
        return $this->execBgProc(function ($bgStatusFilename, $bgOutputFilename) use ($args) {
            $cmd = $this->command(...$args);
            $cmd->setRedirect2to1();
            if (0 !== $this->exec($cmd, $output, $bgOutputFilename)) {
                throw new \OMV\Exception("%s", trim(strval(end($output))) ?: "The command failed.");
            }
            return $output;
        });
    }

    public function getSettings($params, $context)
    {
        $this->assertAdmin($context);
        $object = \OMV\Config\Database::getInstance()->get(self::MODEL);
        return ["autocheck" => $object->get("autocheck"), "autobuild" => $object->get("autobuild")];
    }

    public function setSettings($params, $context)
    {
        $this->assertAdmin($context);
        $this->validateMethodParams($params, "rpc.gitplugins.setsettings");
        $db = \OMV\Config\Database::getInstance();
        $object = $db->get(self::MODEL);
        $object->set("autocheck", $params["autocheck"]);
        $object->set("autobuild", $params["autobuild"]);
        $db->set($object);
        return $this->getSettings(null, $context);
    }

    public function getList($params, $context)
    {
        $this->assertAdmin($context);
        $this->validateMethodParams($params, "rpc.common.getlist");
        $rows = json_decode($this->tool("list"), true, 512, JSON_THROW_ON_ERROR);
        return $this->applyFilter($rows, $params["start"], $params["limit"],
            $params["sortfield"] ?? null, $params["sortdir"] ?? null, $params["search"] ?? null);
    }

    public function get($params, $context)
    {
        $this->assertAdmin($context);
        $this->validateMethodParams($params, "rpc.common.objectuuid");
        return \OMV\Config\Database::getInstance()->getAssoc(self::REPOSITORY, $params["uuid"]);
    }

    /**
     * Add or change a repository. It is read first, so a link that can not
     * work is refused with the reason, and the name of the plugin is stored:
     * the repository can not replace another package later.
     */
    public function set($params, $context)
    {
        $this->assertAdmin($context);
        $this->validateMethodParams($params, "rpc.gitplugins.set");
        $db = \OMV\Config\Database::getInstance();
        $object = new \OMV\Config\ConfigObject(self::REPOSITORY);
        $isNew = $params["uuid"] === \OMV\Environment::get("OMV_CONFIGOBJECT_NEW_UUID");
        $package = "";
        if ($isNew) {
            if (true !== ($params["trust"] ?? false)) {
                throw new \OMV\Exception(
                    "Please confirm that you trust the author of this repository.");
            }
        } else {
            $package = $db->get(self::REPOSITORY, $params["uuid"])->get("package");
        }
        $url = rtrim(trim($params["url"]), "/");
        $subdir = trim($params["subdir"], "/");
        if (in_array("..", explode("/", $subdir))) {
            throw new \OMV\Exception("The folder must be inside the repository.");
        }
        $args = ["probe", $url, "--branch=" . $params["branch"], "--subdir=" . $subdir];
        if ($params["prerelease"]) {
            $args[] = "--prerelease";
        }
        $found = json_decode($this->tool(...$args), true, 512, JSON_THROW_ON_ERROR);
        if ("" !== $package && $package !== $found["package"]) {
            throw new \OMV\Exception("This repository builds %s, not %s. Add it as a new one.",
                $found["package"], $package);
        }
        foreach ($db->getAssoc(self::REPOSITORY) as $other) {
            if ($other["package"] === $found["package"] && $other["uuid"] !== $params["uuid"]) {
                throw new \OMV\Exception("%s is in the list already, from %s.",
                    $found["package"], $other["url"]);
            }
        }
        $object->setAssoc([
            "uuid" => $params["uuid"],
            "url" => $url,
            "branch" => $params["branch"],
            "subdir" => $subdir,
            "prerelease" => $params["prerelease"],
            "network" => $params["network"],
            "package" => $found["package"]
        ]);
        $db->set($object);
        // Fill the row. A problem is shown there.
        try {
            $this->tool("check", $object->get("uuid"));
        } catch (\Exception $e) {
        }
        return $object->getAssoc();
    }

    /**
     * Stop following a repository. An installed plugin stays installed.
     */
    public function delete($params, $context)
    {
        $this->assertAdmin($context);
        $this->validateMethodParams($params, "rpc.common.objectuuid");
        $db = \OMV\Config\Database::getInstance();
        $object = $db->get(self::REPOSITORY, $params["uuid"]);
        foreach (json_decode($this->tool("list"), true) as $row) {
            if ($row["uuid"] === $params["uuid"] && $row["busy"]) {
                throw new \OMV\Exception("A job for this repository is running. Please wait until it has finished.");
            }
        }
        $db->delete($object);
        $this->tool("forget", $params["uuid"]);
        return $object->getAssoc();
    }

    public function check($params, $context)
    {
        $this->assertAdmin($context);
        return $this->toolBg("check");
    }

    private function job($action, $params, $context)
    {
        $this->assertAdmin($context);
        $this->validateMethodParams($params, "rpc.common.objectuuid");
        return $this->toolBg("run", $action, $params["uuid"]);
    }

    public function build($params, $context)
    {
        return $this->job("build", $params, $context);
    }

    public function install($params, $context)
    {
        return $this->job("install", $params, $context);
    }

    public function rollback($params, $context)
    {
        return $this->job("rollback", $params, $context);
    }

    public function accept($params, $context)
    {
        $this->assertAdmin($context);
        $this->validateMethodParams($params, "rpc.common.objectuuid");
        $this->tool("accept", $params["uuid"]);
    }

    public function getDetails($params, $context)
    {
        $this->assertAdmin($context);
        $this->validateMethodParams($params, "rpc.common.objectuuid");
        return $this->tool("details", $params["uuid"]);
    }

    public function getLog($params, $context)
    {
        $this->assertAdmin($context);
        $this->validateMethodParams($params, "rpc.common.objectuuid");
        return $this->tool("log", $params["uuid"]);
    }
}
