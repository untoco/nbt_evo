# Sourced in the detached OMAP session. Only this process changes layer order.
pulse_order() {
    dump=$("$ctl" get layer 2147483648) || return 1
    case "$dump" in
        *"surface render order:"*) ;;
        *) return 1 ;;
    esac
    line=${dump#*surface render order:}
    line=${line%%'
'*}
    set -f
    set -- $line
    case "$*" in
        '256(0x100),'|'256(0x100)') echo stock ;;
        '1300(0x514), 256(0x100),'|'1300(0x514), 256(0x100)'|'1300(0x514),256(0x100),') echo pulse ;;
        '1300(0x514),'|'1300(0x514)') echo partial ;;
        *) echo other ;;
    esac
}

pulse_owned() {
    info=$("$ctl" get surface 1300) || return 1
    echo "$info" | grep -qE 'native surface:[[:space:]]*4294967295[[:space:]]*$' && return 1
    echo "$info" | grep -qE 'native surface:[[:space:]]*[1-9][0-9]*[[:space:]]*$' || return 1
    echo "$info" | grep -qE "created by pid:[[:space:]]*$child[[:space:]]*$" && return 0

    # LayerManager retains the first creator across Screen window lifetimes.
    test -n "${detached:-}" && test ! -e "/proc/$detached" &&
        test ! -e "/dev/screen/$detached" || return 1
    echo "$info" | grep -qE "created by pid:[[:space:]]*$detached[[:space:]]*$" || return 1
    if test "$armed" = no; then
        echo "$info" | grep -qE 'on layer:[[:space:]]*$' || return 1
    fi
    for win in /dev/screen/"$child"/win-*; do
        file="$win/${win##*/}"
        test -r "$file" || continue
        grep -qE '^id string = 1300[[:space:]]*$' "$file" &&
            grep -qE '^metrics[.]total[.]posts[.]count = [1-9][0-9]*[[:space:]]*$' "$file" && return 0
    done
    return 1
}

pulse_restore() {
    test "$armed" = yes || return 0
    tries=0
    while test "$tries" -lt 3; do
        tries=$((tries+1))
        case "$(pulse_order)" in
            stock) armed=no; echo 'layer stock'; return 0 ;;
            pulse|partial)
                "$ctl" set layer 2147483648 render order 0x100
                if test "$(pulse_order)" = stock; then
                    armed=no
                    echo 'layer restored'
                    return 0
                fi ;;
            other) armed=no; echo 'layer changed externally, leaving it alone'; return 0 ;;
        esac
        sleep 1
    done
    echo 'layer restore unconfirmed'
    : > stop
    return 1
}

pulse_requested() {
    test -f window && test ! -f ended && test ! -f stop
}

pulse_place() {
    test "$(pulse_order)" = stock || return 1
    "$ctl" get surface 256 | grep -qE 'visibility:[[:space:]]*1[[:space:]]*$' || return 1
    "$ctl" set surface 1300 source region 0 0 1280 480 &&
    "$ctl" set surface 1300 destination region 0 0 1280 480 &&
    "$ctl" set surface 1300 visibility 1 || return 1
    pulse_requested && pulse_owned && test "$(pulse_order)" = stock || return 1
    armed=yes
    "$ctl" set layer 2147483648 render order 0x514,0x100 || return 1
    test "$(pulse_order)" = pulse || return 1
    echo 'layer Pulse + iDrive'
}

pulse_metrics() {
    # Query only the metadata file belonging to this process, never pixel buffers.
    for win in /dev/screen/"$child"/win-*; do
        test -d "$win" || continue
        file="$win/${win##*/}"
        if test -r "$file"; then
            grep -E '^(status|id string|metrics.total.visible.full|metrics.total.posts.count) =' "$file"
        fi
    done
    return 0
}

pulse_guard() {
    child=$1
    armed=no
    trap 'pulse_restore' 0
    trap 'exit 1' INT TERM
    while test ! -f ended && test ! -f stop; do
        if ! pulse_requested; then sleep 1; continue; fi
        n=0
        while pulse_requested && ! pulse_owned && test "$n" -lt 8; do
            n=$((n+1))
            sleep 1
        done
        pulse_requested || continue
        if ! pulse_owned; then
            echo "surface 1300 missing or wrong owner, expected pid=$child"
            echo "$info" | grep -E 'created by pid:|native surface:|visibility:'
            pulse_metrics
        elif pulse_place; then
            ticks=0
            while pulse_requested && test "$ticks" -lt 30; do
                sleep 1
                ticks=$((ticks+1))
                if test "$ticks" = 2 || test "$ticks" = 12; then pulse_metrics; fi
                test "$(pulse_order)" = pulse && pulse_owned || break
            done
        else
            echo 'layer placement refused'
            "$ctl" get layer 2147483648 | grep 'surface render order:'
            pulse_metrics
        fi
        pulse_restore || exit 1
        # Never reclaim a layer lost to another application.
        while pulse_requested; do sleep 1; done
    done
}
