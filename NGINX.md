# Install behind an existing nginx server

nginx can keep public TCP ports 80 and 443 while HTTP Tweak listens on local
backend ports. An existing Squid listener on TCP/8080 can stay in place.
This setup addresses [nginx-support, issue #1](https://github.com/Wyr-Hub/HTTP-Tweak-Server-Installer/issues/1).
Use the updated installer bundle containing the `--shared-bind` option.

## Install the local backends

Replace `vpn.example.net` with the address clients use. This example enables
SSH, OpenVPN, VLESS, VMess, and Trojan through nginx, with all installer-managed
TCP listeners on loopback:

```sh
sudo ./install.sh --host vpn.example.net \
  --tunnels ssh-ws,ssh-tls,openvpn-ws,openvpn-wss,openvpn-tls,vless,vmess,trojan \
  --bind 127.0.0.1 --shared-ports \
  --port shared-http=18080 --port shared-tls=18443 \
  --port ssh-proxy-alt=0 --shared-raw none
```

Add `--plan` to preview it. For an existing HTTP Tweak installation, update
from the new extracted bundle first, then apply these settings:

```sh
sudo httptweak-server configure --shared-ports --bind 127.0.0.1 \
  --port shared-http=18080 --port shared-tls=18443 \
  --port ssh-proxy-alt=0 --shared-raw none
```

The configure command keeps the existing tunnel selection. Saved custom
dedicated ports stay in place; move any dedicated listener still using 80,
443, or 8080 with `--port NAME=PORT`. Legacy OpenVPN alternate listeners can
be disabled with `--port openvpn-tcp-alt=0` and `--port openvpn-udp-alt=0`.

`--bind` changes the address for dedicated listeners as well. If direct or UDP
tunnels must remain public, use `--bind 0.0.0.0 --shared-bind 127.0.0.1` instead.
`--shared-bind` affects only the shared gateway; without it, the gateway follows
`--bind`. WireGuard always listens on all interfaces.

`shared-http` and `shared-tls` change the gateway's actual listen ports. Exported
shared client profiles continue to use public ports 80 and 443, their HTTP
paths, and their TLS SNI names. The installer checks the local backend ports
for conflicts. It does not edit or stop nginx or Squid.

The installer-provided SSH HTTP proxy forwards only to its own SSH service
and requires SSH authentication. It does not dial the destination supplied
in a CONNECT request. Remote phones or PCs can connect to this entry point;
that does not make it a general forward proxy. A separately installed Squid
needs destination ACLs to restrict forwarding to this VPS's tunnel services;
listening publicly on 8080 alone does not enforce that restriction.

If you enable `ssh-proxy`, disable its alternate listener with `--port ssh-proxy-alt=0` to
leave 8080 to Squid; its primary listener still uses 3128 unless changed.
Any Squid CONNECT access to a tunnel backend requires your existing Squid
authentication and destination ACLs to allow that backend.

## HTTP and WebSocket on port 80

Add this location to the existing nginx HTTP `server` block that receives the
client's Host header. Keep your other locations. Replace a server-level HTTP
to HTTPS redirect with a redirect inside `location /` so these paths can reach
the backend.

```nginx
location ~ ^/(ssh|openvpn|vless|vmess|trojan)$ {
    proxy_pass http://127.0.0.1:18080;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_buffering off;
    proxy_read_timeout 1h;
    proxy_send_timeout 1h;
}
```

Use the exported WebSocket payload and exact path, such as `/ssh` or `/openvpn`.
nginx HTTP proxying requires a WebSocket upgrade to tunnel the connection;
arbitrary GET/HEAD/CONNECT payloads and raw TCP need nginx `stream` forwarding
instead. See nginx's [WebSocket proxy documentation](https://nginx.org/en/docs/http/websocket.html).

## TLS and WSS on port 443

The exported shared TLS profiles need TLS to reach the HTTP Tweak gateway
intact. Use nginx `stream` with `ssl_preread` to send the tunnel SNI names to
`127.0.0.1:18443`. This supports both raw TLS and WSS with the gateway's
certificate. HTTP-only TLS termination at nginx does not serve these profiles.

Check that nginx has the stream and SSL preread modules (`nginx -V`). Debian
and Ubuntu packages may require `sudo apt-get install libnginx-mod-stream`.
See the [SSL preread module documentation](https://nginx.org/en/docs/stream/ngx_stream_ssl_preread_module.html).

If nginx already serves HTTPS sites on 443, change their HTTP-module
`listen 443 ssl;` directives to `listen 127.0.0.1:18444 ssl;`, preserving their
server names, certificates, and other settings. Move their IPv6 443 listeners
too. Port 18444 must be free. All HTTPS sites can share this local listener;
nginx still selects them by SNI. If you already have a stream frontend,
merge these routes into it instead.

Add the following `stream` block at the top level of `nginx.conf`, alongside
`http`, after any required `load_module` directives. Do not put it in an
HTTP `sites-enabled` or `conf.d` include. Replace the domain below if your
`--shared-domain` differs, and keep only the tunnel names you enabled:

```nginx
stream {
    map $ssl_preread_server_name $httptweak_upstream {
        default                          127.0.0.1:18444;
        ssh.vpn.example.net              127.0.0.1:18443;
        openvpn-tls.vpn.example.net       127.0.0.1:18443;
        openvpn-wss.vpn.example.net       127.0.0.1:18443;
        vless-tls.vpn.example.net         127.0.0.1:18443;
        vless-wss.vpn.example.net         127.0.0.1:18443;
        vmess-tls.vpn.example.net         127.0.0.1:18443;
        vmess-wss.vpn.example.net         127.0.0.1:18443;
        trojan-tls.vpn.example.net        127.0.0.1:18443;
        trojan-wss.vpn.example.net        127.0.0.1:18443;
    }

    server {
        listen 443;
        # listen [::]:443;  # Enable if this server accepts IPv6 clients.
        ssl_preread on;
        proxy_pass $httptweak_upstream;
        proxy_connect_timeout 5s;
        proxy_timeout 1h;
    }
}
```

The default destination preserves the existing HTTPS sites on 18444. If
there is no HTTPS site backend, choose an appropriate default for your server.
Use the SNI names printed by `httptweak-server status` or the export. When
`--host` is an IPv4 address, specify `--shared-domain vpn.example.net` to use
the example names above. Leave TLS termination at the gateway: the stream
listener has no `ssl`, `proxy_ssl`, or PROXY protocol setting.

## Validate and connect

```sh
sudo nginx -t
sudo systemctl reload nginx
sudo httptweak-server status
sudo ss -lntup
sudo httptweak-server export /root/http-tweak-nginx-profiles
```

The status should show the gateway on 127.0.0.1:18080/18443. nginx owns public
TCP/80 and TCP/443; Squid keeps TCP/8080. Import the `shared-` profiles for
Xray, or the standard shared SSH/OpenVPN profiles. Retain the exported SNI
and trust `shared-tls.crt` where supported. These profiles use the gateway's
certificate even if your websites have public CA certificates.

For raw TCP or custom non-WebSocket HTTP payloads on port 80, nginx can use a
stream listener forwarding to 127.0.0.1:18080 instead of its HTTP listener.
That forwards the entire port to the gateway and requires moving any existing
HTTP sites off that listener. Set `--shared-raw` only for the one desired raw
backend. The port 443 stream example supports the gateway's TLS payload modes.

HTTP/WebSocket routing does not carry native UDP protocols such as Hysteria,
WireGuard, OpenVPN UDP, or DNS tunnels. Those require their own reachable UDP
listeners or separately configured nginx UDP stream forwarding. Public
TCP/443 and UDP/443 are different listeners.
