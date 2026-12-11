# Validation

The Linux x86-64 installer started all 42 routes on a Debian 12 systemd VM.
A stock SSH client forwarded an HTTP request through the installed SSH
service. Stock OpenVPN clients verified the generated server certificate and
established TCP and UDP tunnels. The reinstall check restarted all 42 routes. The Go race suites passed for the SSH
engine, DNS dispatcher, and transport relay.

These checks cover installation and representative connections. The startup
check covers the remaining routes and their configured listeners.
