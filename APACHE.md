# VPN tunnels alongside Apache HTTP and HTTPS

The installer can keep VPN backends local while Apache serves existing sites.
Squid can continue to own TCP/8080. Apache HTTP reverse proxying carries
WebSocket and WSS tunnels; raw TCP/TLS and native UDP require their own routes.
Installing `all` enables every tunnel but does not make every protocol HTTP.

## Install the VPN backends

For SSH and OpenVPN WebSocket routes:

```sh
sudo ./install.sh --host vpn.example.net \
  --tunnels ssh-ws,ssh-tls,openvpn-ws,openvpn-wss,openvpn-tls \
  --bind 127.0.0.1 --shared-ports \
  --port shared-http=18080 --port shared-tls=18443 \
  --port ssh-proxy-alt=0
```

To install every supported route, use `--tunnels all`. Direct BHTTP, HCR, SSH,
OpenVPN TCP/UDP, DNS, Hysteria, and WireGuard clients need reachable dedicated
listeners. For those, choose `--bind YOUR_SERVER_IPV4 --shared-bind 127.0.0.1`
instead of binding all backends to loopback. Open the matching TCP/UDP ports.
Keep `--port ssh-proxy-alt=0` when Squid owns 8080; change `ssh-proxy` too if
Squid already uses its default 3128. The installer does not modify Squid ACLs.

On an existing installation, run the matching options with
`sudo httptweak-server configure` instead of `./install.sh --host ...`.
Add `--plan` to preview. Configure Apache manually; the installer does not
overwrite its sites, certificates, or listeners.

## Apache HTTP on port 80

Apache 2.4.47 or later can handle protocol upgrades with `mod_proxy_http`.
On Debian/Ubuntu:

```sh
sudo a2enmod proxy proxy_http ssl
```

Add these directives inside the existing HTTP virtual host that receives the
VPN client's Host header. Put them before a catch-all proxy or redirect. Keep
the exact backend paths:

```apache
ProxyRequests Off
ProxyPreserveHost On
ProxyTimeout 3600
ProxyPass "/ssh" "http://127.0.0.1:18080/ssh" upgrade=websocket
ProxyPass "/openvpn" "http://127.0.0.1:18080/openvpn" upgrade=websocket
ProxyPass "/vless" "http://127.0.0.1:18080/vless" upgrade=websocket
ProxyPass "/vmess" "http://127.0.0.1:18080/vmess" upgrade=websocket
ProxyPass "/trojan" "http://127.0.0.1:18080/trojan" upgrade=websocket
```

Only selected routes have backends. SSH/OpenVPN use the exported WebSocket
payload; VLESS/VMess/Trojan use their shared native WS profiles. Existing site
paths outside these prefixes keep their current behavior. Older Apache versions
need `mod_proxy_wstunnel` and `ws://` backend URLs; upgrade before using this
guide's tested `mod_proxy_http` configuration.

