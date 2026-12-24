# Run on a server

This page installs the BTU Scheduler on an ordinary Linux server, in either connectivity mode, and
runs it under systemd. On a Docker stack, see [Run in Docker](run-in-docker.md) instead.

!!! warning "Not a Frappe app"
    Don't clone the scheduler into your bench's `apps/` folder. Bench would treat it as a Frappe app.

## The quick way: the install script

For a first install on a fresh server, use `scripts/install-vps.sh` from the scheduler's repository.
It installs `uv` if needed, installs the scheduler, creates a `btu-scheduler` system user, writes
`/etc/btu-scheduler/btu-scheduler.env`, and installs and starts the systemd service below.

```bash
curl -fsSL https://raw.githubusercontent.com/Datahenge/btu_scheduler_py/version-16/scripts/install-vps.sh \
  -o install-vps.sh
chmod +x install-vps.sh
sudo ./install-vps.sh
```

Run it with no arguments, and it asks for each setting. Or pass `BTU_SCHEDULER_*` values as
environment variables to run it without questions. `--help` lists them all.

## By hand

```bash
python3 -m venv ~/venvs/btu-scheduler
source ~/venvs/btu-scheduler/bin/activate
git clone --branch version-16 https://github.com/Datahenge/btu_scheduler_py.git
cd btu_scheduler_py
pip install -e ".[direct]"    # direct mode: includes the database drivers
# pip install -e .            # webserver mode: no database drivers needed
```

Then configure it (see [Scheduler configuration](configuration.md)):

```bash
mkdir -p ~/.config/btu-scheduler
cp .env.example ~/.config/btu-scheduler/.env
nano ~/.config/btu-scheduler/.env
```

Check what it loaded, and run it in the foreground:

```bash
btu-scheduler config show    # secrets hidden
btu-scheduler run-daemon
```

On Debian or Ubuntu, if a dependency has to build from source, you may need
`sudo apt install pkg-config libsystemd-dev` first.

## Run it under systemd

For production, run the scheduler as a service. The install script does this for you. By hand:

```ini
# /etc/systemd/system/btu-scheduler.service
[Unit]
Description=BTU Scheduler daemon
After=network-online.target mariadb.service redis-server.service
Wants=network-online.target

[Service]
Type=simple
User=btu-scheduler
Group=btu-scheduler
EnvironmentFile=/etc/btu-scheduler/btu-scheduler.env
ExecStart=/opt/btu-scheduler/.venv/bin/btu run-daemon
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true

[Install]
WantedBy=multi-user.target
```

`EnvironmentFile` takes plain `KEY=VALUE` lines. It isn't a shell, so don't quote values, even ones
with spaces (for example `BTU_SCHEDULER_WEBSERVER_TOKEN=token abc:def`).

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now btu-scheduler
sudo journalctl -u btu-scheduler -f
```

## Check it's working

Open **BTU Configuration** in the Desk:

- **Direct mode:** click **Send 'ping' to Scheduler**, and look for a reply.
- **Webserver mode:** the top of the form says whether the scheduler is connected: green if it contacted
  the site within two minutes, orange if it has not contacted the site yet, red if it did and then went quiet.

Then click **Create Ping Task (10 s wait)**, give that Task a Schedule such as `*/3 * * * *`, and
watch for Task Logs.

The scheduler logs to standard output: `journalctl -u btu-scheduler` under systemd.

## Upgrade

Pull the new code (or rerun the install script), then restart the service. When a release changes
how the app and the scheduler talk to each other, upgrade both together. See [Upgrade](../get-started/upgrade.md).
