# SPDX-License-Identifier: GPL-3.0-or-later
# Sourced by the managed .bashrc block; never wrap or replace Kitty's shell.
# Reapply the prompt to descendant shells too; only the greeting is once/pane.
# Persistent sessions (astro-session) have no KITTY_WINDOW_ID of their own.
if [[ $- == *i* && ( -n ${KITTY_WINDOW_ID-} || ( -n ${SHPOOL_SESSION_NAME-} && ${TERM-} == xterm-kitty ) ) ]]; then
    _astro_prompt=${KITTY_CONFIG_DIRECTORY:-${XDG_CONFIG_HOME:-$HOME/.config}/kitty}/astro_prompt.bash
    # The configured path is runtime-specific, rather than a static source file.
    # shellcheck disable=SC1090
    [[ ! -r $_astro_prompt ]] || source "$_astro_prompt"
    unset _astro_prompt
    # Capability-enabled tools such as nvtop (cap_perfmon) ignore user TERMINFO
    # in glibc AT_SECURE mode and fail when xterm-kitty is only in Kitty's bundle.
    if [[ ${TERM-} == xterm-kitty ]] && ! declare -F nvtop >/dev/null && ! alias nvtop >/dev/null 2>&1; then
        nvtop() { TERM=xterm-256color command nvtop "$@"; }
    fi
fi
if [[ $- == *i* && -z ${BASH_EXECUTION_STRING-} && -n ${KITTY_WINDOW_ID-} && ${ASTRO_GREETED_WINDOW-} != "$KITTY_WINDOW_ID" ]]; then
    # bash -ic command panes must start their agent/monitor without waiting.
    # Descendant shells skip the same greeting; newly created panes have a new id.
    export ASTRO_GREETED_WINDOW=$KITTY_WINDOW_ID
    _astro_intro=${KITTY_CONFIG_DIRECTORY:-${XDG_CONFIG_HOME:-$HOME/.config}/kitty}/astro_intro.py
    if [[ -r $_astro_intro ]] && command -v python3 >/dev/null 2>&1; then
        command python3 "$_astro_intro"
    fi
    unset _astro_intro
fi
# kitty adds its shell integration (prompt marks, the directory for new panes,
# the title) only to a shell it starts itself. astro-shell starts this shell and
# shpool starts a session's, so load it here. A shell kitty did start is left
# alone: its integration is still loading (kitty_bash_inject) or already there.
# Load this before _astro_session_hook so kitty's prompt command runs first and
# does not trigger _astro_session_preexec before the user's command.
if [[ $- == *i* && -z ${BASH_EXECUTION_STRING-} && ${ASTRO_SHELL_INTEGRATION-} != off && -z ${kitty_bash_inject-} \
      && ( -n ${KITTY_WINDOW_ID-} || ( -n ${SHPOOL_SESSION_NAME-} && ${TERM-} == xterm-kitty ) ) ]] \
      && ! [[ -v '_ksi_prompt[sourced]' ]]; then
    # A session shell has no KITTY_INSTALLATION_DIR; Astro's kitty lives in ~/.local.
    for _astro_kitty in "${KITTY_INSTALLATION_DIR-}" "$HOME/.local/kitty.app/lib/kitty" /usr/lib/kitty; do
        if [[ -n $_astro_kitty && -r $_astro_kitty/shell-integration/bash/kitty.bash ]]; then
            KITTY_SHELL_INTEGRATION=${KITTY_SHELL_INTEGRATION:-enabled}
            # The path depends on where kitty is installed.
            # shellcheck disable=SC1091
            source "$_astro_kitty/shell-integration/bash/kitty.bash"
            break
        fi
    done
    unset _astro_kitty
fi
# In a persistent session the pane's foreground process is shpool or ssh, so
# Astro cannot see the agent CLI; the shell reports it as a kitty user variable.
if [[ $- == *i* && -n ${SHPOOL_SESSION_NAME-} && ${TERM-} == xterm-kitty ]]; then
    _astro_report_agent() {
        printf '\e]1337;SetUserVar=astro_agent%s\a' "${1:+=$(printf %s "$1" | base64 -w0)}"
    }
    _astro_session_prompt() {
        _astro_report_agent
        _astro_at_prompt=1
    }
    # Runs before every simple command; only the first one after a prompt counts.
    _astro_session_preexec() {
        [[ -n ${_astro_at_prompt-} ]] || return 0
        _astro_at_prompt=
        local word=${BASH_COMMAND%% *}
        case ${word##*/} in
            claude|codex|hermes|agy) _astro_report_agent "${word##*/}" ;;
            hermes-hybrid) _astro_report_agent hermes ;;
        esac
    }
    # Sourced files and functions cannot see an existing DEBUG trap, so the first
    # prompt installs it, and only when nothing else owns the trap.
    # shellcheck disable=SC2016
    _astro_session_hook='if [[ -z ${_astro_trap_checked-} ]]; then _astro_trap_checked=1; [[ -n $(trap -p DEBUG) ]] || trap _astro_session_preexec DEBUG; fi; _astro_session_prompt'
    if [[ $(declare -p PROMPT_COMMAND 2>/dev/null) == 'declare -a'* ]]; then
        PROMPT_COMMAND+=("$_astro_session_hook")
    else
        # PROMPT_COMMAND is a plain string here; the branch above handles arrays.
        # shellcheck disable=SC2128,SC2178
        PROMPT_COMMAND=${PROMPT_COMMAND:+$PROMPT_COMMAND$'\n'}$_astro_session_hook
    fi
    unset _astro_session_hook
fi
