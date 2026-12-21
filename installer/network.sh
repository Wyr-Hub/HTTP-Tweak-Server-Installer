#!/bin/sh
set -eu
action=$1
device=$2
subnet=$3
case "$action" in up|down) ;; *) exit 2 ;; esac
rule() {
    table=$1
    chain=$2
    shift 2
    if [ "$action" = up ]; then
        iptables -w -t "$table" -C "$chain" "$@" 2>/dev/null || iptables -w -t "$table" -I "$chain" "$@"
    else
        if iptables -w -t "$table" -C "$chain" "$@" 2>/dev/null; then
            iptables -w -t "$table" -D "$chain" "$@"
        fi
    fi
}
if [ "$action" = up ]; then
    sysctl -q -w net.ipv4.ip_forward=1
fi
rule filter FORWARD -i "$device" ! -o "$device" -s "$subnet" -m comment --comment "httptweak-$device" -j ACCEPT
rule filter FORWARD -o "$device" ! -i "$device" -d "$subnet" -m conntrack --ctstate RELATED,ESTABLISHED -m comment --comment "httptweak-$device" -j ACCEPT
rule nat POSTROUTING -s "$subnet" '!' -o "$device" -m comment --comment "httptweak-$device" -j MASQUERADE
