# Component notices

The Linux archive includes compiled tunnel engines, installer and management
scripts, and component licenses. The executable checksums are in
`assets/linux-amd64/SHA256SUMS.json`. The third-party versions are pinned in
`sources.lock.json`.

| Component | Release or source |
| --- | --- |
| Xray-core | [v26.3.27 release](https://github.com/XTLS/Xray-core/releases/tag/v26.3.27) |
| DNSTT | [Upstream Git repository](https://www.bamsoftware.com/git/dnstt.git) |
| Slipstream | [v0.1.1 source](https://github.com/Mygod/slipstream-rust/tree/c7b265c11dd13d6dfd601bc81d54d61ee9bdde23), with [resource admission patch](patches/slipstream-resource-limits.patch). Built with static OpenSSL 3.6.2; its license is in `licenses/OpenSSL-Apache-2.0.txt`. |
| MasterDnsVPN | [Pinned upstream revision](https://github.com/masterking32/MasterDnsVPN/tree/4144e544d220681a8e8fe808855ac09dcd07c31c) |
| Soar | [Pinned source](https://github.com/getlantern/soar/tree/8e947a7733796954418fbc0027d6f81ea8ec71fb), with the fixed local destination host adapter in `engines/soar`. |
| Hysteria 1 and 2 | [Upstream releases](https://github.com/HyNetworks/hysteria/releases) |
| SSH forwarding and DNS and TCP relays | Compiled for this distribution. Dependency notices are in `licenses/`. |
| BHTTP and HCR | Project-supplied prebuilt Linux amd64 engines, now included in the complete bundle. Their exact digests are in `assets/linux-amd64/STREAM_SHA256SUMS.json` and `sources.lock.json`. Original engine source is not included. |
| OpenVPN and WireGuard | Installed from the Debian or Ubuntu package repositories when selected. |

The Xray-core binary comes from the upstream v26.3.27 release. Its source is
available under the Mozilla Public License 2.0 in the [upstream source tarball](https://codeload.github.com/XTLS/Xray-core/tar.gz/refs/tags/v26.3.27).
The license is included in [licenses/Xray-MPL-2.0.txt](licenses/Xray-MPL-2.0.txt).

`SHA256SUMS.json` retains the original nine engines and
`STREAM_SHA256SUMS.json` retains BHTTP/HCR, allowing older update commands to
validate the archive and launch the new installer. Soar has its own
`SOAR_SHA256SUMS.json`. The new installer verifies all twelve engines before
installing them. Installed private caches use one combined manifest.
Checksums identify the supplied BHTTP/HCR binaries; they do not grant a new
license or establish source rights.
