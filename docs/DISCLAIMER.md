# Warning and disclaimer

> [!CAUTION]
> **THIS WILL LOBOTOMIZE YOUR PERFECTLY GOOD LINUX INSTALL.**
>
> Your computer has spent years learning your preferences. You’re about to hand it a TOML file that says it lives at work now.

## Before assimilation

Make a backup on separate storage. Check that you can restore it, then disconnect it. Have a Linux live USB and a way to get to the keyboard. If you can’t afford downtime or lost work, leave this PC alone.

Version 0.1 is new. It has been tested in virtual machines and never on real hardware. The Omarchy test used Arch with Omarchy packages, without a full Omarchy desktop install. Nobody signed in to any service in the tests. See [what was tested](TESTED.md).

## What you’re letting it do

The installer never partitions or formats drives, changes the kernel image or boot loader, or removes disk encryption. It can still make your PC hard to use or impossible to reach.

- Even minimal can install packages, change system limits, configure time sync and write instructions for agents across accounts.
- Standard can set up services, add device group memberships, edit shell startup files and restart networking after an outage. With approval it can keep a laptop awake with the lid shut. Shut it down before putting it in a bag.
- After approval it downloads and runs other people’s installers as your user. Their contents can change after you read the plan. Packages from approved repositories can run installation scripts as root.
- Optional changes can expose services, disable SSH passwords, change firewall and AppArmor settings, restart a hung PC or give an account passwordless sudo. **An agent with unrestricted sudo can do anything root can do**, including erase data, change the system and read other accounts’ files. Screens give agents separate desktops. They share the account’s files and logins.
- Slimming can remove packages you use. Check the whole list, including dependencies.

## What rollback leaves behind

The journal is on the same disk. It can help restore recorded files, packages and services. It cannot rewind arbitrary installer or agent activity, recover lost work or guarantee the same package versions. Tools and logins in the home folder stay. Running programs may keep old settings until restart.

The default five-minute timer for unconfirmed SSH and firewall changes **does not survive a restart**. Test a second connection before confirming. Keep [recovery instructions](RECOVERY.md) somewhere you can read them if this PC goes offline.

## Warranty and affiliation

The [MIT license](../LICENSE) provides this software “as is”, without warranty. See the license for the full warranty and liability disclaimer.

This is an independent project. It has no connection to or endorsement from T3 Tools Inc., Canonical, Debian, Arch Linux, Omarchy, Anthropic, OpenAI or Google. It adapts parts of [t3os 0.0.9](https://github.com/pingdotgg/t3os) by T3 Tools Inc. under the MIT license. See [third-party notices](../THIRD_PARTY.md).
