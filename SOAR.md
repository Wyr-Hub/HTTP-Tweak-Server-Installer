# Soar DNS carrier

Select `soar` for all eight Soar backends, or individual routes such as
`soar-ssh`, `soar-openvpn`, `soar-vless` and `soar-vmess`:

```sh
./install.sh --host vpn.example.net --tunnels soar --plan
sudo ./install.sh --host vpn.example.net --tunnels soar
```

The other backends are Trojan, Shadowsocks, SOCKS and HTTP. The complete
`--tunnels all` selection now contains 64 routes. Follow the generated DNS
records to delegate each selected zone, and allow the shared DNS port (default
53) on **UDP and TCP**. Each complete Soar zone, including its backend prefix,
must fit 45 ASCII bytes. `--zone soar=ZONE` sets the base zone.

Soar is pinned to `8e947a7733796954418fbc0027d6f81ea8ec71fb`; its fixed
destination host adapter is in `engines/soar`. The package includes the compiled
Linux amd64 engine, matching checksum and third-party notices. Use matching
mobile builds because upstream is pre-release.

The identity directory retains `soar.key` and `soar.pub` with private file permissions (0600 while generated, 0640 for service access).
Reconfiguration and repair preserve this pair. A corrupt or mismatched saved
identity fails validation rather than generating a replacement. Back up this private identity directory with the server settings when migrating
the installation. Client profile exports contain only the public key.

Each route's client JSON includes `public_key`, `target`, `resolvers`, `tcp`
and `discovery`. In WyrTun Android or iOS, choose Soar on server and tweak, then
copy the generated domain, public key and exact destination. Keep the inner
protocol's credentials/profile in its existing fields. The server accepts only
that exact local backend destination; it cannot serve as an arbitrary relay.

Resolvers accept numeric IPs and `[local]` with optional ports. `tcp` accepts
`auto` (UDP with TCP fallback), `on` (both), `only` and `off`. An empty resolver
array requires discovery. The optional country code is two uppercase letters.
Use the matching app's existing compatibility rules for RAW/TCP Xray profiles;
the installer offering a route does not enable incompatible app transports.

Upgrade using the new installer bundle before selecting Soar. Existing saved
route selections remain unchanged. DNS routes now reserve both TCP and UDP on
their shared port; the installer reports a conflict if another service owns it.

To rebuild the retained Linux host adapter from the installer source checkout:

```sh
cd engines/soar
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -mod=readonly -trimpath \
  -ldflags='-s -w' -o ../../assets/linux-amd64/soar-server ./cmd/server
go test -race ./...
```

Refresh `assets/linux-amd64/SOAR_SHA256SUMS.json` after an intentional rebuild,
then run `python3 tools/package.py` from the installer root. The package command
verifies each engine digest and includes the private-key-free installer source
and notices.

The host adapter uses the pinned engine's maximum supported 32,768 sessions
and 256 streams per session. Total streams use the largest host integer,
replacing the 16,384 default without preallocating a huge table. Session IDs
and the per-session control queue remain finite. Idle cleanup and the 8 MiB/s
per-source-prefix budget for amplified DNS answers remain enabled. See
[CAPACITY.md](CAPACITY.md) for all tunnel bounds.