Apache references: [protocol upgrades](https://httpd.apache.org/docs/2.4/mod/mod_proxy.html#protoupgrade)
and [WebSocket proxying](https://httpd.apache.org/docs/2.4/mod/mod_proxy_wstunnel.html).

## Option A: Apache owns public HTTPS on 443 (WS and WSS)

Add the same proxy directives to the existing HTTPS virtual host. Keep its
`SSLEngine`, certificate, and private key settings. Apache terminates the
client's TLS and forwards the upgraded stream to the plain local gateway.

```text
SSH/OpenVPN WS  -> Apache HTTP :80  -> gateway 127.0.0.1:18080
SSH/OpenVPN WSS -> Apache HTTPS :443 -> gateway 127.0.0.1:18080
```

For SSH/OpenVPN WSS in the app, use public port 443, SNI/Host matching Apache's
HTTPS virtual host, and the exported `/ssh` or `/openvpn` WebSocket payload.
Trust Apache's certificate, rather than `shared-tls.crt`. For the Xray shared
WSS profiles, change the SNI, WS Host, and certificate trust to Apache's name
and certificate. The VPN authentication and inner OpenVPN CA stay the same.

Raw SSH TLS, OpenVPN TLS without a payload, native Xray TCP+TLS, BHTTP records,
and HCR records are not WebSocket HTTP requests. They cannot pass through these
Apache HTTP proxy rules. Use their dedicated ports or Option B. BHTTP and HCR
also need dedicated listeners even when WebSocket tunnels share ports 80/443.

## Option B: retain raw VPN TLS on 443 alongside Apache HTTPS

Use a TCP frontend with SNI inspection, such as HAProxy. Apache keeps serving
HTTP on public 80 and HTTPS websites on a local TLS listener. HAProxy owns
public 443 and forwards the original encrypted bytes either to the VPN gateway
or to Apache. Exported shared TLS/WSS profiles work without changing their
SNI or certificate trust in this arrangement.

Install HAProxy if needed:

```sh
sudo apt-get install haproxy
```

In Apache's `ports.conf`, replace `Listen 443` with `Listen 127.0.0.1:18444`.
Change each existing HTTPS virtual host from `*:443` to `127.0.0.1:18444`,
preserving its hostname, certificate, and site settings. Port 18444 must be
free. Remove any other Apache IPv4/IPv6 443 listeners before starting HAProxy.
Apache's `Listen 80` and HTTP virtual hosts stay on public 80.

Merge these sections into `/etc/haproxy/haproxy.cfg`. Use the actual exported
SNI names and keep only the routes enabled in your installation. If HAProxy
already owns 443, merge the ACL and backends into that frontend:

```haproxy
frontend vpn_and_apache_tls
    bind *:443
    mode tcp
    timeout client 1h
    tcp-request inspect-delay 5s
    tcp-request content accept if { req.ssl_hello_type 1 }
    acl vpn_sni req.ssl_sni -i ssh.vpn.example.net openvpn-tls.vpn.example.net openvpn-wss.vpn.example.net
    acl vpn_sni req.ssl_sni -i vless-tls.vpn.example.net vless-wss.vpn.example.net
    acl vpn_sni req.ssl_sni -i vmess-tls.vpn.example.net vmess-wss.vpn.example.net
    acl vpn_sni req.ssl_sni -i trojan-tls.vpn.example.net trojan-wss.vpn.example.net
    use_backend local_vpn_tls if vpn_sni
    default_backend local_apache_https

backend local_vpn_tls
    mode tcp
    timeout connect 5s
    timeout server 1h
    server vpn 127.0.0.1:18443

backend local_apache_https
    mode tcp
    timeout connect 5s
    timeout server 1h
    server apache 127.0.0.1:18444
```

No TLS termination, re-encryption, or PROXY protocol is enabled on these
HAProxy routes. The VPN gateway and Apache each present their own certificates.
Use `--shared-domain vpn.example.net` when the public `--host` is an IPv4 address
and you want these explicit SNI names. Add an IPv6 HAProxy listener if required.

Validate both configurations before switching listeners. Apache must release
public 443 before HAProxy starts using it:

```sh
sudo apache2ctl configtest
sudo haproxy -c -f /etc/haproxy/haproxy.cfg
sudo systemctl reload apache2
sudo systemctl restart haproxy
sudo httptweak-server status
sudo ss -lntup
```

Squid should still own 8080. Restrict its destination ACLs to the intended local
VPN endpoints; external client source IPs can connect when authorized, while
the CONNECT destination remains a local tunnel service.

## Other tunnel families

| Tunnel | Connection through this setup |
| --- | --- |
| SSH/OpenVPN WS and native VLESS/VMess/Trojan WS | Apache HTTP rules on 80 |
| SSH/OpenVPN WSS and native VLESS/VMess/Trojan WSS | Apache HTTPS in Option A with its certificate; shared gateway TLS passthrough in Option B |
| Raw SSH/OpenVPN/native Xray TLS | Dedicated TCP listener, or shared 443 using Option B |
| BHTTP v1/v2 | Dedicated TCP listener, default 8081; custom binary records |
| HCR plain/TLS | Dedicated TCP listener, default 8880; custom binary records |
| DNS carriers | Shared UDP/53 listener; route selected by delegated DNS zone |
| Hysteria 1/2, WireGuard, OpenVPN UDP | Dedicated reachable UDP listeners |
| Xray dedicated and payload routes | Their exported dedicated endpoints, or explicitly configured matching frontend routes |

Neither Apache's HTTP proxy nor a TCP-only HAProxy frontend carries native
UDP. Public TCP/443 and UDP/443 are separate sockets. Match the chosen app
transport, profile, TLS policy, public endpoint, and firewall rules.
