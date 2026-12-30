# openmediavault-gitplugins

Install openmediavault plugins straight from their Git repositories. Add a
plugin by its link; it is built on your system and installed like any other
plugin. New versions show up together with the normal updates.

It needs openmediavault 8, about 300 MB on the system disk (2 GB must be free for
a build) and works with every public Git server.

> **Only add repositories whose author you trust.** A plugin has full control
> over your system and all data on it, and nobody has reviewed the plugins you
> add here. The sandbox described below protects the system from the build, not
> from the plugin once it is installed.

## Use

Everything is under **System > Git Plugins**.

1. **Add**: paste the link that `git clone` uses, and confirm that you trust
   the author. The repository is read at once, and refused with the reason if it
   can not work.
2. **Install or update**: builds the newest version and installs it. The first
   build also downloads a small Debian system, which takes about a minute.
   *Build only* adds the plugin to **System > Plugins** instead.

Other buttons: *Check for new versions*, *Details and changes*, *Log of the
last build*, *Go back to the previous version* and *Remove from the list*,
which keeps an installed plugin.

Options of a repository:

| Option | What |
|---|---|
| Pre-releases | Also offer versions such as 1.0~beta1. Off by default |
| Network access during the build | For plugins that download something while they are built. The build can then also reach your local network |
| Branch | Follow every change of a branch instead of released versions |
| Folder | For a plugin that is not at the top of its repository |

## Updates

Every time the system updates its package lists (`apt-get update`, daily on
openmediavault, or *Check* on the Updates page), the repositories are checked in
the background. New versions of **installed** plugins are built and then
listed under **System > Update Management** a minute or so later, and
`omv-upgrade` or `apt-get upgrade` installs them.

Under *Settings* you can turn off the automatic builds or the check. Emails
about new versions are turned on under **System > Notification**.

A version is not built by itself if its tag suddenly points to another commit,
or if you went back from it to an older one. For a changed tag, look at the
repository and then use *Accept changed version*.

## How it works

- The newest version tag counts (`v1.2`, `1.2-3`, `v1.3_beta1`). The version
  itself is read from `debian/changelog`. Without version tags the default
  branch is used, with the date and commit added to the version.
- Packages are built by `sbuild` as the unprivileged user `omv-gitplugins`, in a
  fresh Debian of the same release with backports of debhelper. The build has
  no network and does not see your system.
- Only the package named when the repository was added is taken from a build, and
  only if its name starts with `openmediavault-`.
- Packages are offered to apt from `/var/lib/openmediavault-gitplugins/repo`.
  The last three versions are kept.

`omv-gitplugins --help` shows the commands for the shell. For a proxy or another
Debian mirror, create `/etc/default/openmediavault-gitplugins`:

```
https_proxy=http://proxy.example.org:3128
http_proxy=http://proxy.example.org:3128
GITPLUGINS_MIRROR=http://ftp.example.org/debian
GITPLUGINS_SECURITY_MIRROR=http://ftp.example.org/debian-security
```

## For plugin authors

A repository works if it has a `debian/` folder that `dpkg-buildpackage` can
build on Debian 13, and a package named `openmediavault-...`. Then:

- Tag each release with its version from `debian/changelog`, `v1.2` or `1.2`.
  Write `_` for `~`: 1.3~beta1 is `v1.3_beta1`.
- Do not move a tag after it was published. Release a new version instead.
- List everything the build needs in `Build-Depends`, and download nothing.

## Build

```
./build.sh                                # in a container, result in dist/
python3 -m unittest discover -s tests     # unit tests
```

## License

MIT
