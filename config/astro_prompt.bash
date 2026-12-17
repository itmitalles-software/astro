# SPDX-License-Identifier: GPL-3.0-or-later
# Keep the familiar user@host:path$ layout; only change its color roles.
# PS1 expands later; debian_chroot is an optional value from the system profile.
# shellcheck disable=SC2016,SC2154
# Persistent sessions (astro-session) have no KITTY_WINDOW_ID of their own.
if [[ $- == *i* && ( -n ${KITTY_WINDOW_ID-} || ( -n ${SHPOOL_SESSION_NAME-} && ${TERM-} == xterm-kitty ) ) && ${ASTRO_PROMPT-} != off ]]; then
    if [[ ${TERM-} == dumb || -n ${NO_COLOR+x} ]]; then
        PS1='${debian_chroot:+($debian_chroot)}\u@\h:\w\$ '
    else
        _astro_title=''
        case ${TERM-} in
            xterm*|rxvt*) _astro_title='\[\e]0;${debian_chroot:+($debian_chroot)}\u@\h: \w\a\]' ;;
        esac
        # Match the owner's reference: purple user, grey @, golden hostname.
        # Keep these explicit colors scoped to PS1; application ANSI colors stay soft.
        # Every non-printing escape is bracketed for correct readline wrapping.
        # A TUI that dies without cleanup (an agent CLI whose ssh link broke on
        # suspend) leaves mouse, focus or kitty keyboard reporting on, and every
        # mouse move then types "35;x;yM" into the shell. A prompt never wants
        # those modes, so each prompt switches them off again.
        _astro_reset='\[\e[?1000;1002;1003;1004;1005;1006;1015;1016l\e[=0;1u\]'
        PS1="$_astro_reset$_astro_title"'${debian_chroot:+($debian_chroot)}\[\e[38;2;167;111;193m\]\u\[\e[38;2;154;150;143m\]@\[\e[38;2;250;189;47m\]\h\[\e[38;2;154;150;143m\]:\[\e[38;2;190;189;186m\]\w\[\e[38;2;202;170;104m\]\$\[\e[0m\] '
        unset _astro_title _astro_reset
    fi
fi
